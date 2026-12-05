"""Asynchronous Neo4j connection pool manager with retry logic, pooling, and resilient mock fallbacks.

Provides resilient graph query execution, automated reconnection with exponential backoff,
and diagnostic health checks for AtmoGraph.
"""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, AsyncGenerator, Dict, List, Optional
import uuid

from src.core.config import Settings, get_settings
from src.core.logging import get_logger, request_id_ctx
from src.core.exceptions import GraphDatabaseConnectionError

logger = get_logger("atmograph.neo4j")

# Gracefully handle optional neo4j driver import
try:
    from neo4j import AsyncGraphDatabase, AsyncDriver, Driver
    from neo4j.exceptions import ServiceUnavailable, AuthError, Neo4jError
    HAS_NEO4J_LIB = True
except ImportError:  # pragma: no cover
    HAS_NEO4J_LIB = False
    AsyncGraphDatabase = None  # type: ignore
    AsyncDriver = None  # type: ignore


_DEFAULT_CYPHER_SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent.parent / "scripts" / "init_neo4j_indexes.cypher"
)
_DDL_NAME_PATTERN = re.compile(
    r"CREATE\s+(?:FULLTEXT\s+)?(?:CONSTRAINT|INDEX)\s+([a-zA-Z0-9_]+)",
    re.IGNORECASE,
)


def load_cypher_index_statements(cypher_path: Optional[Path] = None) -> List[str]:
    """Parse idempotent Cypher index and constraint DDL statements from disk."""
    target = Path(cypher_path) if cypher_path else _DEFAULT_CYPHER_SCHEMA_PATH
    if not target.exists():
        logger.warning(f"Cypher index schema file not found: {target}")
        return []

    raw_text = target.read_text(encoding="utf-8")
    cleaned_lines = [
        line
        for line in raw_text.splitlines()
        if not line.strip().startswith("//") and not line.strip().startswith("--")
    ]
    joined = "\n".join(cleaned_lines)
    return [stmt.strip() for stmt in joined.split(";") if stmt.strip()]


@dataclass
class SessionLease:
    """Tracks an active Neo4j session checkout for connection leak detection."""

    lease_id: str
    query_preview: str
    request_id: str
    acquired_at_monotonic: float
    acquired_at_iso: str


