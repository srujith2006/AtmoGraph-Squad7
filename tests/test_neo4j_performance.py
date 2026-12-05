"""Unit and API tests for Day 20 Neo4j Cypher indexes and connection leak detection."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import pytest
from starlette.testclient import TestClient

from src.core.config import Settings
from src.core.neo4j import (
    ConnectionLeakDetector,
    Neo4jConnectionPool,
    load_cypher_index_statements,
)


class _FakeResult:
    """Minimal async iterator simulating Neo4j Result cursor."""

    def __init__(self, rows=None) -> None:
        self._rows = list(rows or [])

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self._rows:
            raise StopAsyncIteration
        item = self._rows.pop(0)

        class _Row:
            def data(self):
                return item

        return _Row()


class _FakeSession:
    """Simulated async Neo4j session recording executed Cypher statements."""

    def __init__(self, executed: list[str]) -> None:
        self.executed = executed

    async def run(self, query: str, parameters=None):
        self.executed.append(query)
        return _FakeResult([{"total_nodes": 10}])


class _FakeDriver:
    """Simulated AsyncDriver providing tracked sessions."""

    def __init__(self) -> None:
        self.executed: list[str] = []
        self.closed = False

    @asynccontextmanager
    async def session(self, database: str = "neo4j"):
        yield _FakeSession(self.executed)

    async def close(self) -> None:
        self.closed = True


@pytest.mark.unit
def test_cypher_index_script_parses_cleanly():
    """Verify init_neo4j_indexes.cypher parses cleanly and uses Community-compatible DDL."""
    statements = load_cypher_index_statements()
    assert len(statements) >= 8

    joined = "\n".join(statements)
    assert "IF NOT EXISTS" in joined
    assert "supply_chain_node_id_unique" in joined
    assert "disruption_alert_id_unique" in joined
    assert "FULLTEXT INDEX supply_chain_search_idx" in joined
    assert "IS NODE KEY" not in joined.upper()

    # Non-existent script path returns empty list without crashing
    assert load_cypher_index_statements(Path("scripts/nonexistent_schema.cypher")) == []


@pytest.mark.asyncio
@pytest.mark.unit
async def test_ensure_indexes_mock_and_live_driver():
    """Verify ensure_indexes populates index registry in fallback and executes DDL on live drivers."""
    fallback_pool = Neo4jConnectionPool(settings=Settings())
    fallback_pool._activate_fallback_mode("Simulated offline mode")
    fb_res = await fallback_pool.ensure_indexes()
    assert fb_res["mode"] == "mock_fallback"
    assert fb_res["initialized"] is True
    assert fb_res["constraints_count"] >= 2
    assert fb_res["indexes_count"] >= 6

    fake_driver = _FakeDriver()
    live_pool = Neo4jConnectionPool(settings=Settings())
    live_pool._driver = fake_driver
    live_pool._is_connected = True
    live_res = await live_pool.ensure_indexes()
    assert live_res["mode"] == "live"
    assert live_res["statements_executed"] == len(fake_driver.executed)
    assert len(fake_driver.executed) >= 8
    await live_pool.close()
    assert fake_driver.closed is True


@pytest.mark.unit
def test_connection_leak_detector_tracks_and_reclaims_leaks(monkeypatch):
    """Verify unclosed leases older than threshold trigger leak alerts and reclaim clears them."""
    fake_clock = [1000.0]
    monkeypatch.setattr("src.core.neo4j.time.monotonic", lambda: fake_clock[0])

    detector = ConnectionLeakDetector(max_pool_size=20, leak_threshold_seconds=5.0)
    ok_lease = detector.acquire("MATCH (n:SupplyChainNode) RETURN n")
    fake_clock[0] += 0.25
    elapsed_ms = detector.release(ok_lease)
    assert elapsed_ms == 250.0

    leaked_lease = detector.acquire("MATCH (n)-[r*1..6]->(m) RETURN path")
    assert detector.detect_leaks()["leak_detected"] is False

    # Advance monotonic clock past threshold without releasing lease
    fake_clock[0] += 7.5
    report = detector.detect_leaks()
    assert report["leak_detected"] is True
    assert report["leaked_session_count"] == 1
    assert report["active_sessions"] == 1
    assert report["pool_utilization_pct"] == 5.0
    assert report["leaked_sessions"][0]["lease_id"] == leaked_lease
    assert report["leaked_sessions"][0]["age_seconds"] >= 7.5

    reclaimed = detector.reclaim_stale_leases()
    assert reclaimed == 1
    assert detector.detect_leaks()["leak_detected"] is False


@pytest.mark.asyncio
@pytest.mark.unit
async def test_acquire_session_releases_on_exception_and_close_warns():
    """Session context manager releases leases even on errors, and close() drains stale leases."""
    pool = Neo4jConnectionPool(settings=Settings())
    pool._activate_fallback_mode("Testing exception cleanup")

    with pytest.raises(RuntimeError):
        async with pool.acquire_session(query_preview="failing_query"):
            raise RuntimeError("Simulated Cypher failure")

    stats = pool.detect_leaks()
    assert stats["active_sessions"] == 0
    assert stats["total_closed"] == 1
    assert stats["total_failed"] == 1

    # Deliberately leave one dangling lease to verify pool.close() cleans it up
    dangling = pool.leak_detector.acquire("dangling_query")
    assert dangling.startswith("lease-")
    await pool.close()
    assert pool.detect_leaks()["active_sessions"] == 0


@pytest.mark.api
def test_health_neo4j_leaks_and_pool_telemetry_endpoint(client: TestClient):
    """Verify /health/neo4j and /health/neo4j/leaks expose index and leak telemetry."""
    res_health = client.get("/health/neo4j")
    assert res_health.status_code == 200
    data = res_health.json()
    assert "pool_telemetry" in data
    assert data["pool_telemetry"]["leak_detected"] is False
    assert data["pool_telemetry"]["indexes_initialized"] is True
    assert data["pool_telemetry"]["registered_index_count"] >= 8

    res_leaks = client.get("/health/neo4j/leaks")
    assert res_leaks.status_code == 200
    leak_data = res_leaks.json()
    assert leak_data["active_sessions"] == 0
    assert leak_data["leak_detected"] is False
    assert leak_data["indexes_initialized"] is True
    assert "supply_chain_node_id_unique" in leak_data["registered_indexes"]
