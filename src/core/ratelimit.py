"""Pure ASGI in-memory sliding-window rate limiting middleware for AtmoGraph.

Protects FastAPI routes and heavy GNN simulation endpoints against API abuse,
burst floods, and brute-force attempts using a thread-safe timestamp deque
with automatic expired-entry eviction.
"""

from collections import defaultdict, deque
import hashlib
import json
import threading
import time
from typing import Deque, Dict, Iterable, Optional, Tuple

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.core.exceptions import build_error_payload
from src.core.logging import get_logger

logger = get_logger("atmograph.ratelimit")

DEFAULT_EXEMPT_PATHS = (
    "/health",
    "/health/ping",
    "/health/neo4j",
    "/docs",
    "/redoc",
    "/openapi.json",
)

DEFAULT_HEAVY_PREFIXES = (
    "/api/v1/predictions/ripple",
    "/api/v1/graph/simulate",
    "/api/v1/graph/synthetic",
    "/api/v1/graph/benchmark",
)


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window request tracker."""

    def __init__(
        self,
        general_limit: int = 120,
        heavy_limit: int = 30,
        window_seconds: int = 60,
        heavy_prefixes: Iterable[str] = DEFAULT_HEAVY_PREFIXES,
        exempt_paths: Iterable[str] = DEFAULT_EXEMPT_PATHS,
    ) -> None:
        self.general_limit = max(1, int(general_limit))
        self.heavy_limit = max(1, int(heavy_limit))
        self.window_seconds = max(1, int(window_seconds))
        self.heavy_prefixes = tuple(heavy_prefixes)
        self.exempt_paths = set(exempt_paths)

        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._total_blocked = 0
        self._total_allowed = 0

    def is_exempt(self, path: str) -> bool:
        """Return True if path bypasses rate limiting (health probes, OpenAPI docs)."""
        return path in self.exempt_paths

    def resolve_limit(self, path: str) -> Tuple[str, int]:
        """Determine bucket tier name and request limit for a given request path."""
        for prefix in self.heavy_prefixes:
            if path.startswith(prefix):
                return "heavy", self.heavy_limit
        return "general", self.general_limit

    def check_request(
        self,
        client_key: str,
        path: str,
        now: Optional[float] = None,
    ) -> Tuple[bool, int, int, int, int]:
        """Evaluate whether a request is allowed under the sliding window.

        Returns:
            (allowed, limit, remaining, reset_epoch, retry_after_seconds)
        """
        current_mono = time.monotonic() if now is None else now
        current_epoch = int(time.time())
        tier, limit = self.resolve_limit(path)
        bucket_key = f"{tier}:{client_key}"
        cutoff = current_mono - self.window_seconds

        with self._lock:
            timestamps = self._buckets[bucket_key]
            # Evict expired timestamps outside the active sliding window
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            used = len(timestamps)
            if used >= limit:
                oldest = timestamps[0]
                retry_after = max(1, int((oldest + self.window_seconds) - current_mono + 0.999))
                reset_epoch = current_epoch + retry_after
                self._total_blocked += 1
                return False, limit, 0, reset_epoch, retry_after

            timestamps.append(current_mono)
            remaining = max(0, limit - len(timestamps))
            oldest = timestamps[0]
            reset_in = max(1, int((oldest + self.window_seconds) - current_mono + 0.999))
            reset_epoch = current_epoch + reset_in
            self._total_allowed += 1
            return True, limit, remaining, reset_epoch, 0

    def prune_stale_buckets(self, now: Optional[float] = None) -> int:
        """Remove completely expired client buckets to guarantee bounded memory usage."""
        current_mono = time.monotonic() if now is None else now
        cutoff = current_mono - self.window_seconds
        removed = 0
        with self._lock:
            stale_keys = []
            for key, timestamps in self._buckets.items():
                while timestamps and timestamps[0] <= cutoff:
                    timestamps.popleft()
                if not timestamps:
                    stale_keys.append(key)
            for key in stale_keys:
                del self._buckets[key]
                removed += 1
        return removed

    def reset(self) -> None:
        """Clear all tracked client rate limit windows and counters."""
        with self._lock:
            self._buckets.clear()
            self._total_blocked = 0
            self._total_allowed = 0

    def get_stats(self) -> Dict[str, int]:
        """Return diagnostic metrics on active buckets and allowed/blocked counts."""
        with self._lock:
            return {
                "active_buckets": len(self._buckets),
                "total_allowed": self._total_allowed,
                "total_blocked": self._total_blocked,
                "general_limit": self.general_limit,
                "heavy_limit": self.heavy_limit,
                "window_seconds": self.window_seconds,
            }


def extract_client_identifier(scope: Scope) -> str:
    """Derive a stable rate-limit key from API key, Bearer token, X-Forwarded-For, or client IP."""
    raw_headers = dict(scope.get("headers") or [])

    api_key = raw_headers.get(b"x-api-key")
    if api_key:
        digest = hashlib.sha256(api_key).hexdigest()[:16]
        return f"apikey:{digest}"

    auth_header = raw_headers.get(b"authorization")
    if auth_header and auth_header.lower().startswith(b"bearer "):
        token_bytes = auth_header[7:].strip()
        if token_bytes:
            digest = hashlib.sha256(token_bytes).hexdigest()[:16]
            return f"bearer:{digest}"

    forwarded_for = raw_headers.get(b"x-forwarded-for")
    if forwarded_for:
        first_ip = forwarded_for.decode("latin-1").split(",")[0].strip()
        if first_ip:
            return f"ip:{first_ip}"

    client = scope.get("client")
    if client and len(client) >= 1 and client[0]:
        return f"ip:{client[0]}"

    return "ip:unknown"


class RateLimitMiddleware:
    """Pure ASGI sliding-window rate-limiting middleware."""

    def __init__(
        self,
        app: ASGIApp,
        limiter: Optional[SlidingWindowRateLimiter] = None,
        enabled: bool = True,
        general_limit: int = 120,
        heavy_limit: int = 30,
        window_seconds: int = 60,
    ) -> None:
        self.app = app
        self.enabled = enabled
        self.limiter = limiter or SlidingWindowRateLimiter(
            general_limit=general_limit,
            heavy_limit=heavy_limit,
            window_seconds=window_seconds,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self.enabled or scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "/")
        if self.limiter.is_exempt(path):
            await self.app(scope, receive, send)
            return

        client_key = extract_client_identifier(scope)
        allowed, limit, remaining, reset_epoch, retry_after = self.limiter.check_request(
            client_key=client_key,
            path=path,
        )

        rate_headers = [
            (b"x-ratelimit-limit", str(limit).encode("ascii")),
            (b"x-ratelimit-remaining", str(remaining).encode("ascii")),
            (b"x-ratelimit-reset", str(reset_epoch).encode("ascii")),
        ]

        if not allowed:
            logger.warning(
                f"Rate limit exceeded for key='{client_key}' on path='{path}' (limit={limit}/{self.limiter.window_seconds}s)",
                extra={"client_key": client_key, "path": path, "limit": limit, "retry_after": retry_after},
            )
            payload = build_error_payload(
                status_code=429,
                error_code="RATE_LIMIT_EXCEEDED",
                message=(
                    f"Rate limit exceeded ({limit} requests per {self.limiter.window_seconds}s). "
                    f"Retry after {retry_after} seconds."
                ),
                details={
                    "limit": limit,
                    "window_seconds": self.limiter.window_seconds,
                    "retry_after_seconds": retry_after,
                },
            )
            body = json.dumps(payload).encode("utf-8")
            response_headers = [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"retry-after", str(retry_after).encode("ascii")),
                *rate_headers,
            ]
            await send({
                "type": "http.response.start",
                "status": 429,
                "headers": response_headers,
            })
            await send({
                "type": "http.response.body",
                "body": body,
                "more_body": False,
            })
            return

        async def send_with_rate_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                headers.extend(rate_headers)
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_rate_headers)