class ConnectionLeakDetector:
    """Monitors Neo4j session checkouts, durations, and potential unclosed connection leaks."""

    def __init__(self, max_pool_size: int = 50, leak_threshold_seconds: float = 10.0) -> None:
        self.max_pool_size = max(1, max_pool_size)
        self.leak_threshold_seconds = max(0.01, leak_threshold_seconds)
        self._active_leases: Dict[str, SessionLease] = {}
        self._lock = threading.RLock()
        self.total_acquired: int = 0
        self.total_closed: int = 0
        self.total_failed: int = 0
        self.peak_concurrent: int = 0
        self.total_duration_ms: float = 0.0

    def acquire(self, query_preview: str = "session") -> str:
        """Register an active session checkout and return its unique lease ID."""
        lease_id = f"lease-{uuid.uuid4().hex[:10]}"
        now_mono = time.monotonic()
        lease = SessionLease(
            lease_id=lease_id,
            query_preview=query_preview.strip()[:80] or "session",
            request_id=request_id_ctx.get() or "system",
            acquired_at_monotonic=now_mono,
            acquired_at_iso=datetime.now(timezone.utc).isoformat(),
        )
        with self._lock:
            self._active_leases[lease_id] = lease
            self.total_acquired += 1
            if len(self._active_leases) > self.peak_concurrent:
                self.peak_concurrent = len(self._active_leases)
        return lease_id

    def release(self, lease_id: str, failed: bool = False) -> float:
        """Close an active session lease and record its elapsed duration in milliseconds."""
        now_mono = time.monotonic()
        with self._lock:
            lease = self._active_leases.pop(lease_id, None)
            if lease is None:
                return 0.0
            elapsed_ms = max(0.0, (now_mono - lease.acquired_at_monotonic) * 1000.0)
            self.total_closed += 1
            if failed:
                self.total_failed += 1
            self.total_duration_ms += elapsed_ms
            return round(elapsed_ms, 3)

    def detect_leaks(self, threshold_seconds: Optional[float] = None) -> Dict[str, Any]:
        """Inspect currently checked-out sessions and identify leases older than threshold."""
        limit = threshold_seconds if threshold_seconds is not None else self.leak_threshold_seconds
        now_mono = time.monotonic()
        with self._lock:
            leaked: List[Dict[str, Any]] = []
            for lease in self._active_leases.values():
                age = now_mono - lease.acquired_at_monotonic
                if age >= limit:
                    leaked.append({
                        "lease_id": lease.lease_id,
                        "age_seconds": round(age, 3),
                        "request_id": lease.request_id,
                        "query_preview": lease.query_preview,
                        "acquired_at": lease.acquired_at_iso,
                    })

            active_count = len(self._active_leases)
            avg_duration = (
                round(self.total_duration_ms / self.total_closed, 3)
                if self.total_closed
                else 0.0
            )
            utilization = round((active_count / self.max_pool_size) * 100.0, 2)
            return {
                "max_pool_size": self.max_pool_size,
                "leak_threshold_seconds": limit,
                "active_sessions": active_count,
                "leaked_session_count": len(leaked),
                "leak_detected": len(leaked) > 0,
                "leaked_sessions": leaked,
                "peak_concurrent_sessions": self.peak_concurrent,
                "pool_utilization_pct": utilization,
                "total_acquired": self.total_acquired,
                "total_closed": self.total_closed,
                "total_failed": self.total_failed,
                "avg_session_duration_ms": avg_duration,
            }

    def reclaim_stale_leases(self, max_age_seconds: Optional[float] = None) -> int:
        """Reclaim tracked leases exceeding max_age_seconds (0 reclaims all active leases)."""
        limit = self.leak_threshold_seconds if max_age_seconds is None else max_age_seconds
        now_mono = time.monotonic()
        with self._lock:
            stale_ids = [
                lid
                for lid, lease in self._active_leases.items()
                if (now_mono - lease.acquired_at_monotonic) >= limit
            ]
            for lid in stale_ids:
                self._active_leases.pop(lid, None)
            return len(stale_ids)


