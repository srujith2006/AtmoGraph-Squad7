"""Automated test suite for pure ASGI sliding-window rate limiting middleware.

Validates:
- Sliding-window timestamp tracking, eviction, and stale bucket memory pruning.
- Dual-tier thresholds: general REST routes vs heavy GNN/simulation endpoints.
- Client key resolution priority (X-API-Key > Bearer > X-Forwarded-For > client IP).
- HTTP 429 Too Many Requests enforcement with Retry-After and X-RateLimit-* headers.
- Health/documentation endpoint exemptions and concurrent request thread-safety.
"""

import asyncio
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from starlette.testclient import TestClient

from src.api.app import create_app
from src.core.ratelimit import (
    RateLimitMiddleware,
    SlidingWindowRateLimiter,
    extract_client_identifier,
)


def _build_rate_limited_test_app(
    general_limit: int = 5,
    heavy_limit: int = 2,
    window_seconds: int = 60,
    enabled: bool = True,
) -> FastAPI:
    """Create a lightweight isolated FastAPI app wrapped with RateLimitMiddleware."""
    test_app = FastAPI()
    limiter = SlidingWindowRateLimiter(
        general_limit=general_limit,
        heavy_limit=heavy_limit,
        window_seconds=window_seconds,
    )
    test_app.state.rate_limiter = limiter
    test_app.add_middleware(RateLimitMiddleware, limiter=limiter, enabled=enabled)

    @test_app.get("/health")
    async def health():
        return {"status": "healthy"}

    @test_app.get("/api/v1/graph/nodes")
    async def list_nodes():
        return {"nodes": []}

    @test_app.post("/api/v1/predictions/ripple")
    async def simulate_ripple():
        return {"status": "predicted"}

    return test_app


@pytest.mark.unit
def test_sliding_window_eviction_and_recovery():
    """Verify expired timestamps slide out of the window to restore quota."""
    limiter = SlidingWindowRateLimiter(general_limit=3, heavy_limit=1, window_seconds=10)

    # Burst 3 requests at t=100.0 -> all allowed
    for i in range(3):
        allowed, limit, remaining, _, retry_after = limiter.check_request(
            "ip:10.0.0.1", "/api/v1/graph/nodes", now=100.0 + i * 0.1
        )
        assert allowed is True
        assert limit == 3
        assert remaining == 3 - (i + 1)
        assert retry_after == 0

    # 4th request at t=105.0 -> blocked
    allowed, limit, remaining, _, retry_after = limiter.check_request(
        "ip:10.0.0.1", "/api/v1/graph/nodes", now=105.0
    )
    assert allowed is False
    assert remaining == 0
    assert retry_after >= 5

    # After 10s window elapses from t=100.0 (at t=110.5), oldest entries are evicted
    allowed, _, remaining, _, _ = limiter.check_request(
        "ip:10.0.0.1", "/api/v1/graph/nodes", now=110.5
    )
    assert allowed is True
    assert remaining >= 0


@pytest.mark.unit
def test_stale_bucket_pruning_prevents_memory_leaks():
    """Verify prune_stale_buckets removes expired client queues."""
    limiter = SlidingWindowRateLimiter(general_limit=5, window_seconds=30)
    limiter.check_request("ip:client-a", "/api/v1/graph/nodes", now=10.0)
    limiter.check_request("ip:client-b", "/api/v1/graph/nodes", now=50.0)

    assert limiter.get_stats()["active_buckets"] == 2

    # At t=45.0, client-a (t=10.0) is expired, client-b (t=50.0) is still active
    pruned = limiter.prune_stale_buckets(now=45.0)
    assert pruned == 1
    assert limiter.get_stats()["active_buckets"] == 1

    # Reset clears everything
    limiter.reset()
    stats = limiter.get_stats()
    assert stats["active_buckets"] == 0
    assert stats["total_allowed"] == 0
    assert stats["total_blocked"] == 0


@pytest.mark.unit
def test_client_identifier_extraction_priority():
    """Verify key extraction prefers X-API-Key > Bearer token > X-Forwarded-For > client IP."""
    scope_api_key = {
        "headers": [
            (b"x-api-key", b"secret-key-123"),
            (b"authorization", b"Bearer jwt-token"),
            (b"x-forwarded-for", b"203.0.113.5, 10.0.0.1"),
        ],
        "client": ("127.0.0.1", 50000),
    }
    assert extract_client_identifier(scope_api_key).startswith("apikey:")

    scope_bearer = {
        "headers": [
            (b"authorization", b"Bearer jwt-token"),
            (b"x-forwarded-for", b"203.0.113.5"),
        ],
        "client": ("127.0.0.1", 50000),
    }
    assert extract_client_identifier(scope_bearer).startswith("bearer:")

    scope_xff = {
        "headers": [(b"x-forwarded-for", b"203.0.113.5, 10.0.0.1")],
        "client": ("127.0.0.1", 50000),
    }
    assert extract_client_identifier(scope_xff) == "ip:203.0.113.5"

    scope_ip = {"headers": [], "client": ("192.168.1.42", 12345)}
    assert extract_client_identifier(scope_ip) == "ip:192.168.1.42"

    assert extract_client_identifier({"headers": []}) == "ip:unknown"


