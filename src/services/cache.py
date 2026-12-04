"""Dual-tier LRU + Redis caching adapter for AtmoGraph supply chain topology queries.

Provides:
- L1 in-memory bounded LRU cache with monotonic TTL expiration and eviction metrics
- Optional L2 Redis distributed cache using safe JSON serialization (no pickle)
- Automatic resilient fallback to L1 LRU when Redis is unconfigured or unreachable
- Prefix-based cache invalidation when disruptions or NLP alerts mutate graph state
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass
import inspect
import json
import threading
import time
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple, Union

from src.core.config import get_settings
from src.core.logging import get_logger

try:
    import redis.asyncio as aioredis
except ImportError:  # pragma: no cover
    aioredis = None  # type: ignore

logger = get_logger("atmograph.services.cache")


def build_cache_key(namespace: str, **params: Any) -> str:
    """Build a canonical, deterministic cache key for parameterized queries."""
    clean_ns = namespace.strip().strip(":")
    if not params:
        return clean_ns
    normalized = []
    for key in sorted(params.keys()):
        val = params[key]
        if val is None:
            continue
        if hasattr(val, "value"):
            val = val.value
        normalized.append(f"{key}={val}")
    if not normalized:
        return clean_ns
    return f"{clean_ns}:{'&'.join(normalized)}"


@dataclass
class _CacheEntry:
    """Internal L1 cache item storing payload and monotonic expiry timestamp."""

    value: Any
    expires_at: float


class LRUCacheTier:
    """Thread-safe bounded in-memory LRU cache with per-entry TTL expiration."""

    def __init__(self, max_entries: int = 256, default_ttl_seconds: int = 60) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        if default_ttl_seconds < 1:
            raise ValueError("default_ttl_seconds must be >= 1")

        self.max_entries = max_entries
        self.default_ttl_seconds = default_ttl_seconds
        self._store: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._lock = threading.RLock()

        # Observability counters
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.expirations = 0
        self.writes = 0

    def get(self, key: str) -> Optional[Any]:
        """Return cached value if present and unexpired, else None."""
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self.misses += 1
                return None

            if now >= entry.expires_at:
                del self._store[key]
                self.expirations += 1
                self.misses += 1
                return None

            self._store.move_to_end(key)
            self.hits += 1
            return entry.value

    def set(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
        """Insert or update an item, evicting the least recently used entry if full."""
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl_seconds
        if ttl <= 0:
            self.delete(key)
            return

        expires_at = time.monotonic() + float(ttl)
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = _CacheEntry(value=value, expires_at=expires_at)
            self.writes += 1

            while len(self._store) > self.max_entries:
                self._store.popitem(last=False)
                self.evictions += 1

    def delete(self, key: str) -> bool:
        """Remove a single key from L1 cache."""
        with self._lock:
            existed = self._store.pop(key, None) is not None
            return existed

    def delete_prefix(self, prefix: str) -> int:
        """Remove all keys beginning with prefix."""
        with self._lock:
            matching = [k for k in self._store.keys() if k.startswith(prefix)]
            for key in matching:
                del self._store[key]
            return len(matching)

    def clear(self) -> int:
        """Purge all entries from L1 cache."""
        with self._lock:
            count = len(self._store)
            self._store.clear()
            return count

    def stats(self) -> Dict[str, Any]:
        """Return current capacity and hit/miss telemetry for L1 LRU."""
        with self._lock:
            now = time.monotonic()
            expired_keys = [k for k, entry in self._store.items() if now >= entry.expires_at]
            for key in expired_keys:
                del self._store[key]
                self.expirations += 1

            total_reads = self.hits + self.misses
            hit_rate = round((self.hits / total_reads) * 100.0, 2) if total_reads else 0.0
            return {
                "size": len(self._store),
                "max_entries": self.max_entries,
                "default_ttl_seconds": self.default_ttl_seconds,
                "hits": self.hits,
                "misses": self.misses,
                "writes": self.writes,
                "evictions": self.evictions,
                "expirations": self.expirations,
                "hit_rate_pct": hit_rate,
            }


class RedisCacheAdapter:
    """Async Redis L2 cache adapter with JSON serialization and resilient fallback."""

    def __init__(
        self,
        redis_url: Optional[str] = None,
        key_prefix: str = "atmograph:cache:",
        connect_timeout: float = 1.0,
        client: Any = None,
    ) -> None:
        self.redis_url = (redis_url or "").strip() or None
        self.key_prefix = key_prefix
        self.connect_timeout = connect_timeout
        self._client: Any = client
        self.connected: bool = client is not None
        self.mode: str = "redis_connected" if client is not None else "lru_fallback"

        # Telemetry counters
        self.hits = 0
        self.misses = 0
        self.writes = 0
        self.errors = 0

    def _prefixed(self, key: str) -> str:
        return f"{self.key_prefix}{key}"

    async def connect(self) -> bool:
        """Attempt non-blocking connection to Redis if configured; fall back safely on failure."""
        if self._client is not None:
            try:
                await self._client.ping()
                self.connected = True
                self.mode = "redis_connected"
                return True
            except Exception as exc:
                self._mark_disconnected(f"Injected Redis ping failed: {exc}")
                return False

        if not self.redis_url or aioredis is None:
            self.connected = False
            self.mode = "lru_fallback"
            return False

        try:
            client = aioredis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=self.connect_timeout,
                socket_timeout=self.connect_timeout,
            )
            await client.ping()
            self._client = client
            self.connected = True
            self.mode = "redis_connected"
            logger.info("Connected L2 Redis topology cache", extra={"mode": self.mode})
            return True
        except Exception as exc:
            self._mark_disconnected(f"Redis unavailable ({exc}); operating in L1 LRU fallback mode")
            return False

    def _mark_disconnected(self, reason: str) -> None:
        self.connected = False
        self.mode = "lru_fallback"
        self.errors += 1
        logger.warning(reason, extra={"cache_mode": self.mode})

    async def get(self, key: str) -> Optional[Any]:
        """Fetch and JSON-deserialize value from Redis, returning None on miss or error."""
        if not self.connected or self._client is None:
            return None
        try:
            raw = await self._client.get(self._prefixed(key))
            if raw is None:
                self.misses += 1
                return None
            self.hits += 1
            return json.loads(raw)
        except Exception as exc:
            self.misses += 1
            self._mark_disconnected(f"Redis read failed for '{key}': {exc}")
            return None

    async def set(self, key: str, value: Any, ttl_seconds: int) -> bool:
        """Serialize value to JSON and persist in Redis with TTL."""
        if not self.connected or self._client is None or ttl_seconds <= 0:
            return False
        try:
            encoded = json.dumps(value, default=str)
            await self._client.set(self._prefixed(key), encoded, ex=int(ttl_seconds))
            self.writes += 1
            return True
        except Exception as exc:
            self._mark_disconnected(f"Redis write failed for '{key}': {exc}")
            return False

    async def delete(self, key: str) -> int:
        """Delete exact key from Redis if connected."""
        if not self.connected or self._client is None:
            return 0
        try:
            deleted = await self._client.delete(self._prefixed(key))
            return int(deleted or 0)
        except Exception as exc:
            self._mark_disconnected(f"Redis delete failed for '{key}': {exc}")
            return 0

    async def delete_prefix(self, prefix: str) -> int:
        """Scan and delete Redis keys matching prefix without blocking keys command."""
        if not self.connected or self._client is None:
            return 0
        pattern = f"{self._prefixed(prefix)}*"
        try:
            keys_to_delete = []
            async for matched_key in self._client.scan_iter(match=pattern, count=100):
                keys_to_delete.append(matched_key)
            if not keys_to_delete:
                return 0
            deleted = await self._client.delete(*keys_to_delete)
            return int(deleted or 0)
        except Exception as exc:
            self._mark_disconnected(f"Redis prefix invalidation failed for '{prefix}': {exc}")
            return 0

    async def close(self) -> None:
        """Close underlying Redis client connections gracefully."""
        if self._client is not None:
            try:
                aclose = getattr(self._client, "aclose", None)
                if callable(aclose):
                    await aclose()
                else:
                    close = getattr(self._client, "close", None)
                    if callable(close):
                        res = close()
                        if inspect.isawaitable(res):
                            await res
            except Exception as exc:
                logger.warning(f"Error closing Redis client: {exc}")
            finally:
                self._client = None
        self.connected = False
        self.mode = "lru_fallback"

    def stats(self) -> Dict[str, Any]:
        """Return L2 Redis connectivity and read/write telemetry."""
        total_reads = self.hits + self.misses
        hit_rate = round((self.hits / total_reads) * 100.0, 2) if total_reads else 0.0
        return {
            "configured": self.redis_url is not None or self._client is not None,
            "connected": self.connected,
            "mode": self.mode,
            "hits": self.hits,
            "misses": self.misses,
            "writes": self.writes,
            "errors": self.errors,
            "hit_rate_pct": hit_rate,
        }


class DualTierTopologyCache:
    """Coordinated L1 (LRU) + L2 (Redis) cache for supply chain topology queries."""

    TOPOLOGY_MUTATION_PREFIXES: Tuple[str, ...] = (
        "topology",
        "nodes",
        "node:",
        "edges",
        "metrics",
    )

    def __init__(
        self,
        enabled: bool = True,
        max_entries: int = 256,
        default_ttl_seconds: int = 60,
        redis_url: Optional[str] = None,
        redis_connect_timeout: float = 1.0,
        key_prefix: str = "atmograph:cache:",
        redis_client: Any = None,
    ) -> None:
        self.enabled = enabled
        self.default_ttl_seconds = default_ttl_seconds
        self.l1 = LRUCacheTier(max_entries=max_entries, default_ttl_seconds=default_ttl_seconds)
        self.l2 = RedisCacheAdapter(
            redis_url=redis_url,
            key_prefix=key_prefix,
            connect_timeout=redis_connect_timeout,
            client=redis_client,
        )
        self._lock: Optional[asyncio.Lock] = None

    def _get_lock(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    async def initialize(self) -> bool:
        """Initialize optional L2 Redis connection during application startup."""
        if not self.enabled:
            return False
        return await self.l2.connect()

    async def shutdown(self) -> None:
        """Flush state and close Redis connection cleanly."""
        await self.l2.close()

    async def get_with_source(self, key: str) -> Tuple[Optional[Any], str]:
        """Lookup key across L1 LRU then L2 Redis, backfilling L1 on L2 hits."""
        if not self.enabled:
            return None, "bypass"

        l1_val = self.l1.get(key)
        if l1_val is not None:
            return l1_val, "l1_lru"

        l2_val = await self.l2.get(key)
        if l2_val is not None:
            self.l1.set(key, l2_val, ttl_seconds=self.default_ttl_seconds)
            return l2_val, "l2_redis"

        return None, "miss"

    async def get(self, key: str) -> Optional[Any]:
        """Retrieve cached payload if available in L1 or L2."""
        val, _ = await self.get_with_source(key)
        return val

    async def set(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
        """Store payload in both L1 LRU and L2 Redis (when connected)."""
        if not self.enabled:
            return
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl_seconds
        self.l1.set(key, value, ttl_seconds=ttl)
        await self.l2.set(key, value, ttl_seconds=ttl)

    async def get_or_set(
        self,
        key: str,
        loader: Callable[[], Union[Awaitable[Any], Any]],
        ttl_seconds: Optional[int] = None,
    ) -> Tuple[Any, str]:
        """Read-through helper returning `(payload, cache_source)`."""
        cached, source = await self.get_with_source(key)
        if cached is not None:
            return cached, source

        async with self._get_lock():
            cached_again, source_again = await self.get_with_source(key)
            if cached_again is not None:
                return cached_again, source_again

            result = loader()
            if inspect.isawaitable(result):
                result = await result

            await self.set(key, result, ttl_seconds=ttl_seconds)
            return result, ("bypass" if not self.enabled else "miss")

    async def delete(self, key: str) -> None:
        """Evict exact key from L1 and L2."""
        self.l1.delete(key)
        await self.l2.delete(key)

    async def invalidate_prefix(self, prefix: str) -> Dict[str, int]:
        """Evict all keys matching a namespace prefix across L1 and L2."""
        l1_removed = self.l1.delete_prefix(prefix)
        l2_removed = await self.l2.delete_prefix(prefix)
        return {"l1_removed": l1_removed, "l2_removed": l2_removed}

    async def invalidate_topology(self) -> Dict[str, int]:
        """Invalidate mutable live graph queries after disruption or NLP alert ingestion."""
        l1_total = 0
        l2_total = 0
        for prefix in self.TOPOLOGY_MUTATION_PREFIXES:
            res = await self.invalidate_prefix(prefix)
            l1_total += res["l1_removed"]
            l2_total += res["l2_removed"]
        return {"l1_removed": l1_total, "l2_removed": l2_total}

    async def clear_all(self) -> Dict[str, int]:
        """Flush all L1 and L2 entries inside the configured namespace."""
        l1_removed = self.l1.clear()
        l2_removed = await self.l2.delete_prefix("")
        return {"l1_removed": l1_removed, "l2_removed": l2_removed}

    def get_metrics(self) -> Dict[str, Any]:
        """Collect combined L1/L2 hit, miss, eviction, and fallback telemetry."""
        return {
            "enabled": self.enabled,
            "mode": "dual_tier_redis_lru" if self.l2.connected else "l1_lru_only",
            "l1_lru": self.l1.stats(),
            "l2_redis": self.l2.stats(),
        }


_cache_instance: Optional[DualTierTopologyCache] = None


def get_topology_cache() -> DualTierTopologyCache:
    """Return process-wide singleton DualTierTopologyCache configured from Settings."""
    global _cache_instance
    if _cache_instance is None:
        settings = get_settings()
        _cache_instance = DualTierTopologyCache(
            enabled=settings.cache_enabled,
            max_entries=settings.cache_max_entries,
            default_ttl_seconds=settings.cache_default_ttl_seconds,
            redis_url=settings.redis_url,
            redis_connect_timeout=settings.redis_connect_timeout,
            key_prefix=settings.cache_key_prefix,
        )
    return _cache_instance


def reset_topology_cache() -> None:
    """Reset module-level cache singleton (primarily for test isolation)."""
    global _cache_instance
    _cache_instance = None
