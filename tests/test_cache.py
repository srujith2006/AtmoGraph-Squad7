"""Unit and API integration tests for the Day 19 Dual-Tier LRU & Redis Cache."""

from __future__ import annotations

import fnmatch
import pytest
from starlette.testclient import TestClient

import src.api.routes.graph as graph_routes
from src.services.cache import (
    DualTierTopologyCache,
    LRUCacheTier,
    RedisCacheAdapter,
    build_cache_key,
    reset_topology_cache,
)


class FakeAsyncRedis:
    """Deterministic in-memory async Redis stub for unit testing L2 behavior."""

    def __init__(
        self,
        fail_on_ping: bool = False,
        fail_on_get: bool = False,
        fail_on_set: bool = False,
        fail_on_delete: bool = False,
    ) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.fail_on_ping = fail_on_ping
        self.fail_on_get = fail_on_get
        self.fail_on_set = fail_on_set
        self.fail_on_delete = fail_on_delete
        self.closed = False

    async def ping(self) -> bool:
        if self.fail_on_ping:
            raise ConnectionError("Simulated Redis ping timeout")
        return True

    async def get(self, key: str):
        if self.fail_on_get:
            raise ConnectionError("Simulated Redis read timeout")
        return self.data.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        if self.fail_on_set:
            raise ConnectionError("Simulated Redis write timeout")
        self.data[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def delete(self, *keys: str) -> int:
        if self.fail_on_delete:
            raise ConnectionError("Simulated Redis delete timeout")
        removed = 0
        for key in keys:
            if key in self.data:
                del self.data[key]
                removed += 1
        return removed

    async def scan_iter(self, match: str = "*", count: int = 100):
        for key in list(self.data.keys()):
            if fnmatch.fnmatch(key, match):
                yield key

    async def aclose(self) -> None:
        self.closed = True


@pytest.fixture
def isolated_cache():
    """Ensure every test gets a fresh cache singleton."""
    reset_topology_cache()
    yield
    reset_topology_cache()


@pytest.mark.unit
def test_build_cache_key_determinism():
    """Canonical key builder sorts parameters and skips None filters."""
    key_a = build_cache_key("nodes", status="Active", country=None, node_type="supplier")
    key_b = build_cache_key("nodes", node_type="supplier", status="Active")
    assert key_a == key_b == "nodes:node_type=supplier&status=Active"
    assert build_cache_key("topology:") == "topology"


@pytest.mark.unit
def test_lru_eviction_and_promotion():
    """L1 LRU evicts least recently used entries and promotes accessed keys."""
    lru = LRUCacheTier(max_entries=2, default_ttl_seconds=60)
    lru.set("k1", {"id": 1})
    lru.set("k2", {"id": 2})

    # Access k1 so k2 becomes the least recently used entry
    assert lru.get("k1") == {"id": 1}
    lru.set("k3", {"id": 3})

    assert lru.get("k2") is None
    assert lru.get("k1") == {"id": 1}
    assert lru.get("k3") == {"id": 3}

    stats = lru.stats()
    assert stats["evictions"] == 1
    assert stats["hits"] == 3
    assert stats["misses"] == 1
    assert stats["hit_rate_pct"] == 75.0


@pytest.mark.unit
def test_lru_ttl_expiration_and_prefix_delete(monkeypatch):
    """Expired keys are purged on read and prefix invalidation targets only matching namespaces."""
    fake_now = [100.0]
    monkeypatch.setattr("src.services.cache.time.monotonic", lambda: fake_now[0])

    lru = LRUCacheTier(max_entries=10, default_ttl_seconds=30)
    lru.set("topology:full", {"nodes": 10}, ttl_seconds=10)
    lru.set("nodes:all", [1, 2, 3], ttl_seconds=60)
    lru.set("nodes:port", [4], ttl_seconds=60)

    assert lru.get("topology:full") == {"nodes": 10}
    fake_now[0] += 11.0
    assert lru.get("topology:full") is None
    assert lru.stats()["expirations"] >= 1

    removed = lru.delete_prefix("nodes:")
    assert removed == 2
    assert lru.get("nodes:all") is None

    with pytest.raises(ValueError):
        LRUCacheTier(max_entries=0, default_ttl_seconds=10)
    with pytest.raises(ValueError):
        LRUCacheTier(max_entries=10, default_ttl_seconds=0)


@pytest.mark.asyncio
@pytest.mark.unit
async def test_dual_tier_redis_backfill_and_invalidation():
    """Dual-tier cache reads L2 Redis on L1 miss, backfills L1, and invalidates prefixes across both tiers."""
    fake_redis = FakeAsyncRedis()
    cache = DualTierTopologyCache(
        max_entries=16,
        default_ttl_seconds=60,
        redis_client=fake_redis,
    )
    assert await cache.initialize() is True

    await cache.set("topology:full", {"total_nodes": 10})
    assert "atmograph:cache:topology:full" in fake_redis.data

    # Simulate cold L1 in another worker while L2 Redis stays warm
    cache.l1.clear()
    payload, source = await cache.get_with_source("topology:full")
    assert payload == {"total_nodes": 10}
    assert source == "l2_redis"

    # Next read must hit L1 directly after backfill
    payload2, source2 = await cache.get_with_source("topology:full")
    assert payload2 == {"total_nodes": 10}
    assert source2 == "l1_lru"

    inv = await cache.invalidate_topology()
    assert inv["l1_removed"] >= 1
    assert inv["l2_removed"] >= 1
    assert await cache.get("topology:full") is None

    await cache.shutdown()
    assert fake_redis.closed is True


@pytest.mark.asyncio
@pytest.mark.unit
async def test_redis_resilient_fallback_on_failure():
    """Connection errors during Redis ping or read trigger graceful fallback to L1 LRU."""
    failing_redis = FakeAsyncRedis(fail_on_ping=True)
    cache = DualTierTopologyCache(redis_client=failing_redis)
    connected = await cache.initialize()
    assert connected is False
    assert cache.l2.mode == "lru_fallback"

    # Writes and reads still succeed via L1 LRU
    await cache.set("metrics:summary", {"score": 91.5})
    val, src = await cache.get_with_source("metrics:summary")
    assert val == {"score": 91.5}
    assert src == "l1_lru"

    # Mid-flight Redis read error safely degrades L2 without crashing caller
    degrading_redis = FakeAsyncRedis(fail_on_get=True)
    adapter = RedisCacheAdapter(client=degrading_redis)
    assert await adapter.get("missing-key") is None
    assert adapter.connected is False
    assert adapter.errors >= 1


@pytest.mark.api
def test_graph_endpoints_caching_and_invalidation(client: TestClient, isolated_cache):
    """Verify X-Cache MISS -> HIT-L1-LRU transitions and invalidation on mutations."""
    # Preserve mock state across mutation assertion
    saved_nodes = {k: v.model_copy(deep=True) for k, v in graph_routes._MOCK_NODES.items()}
    saved_edges = {k: v.model_copy(deep=True) for k, v in graph_routes._MOCK_EDGES.items()}
    try:
        r1 = client.get("/api/v1/graph/topology")
        assert r1.status_code == 200
        assert r1.headers.get("X-Cache") == "MISS"

        r2 = client.get("/api/v1/graph/topology")
        assert r2.status_code == 200
        assert r2.headers.get("X-Cache") == "HIT-L1-LRU"
        assert r2.json()["total_nodes"] == r1.json()["total_nodes"]

        # Metrics and edges also participate in LRU caching
        m1 = client.get("/api/v1/graph/metrics")
        m2 = client.get("/api/v1/graph/metrics")
        assert m1.headers.get("X-Cache") == "MISS"
        assert m2.headers.get("X-Cache") == "HIT-L1-LRU"

        e1 = client.get("/api/v1/graph/edges?active_disruption=true")
        e2 = client.get("/api/v1/graph/edges?active_disruption=true")
        assert e1.headers.get("X-Cache") == "MISS"
        assert e2.headers.get("X-Cache") == "HIT-L1-LRU"

        # Synthetic endpoint caches heavy graph payloads
        s1 = client.get("/api/v1/graph/synthetic?node_count=40&edge_density=1.5&seed=19")
        s2 = client.get("/api/v1/graph/synthetic?node_count=40&edge_density=1.5&seed=19")
        assert s1.status_code == 200
        assert s1.headers.get("X-Cache") == "MISS"
        assert s2.headers.get("X-Cache") == "HIT-L1-LRU"

        # Simulated disruption invalidates topology/metrics/edges caches
        sim = client.post(
            "/api/v1/graph/simulate-disruption",
            json={
                "target_node_id": "node-1",
                "new_risk_level": "High",
                "disruption_description": "Day 19 cache invalidation check",
                "delay_added_days": 5.0,
            },
        )
        assert sim.status_code == 200
        assert sim.headers.get("X-Cache") == "INVALIDATED"

        r3 = client.get("/api/v1/graph/topology")
        assert r3.status_code == 200
        assert r3.headers.get("X-Cache") == "MISS"
        updated_node1 = next(n for n in r3.json()["nodes"] if n["id"] == "node-1")
        assert updated_node1["risk_level"] == "High"

        # Health endpoint reports live cache telemetry
        hc = client.get("/health/cache")
        assert hc.status_code == 200
        telemetry = hc.json()
        assert telemetry["enabled"] is True
        assert telemetry["l1_lru"]["hits"] >= 3
        assert telemetry["l1_lru"]["misses"] >= 4

        # NLP ingestion also invalidates live cached topology
        assert client.get("/api/v1/graph/topology").headers.get("X-Cache") == "HIT-L1-LRU"
        nlp_res = client.post(
            "/api/v1/nlp/ingest",
            json={
                "title": "Port of Yokohama Delay",
                "article": "Severe typhoon delays vessels docking at Yokohama container terminals.",
                "source": "Day 19 Integration Test",
                "entities": [{"id": "E1", "name": "Yokohama", "type": "GPE", "confidence": 0.95}],
                "detected_risks": [{"risk": "Typhoon", "location": "Yokohama", "severity": "HIGH"}],
                "confidence_score": 0.91,
            },
        )
        assert nlp_res.status_code == 201
        after_nlp = client.get("/api/v1/graph/topology")
        assert after_nlp.status_code == 200
        assert after_nlp.headers.get("X-Cache") == "MISS"
    finally:
        graph_routes._MOCK_NODES.clear()
        graph_routes._MOCK_NODES.update(saved_nodes)
        graph_routes._MOCK_EDGES.clear()
        graph_routes._MOCK_EDGES.update(saved_edges)
        reset_topology_cache()


@pytest.mark.asyncio
@pytest.mark.unit
async def test_cache_bypass_clear_and_write_error_fallback():
    """Verify disabled bypass mode, full clear, and Redis write/delete error fallback."""
    disabled_cache = DualTierTopologyCache(enabled=False)
    assert await disabled_cache.initialize() is False
    val, src = await disabled_cache.get_or_set("k", lambda: {"ok": True})
    assert val == {"ok": True}
    assert src == "bypass"

    fake = FakeAsyncRedis()
    cache = DualTierTopologyCache(redis_client=fake)
    await cache.set("topology:1", {"a": 1})
    await cache.set("metrics:1", {"b": 2})
    cleared = await cache.clear_all()
    assert cleared["l1_removed"] == 2
    assert cleared["l2_removed"] == 2

    write_err_adapter = RedisCacheAdapter(client=FakeAsyncRedis(fail_on_set=True))
    assert await write_err_adapter.set("k", {"v": 1}, ttl_seconds=10) is False
    assert write_err_adapter.connected is False

    del_err_adapter = RedisCacheAdapter(client=FakeAsyncRedis(fail_on_delete=True))
    assert await del_err_adapter.delete("k") == 0
    assert del_err_adapter.connected is False