@pytest.mark.api
def test_rate_limit_general_routes_returns_429_and_headers():
    """Verify general routes enforce threshold and attach standard X-RateLimit-* headers."""
    app = _build_rate_limited_test_app(general_limit=4, heavy_limit=2)
    with TestClient(app) as tc:
        for i in range(4):
            resp = tc.get("/api/v1/graph/nodes")
            assert resp.status_code == 200
            assert resp.headers["X-RateLimit-Limit"] == "4"
            assert resp.headers["X-RateLimit-Remaining"] == str(4 - (i + 1))
            assert int(resp.headers["X-RateLimit-Reset"]) > 0

        # 5th request exceeds quota -> 429 Too Many Requests
        blocked = tc.get("/api/v1/graph/nodes")
        assert blocked.status_code == 429
        assert blocked.headers["X-RateLimit-Limit"] == "4"
        assert blocked.headers["X-RateLimit-Remaining"] == "0"
        assert int(blocked.headers["Retry-After"]) >= 1

        body = blocked.json()
        assert body["error"]["status_code"] == 429
        assert body["error"]["error_code"] == "RATE_LIMIT_EXCEEDED"


@pytest.mark.api
def test_rate_limit_heavy_gnn_routes_stricter_quota():
    """Verify heavy GNN simulation routes apply stricter rate limits independently."""
    app = _build_rate_limited_test_app(general_limit=10, heavy_limit=2)
    with TestClient(app) as tc:
        # 2 allowed GNN requests
        assert tc.post("/api/v1/predictions/ripple").status_code == 200
        r2 = tc.post("/api/v1/predictions/ripple")
        assert r2.status_code == 200
        assert r2.headers["X-RateLimit-Limit"] == "2"
        assert r2.headers["X-RateLimit-Remaining"] == "0"

        # 3rd GNN request blocked with 429
        r3 = tc.post("/api/v1/predictions/ripple")
        assert r3.status_code == 429

        # General routes remain unaffected in their own tier bucket
        general_resp = tc.get("/api/v1/graph/nodes")
        assert general_resp.status_code == 200
        assert general_resp.headers["X-RateLimit-Limit"] == "10"


@pytest.mark.api
def test_rate_limit_health_exemptions_and_client_isolation():
    """Verify health probes bypass limiting and different API keys have separate quotas."""
    app = _build_rate_limited_test_app(general_limit=2, heavy_limit=1)
    with TestClient(app) as tc:
        # Exhaust quota for key-A
        assert tc.get("/api/v1/graph/nodes", headers={"X-API-Key": "key-A"}).status_code == 200
        assert tc.get("/api/v1/graph/nodes", headers={"X-API-Key": "key-A"}).status_code == 200
        assert tc.get("/api/v1/graph/nodes", headers={"X-API-Key": "key-A"}).status_code == 429

        # Key-B still has full quota
        resp_b = tc.get("/api/v1/graph/nodes", headers={"X-API-Key": "key-B"})
        assert resp_b.status_code == 200
        assert resp_b.headers["X-RateLimit-Remaining"] == "1"

        # Health probe never gets blocked regardless of client bursts
        for _ in range(10):
            health_resp = tc.get("/health", headers={"X-API-Key": "key-A"})
            assert health_resp.status_code == 200
            assert "X-RateLimit-Limit" not in health_resp.headers


@pytest.mark.integration
@pytest.mark.asyncio
async def test_concurrent_rate_limit_enforcement():
    """Verify sliding window enforces exact limit under concurrent async bursts."""
    app = _build_rate_limited_test_app(general_limit=5, heavy_limit=2)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        tasks = [ac.get("/api/v1/graph/nodes") for _ in range(12)]
        responses = await asyncio.gather(*tasks)

    status_codes = [r.status_code for r in responses]
    assert status_codes.count(200) == 5
    assert status_codes.count(429) == 7


@pytest.mark.api
def test_main_app_attaches_rate_limiter_middleware():
    """Verify create_app() wires RateLimitMiddleware and exposes rate limit headers."""
    app = create_app()
    assert hasattr(app.state, "rate_limiter")
    with TestClient(app) as tc:
        resp = tc.get("/api/v1/graph/metrics")
        assert resp.status_code == 200
        assert "X-RateLimit-Limit" in resp.headers
        assert "X-RateLimit-Remaining" in resp.headers
        assert "X-RateLimit-Reset" in resp.headers