class Neo4jConnectionPool:
    """Asynchronous Neo4j driver manager supporting connection pooling, retries, and fallback."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self._driver: Optional[Any] = None
        self._is_connected: bool = False
        self._is_fallback_mode: bool = False
        self._mock_data_cache: Optional[Dict[str, Any]] = None
        self._applied_indexes: List[str] = []
        self._indexes_initialized: bool = False
        self.leak_detector = ConnectionLeakDetector(
            max_pool_size=self.settings.neo4j_max_connection_pool_size,
            leak_threshold_seconds=self.settings.neo4j_leak_threshold_seconds,
        )

    @property
    def is_connected(self) -> bool:
        """Return True if connected to live Neo4j database."""
        return self._is_connected

    @property
    def is_fallback_mode(self) -> bool:
        """Return True if currently operating in mock fallback mode."""
        return self._is_fallback_mode

    async def connect(self, max_retries: int = 3, initial_delay: float = 0.5) -> bool:
        """Initialize connection pool with exponential backoff retries.

        Falls back to mock graph mode if database is unreachable.
        """
        if not HAS_NEO4J_LIB:
            logger.warning("neo4j library not found in environment. Operating in mock fallback mode.")
            self._activate_fallback_mode("Neo4j driver library not installed")
            return False

        delay = initial_delay
        last_error: Optional[Exception] = None

        for attempt in range(1, max_retries + 1):
            try:
                logger.info(
                    f"Attempting Neo4j connection to {self.settings.neo4j_uri} (Attempt {attempt}/{max_retries})",
                    extra={"uri": self.settings.neo4j_uri, "database": self.settings.neo4j_database}
                )

                self._driver = AsyncGraphDatabase.driver(
                    self.settings.neo4j_uri,
                    auth=(self.settings.neo4j_user, self.settings.neo4j_password),
                    max_connection_pool_size=self.settings.neo4j_max_connection_pool_size,
                    connection_timeout=self.settings.neo4j_connection_timeout,
                )

                # Verify connectivity with timeout
                await asyncio.wait_for(
                    self._driver.verify_connectivity(),
                    timeout=self.settings.neo4j_connection_timeout
                )

                self._is_connected = True
                self._is_fallback_mode = False
                logger.info("Successfully established connection to Neo4j database pool.")
                return True

            except Exception as exc:
                last_error = exc
                logger.warning(
                    f"Neo4j connection attempt {attempt} failed: {str(exc)}. Retrying in {delay}s...",
                    extra={"attempt": attempt, "error": str(exc)}
                )
                if self._driver:
                    await self._driver.close()
                    self._driver = None

                if attempt < max_retries:
                    await asyncio.sleep(delay)
                    delay *= 2.0

        # All retries exhausted -> Activate graceful fallback mode
        self._activate_fallback_mode(str(last_error))
        return False

    def _activate_fallback_mode(self, reason: str) -> None:
        """Activate in-memory fallback mock graph so services remain functional."""
        self._is_connected = False
        self._is_fallback_mode = True
        logger.warning(
            f"Neo4j live connection unavailable ({reason}). Active in Mock Fallback Mode.",
            extra={"fallback_mode": True, "reason": reason}
        )
        self._load_mock_data()

    def _load_mock_data(self) -> Dict[str, Any]:
        """Load mock topology from repository files or generate synthetic graph."""
        if self._mock_data_cache is not None:
            return self._mock_data_cache

        # Check teammate mock supply chain path
        candidates = [
            os.path.join("backend", "data", "mock_supply_chain.json"),
            os.path.join("..", "backend", "data", "mock_supply_chain.json"),
        ]
        for path in candidates:
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        self._mock_data_cache = json.load(f)
                        return self._mock_data_cache
                except Exception:
                    pass

        # Fallback synthetic graph data
        self._mock_data_cache = {
            "suppliers": [{"id": "S001", "name": "Apex Mining", "country": "Australia", "risk_level": "Low"}],
            "factories": [{"id": "F001", "name": "Taiwan Assembly", "country": "Taiwan", "risk_level": "Low"}],
            "ports": [{"id": "P001", "name": "Port of Singapore", "country": "Singapore"}],
            "warehouses": [{"id": "W001", "name": "Rotterdam Hub", "country": "Netherlands"}],
            "retailers": [{"id": "R001", "name": "US Retailer", "country": "USA"}],
            "relationships": [
                {"type": "SUPPLIES_TO", "from_id": "S001", "to_id": "F001", "lead_time_days": 14},
                {"type": "SHIPS_TO", "from_id": "F001", "to_id": "P001", "lead_time_days": 6},
                {"type": "TRANSPORTS_TO", "from_id": "P001", "to_id": "W001", "lead_time_days": 20},
                {"type": "DISTRIBUTES_TO", "from_id": "W001", "to_id": "R001", "lead_time_days": 4},
            ]
        }
        return self._mock_data_cache

    @asynccontextmanager
    async def acquire_session(self, query_preview: str = "cypher") -> AsyncGenerator[Optional[Any], None]:
        """Acquire a tracked Neo4j session (or None in mock mode) with leak-safe cleanup."""
        lease_id = self.leak_detector.acquire(query_preview=query_preview)
        failed = False
        try:
            if self._is_connected and self._driver:
                async with self._driver.session(database=self.settings.neo4j_database) as session:
                    yield session
            else:
                yield None
        except Exception:
            failed = True
            raise
        finally:
            self.leak_detector.release(lease_id, failed=failed)

    async def execute_query(
        self,
        query: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Execute a Cypher query asynchronously.

        If live database is not connected, gracefully executes against mock state.
        """
        if self._is_connected and self._driver:
            try:
                async with self.acquire_session(query_preview=query) as session:
                    result = await session.run(query, parameters or {})
                    records = [record.data() async for record in result]
                    return records
            except Exception as exc:
                logger.error(f"Neo4j query execution failed: {str(exc)}", exc_info=True)
                raise GraphDatabaseConnectionError(f"Cypher query execution error: {str(exc)}")

        # Track mock fallback execution cleanly as well
        async with self.acquire_session(query_preview=query):
            logger.debug(f"Executing Cypher query in mock fallback mode: {query[:60]}...")
            mock_data = self._load_mock_data()
            ingested_alerts = mock_data.get("ingested_alerts", [])

            # Simple pattern responses for common queries
            q_upper = query.upper()
            if "COUNT(N)" in q_upper:
                total_nodes = (
                    len(mock_data.get("suppliers", [])) +
                    len(mock_data.get("factories", [])) +
                    len(mock_data.get("ports", [])) +
                    len(mock_data.get("warehouses", [])) +
                    len(mock_data.get("retailers", [])) +
                    len(ingested_alerts)
                )
                return [{"total_nodes": total_nodes}]
            elif "COUNT(R)" in q_upper or "RELATIONSHIPS" in q_upper:
                return [{"total_relationships": len(mock_data.get("relationships", []))}]

            return [{"status": "mock_executed", "result": mock_data}]

    async def ensure_indexes(self, cypher_path: Optional[Path] = None) -> Dict[str, Any]:
        """Apply idempotent Cypher uniqueness constraints and performance indexes."""
        statements = load_cypher_index_statements(cypher_path)
        applied_names: List[str] = []
        constraints_count = 0
        indexes_count = 0

        for stmt in statements:
            match = _DDL_NAME_PATTERN.search(stmt)
            if match:
                applied_names.append(match.group(1))
            if "CONSTRAINT" in stmt.upper():
                constraints_count += 1
            else:
                indexes_count += 1

        if self._is_connected and self._driver:
            executed = 0
            for stmt in statements:
                await self.execute_query(stmt)
                executed += 1
            self._applied_indexes = applied_names
            self._indexes_initialized = True
            logger.info(
                f"Verified {executed} Neo4j Cypher schema statements ({constraints_count} constraints, {indexes_count} indexes)."
            )
            return {
                "mode": "live",
                "initialized": True,
                "statements_executed": executed,
                "constraints_count": constraints_count,
                "indexes_count": indexes_count,
                "applied_names": applied_names,
            }

        self._applied_indexes = applied_names
        self._indexes_initialized = True
        return {
            "mode": "mock_fallback",
            "initialized": True,
            "statements_validated": len(statements),
            "constraints_count": constraints_count,
            "indexes_count": indexes_count,
            "applied_names": applied_names,
        }

    def detect_leaks(self, threshold_seconds: Optional[float] = None) -> Dict[str, Any]:
        """Inspect active Neo4j session leases for potential connection leaks."""
        return self.leak_detector.detect_leaks(threshold_seconds=threshold_seconds)

    async def persist_nlp_disruption(
        self,
        alert_id: str,
        title: str,
        source: str,
        severity: str,
        location: Optional[str],
        published_at: str,
        matched_nodes: List[Dict[str, Any]],
        entities: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Persist NLP disruption alert, extracted entities, and node impacts to Neo4j or mock store."""
        cypher = """
        MERGE (a:DisruptionAlert {alert_id: $alert_id})
        SET a.title = $title,
            a.source = $source,
            a.severity = $severity,
            a.location = $location,
            a.published_at = $published_at
        WITH a
        FOREACH (m IN $matched_nodes |
            MERGE (n:SupplyChainNode {id: m.node_id})
            SET n.name = m.node_name,
                n.country = m.country,
                n.risk_level = m.new_risk_level,
                n.status = CASE
                    WHEN m.new_risk_level IN ['High', 'Critical'] THEN 'Disrupted'
                    ELSE 'Degraded'
                END
            MERGE (a)-[:IMPACTS {matched_entity: m.matched_entity}]->(n)
        )
        FOREACH (ent IN $entities |
            MERGE (e:NLPEntity {name: ent.name, type: ent.type})
            MERGE (a)-[:MENTIONS {confidence: ent.confidence}]->(e)
        )
        RETURN a.alert_id AS alert_id
        """
        params = {
            "alert_id": alert_id,
            "title": title,
            "source": source,
            "severity": severity,
            "location": location or "Global",
            "published_at": published_at,
            "matched_nodes": matched_nodes,
            "entities": entities,
        }

        if self._is_connected and self._driver:
            try:
                await self.execute_query(cypher, params)
                logger.info(f"Persisted NLP alert '{alert_id}' and {len(entities)} entities to live Neo4j")
                return {
                    "persisted": True,
                    "mode": "live",
                    "entities_inserted": len(entities),
                    "nodes_updated": len(matched_nodes),
                }
            except Exception as exc:
                logger.warning(f"Live Neo4j persistence failed, recording in fallback repository: {exc}")

        mock_data = self._load_mock_data()
        ingested = mock_data.setdefault("ingested_alerts", [])
        ingested.append({
            "alert_id": alert_id,
            "title": title,
            "severity": severity,
            "location": location or "Global",
            "entities_count": len(entities),
            "matched_nodes_count": len(matched_nodes),
        })
        rels = mock_data.setdefault("relationships", [])
        for m in matched_nodes:
            rels.append({
                "type": "IMPACTS",
                "from_id": alert_id,
                "to_id": m.get("node_id"),
                "severity": severity,
            })

        return {
            "persisted": True,
            "mode": "mock_fallback",
            "entities_inserted": len(entities),
            "nodes_updated": len(matched_nodes),
        }

    async def check_health(self) -> Dict[str, Any]:
        """Inspect health, latency, node counts, and operational mode of Neo4j pool."""
        start_time = time.perf_counter()

        leak_snapshot = self.detect_leaks()
        pool_telemetry = {
            **leak_snapshot,
            "indexes_initialized": self._indexes_initialized,
            "registered_index_count": len(self._applied_indexes),
        }

        if self._is_connected and self._driver:
            try:
                records = await self.execute_query("MATCH (n) RETURN count(n) AS total_nodes")
                latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
                node_count = records[0]["total_nodes"] if records else 0

                return {
                    "status": "connected",
                    "mode": "live",
                    "latency_ms": latency_ms,
                    "database": self.settings.neo4j_database,
                    "uri": self.settings.neo4j_uri,
                    "node_count": node_count,
                    "is_fallback": False,
                    "pool_telemetry": pool_telemetry,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            except Exception as exc:
                logger.warning(f"Neo4j live health check probe failed: {str(exc)}")

        # Fallback diagnostics
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
        mock_data = self._load_mock_data()
        total_nodes = (
            len(mock_data.get("suppliers", [])) +
            len(mock_data.get("factories", [])) +
            len(mock_data.get("ports", [])) +
            len(mock_data.get("warehouses", [])) +
            len(mock_data.get("retailers", [])) +
            len(mock_data.get("ingested_alerts", []))
        )
        total_relationships = len(mock_data.get("relationships", []))

        return {
            "status": "degraded_mock_fallback",
            "mode": "mock_fallback",
            "latency_ms": latency_ms,
            "database": self.settings.neo4j_database,
            "uri": self.settings.neo4j_uri,
            "node_count": total_nodes,
            "relationship_count": total_relationships,
            "is_fallback": True,
            "note": "AuraDB/local Neo4j instance offline. Mock graph repository is active.",
            "pool_telemetry": pool_telemetry,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    async def close(self) -> None:
        """Close driver pool and release network sockets."""
        leak_report = self.detect_leaks(threshold_seconds=0.0)
        if leak_report["active_sessions"] > 0:
            logger.warning(
                f"Closing Neo4j pool with {leak_report['active_sessions']} unclosed session lease(s)",
                extra={"leaked_sessions": leak_report["leaked_sessions"]},
            )
            self.leak_detector.reclaim_stale_leases(max_age_seconds=0.0)
        if self._driver:
            logger.info("Closing Neo4j connection pool...")
            await self._driver.close()
            self._driver = None
            self._is_connected = False


# Module singleton instance
_neo4j_pool_instance: Optional[Neo4jConnectionPool] = None


def get_neo4j_pool() -> Neo4jConnectionPool:
    """Retrieve application-wide Neo4jConnectionPool singleton."""
    global _neo4j_pool_instance
    if _neo4j_pool_instance is None:
        _neo4j_pool_instance = Neo4jConnectionPool()
    return _neo4j_pool_instance
