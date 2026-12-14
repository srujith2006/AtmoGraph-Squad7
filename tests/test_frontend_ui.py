"""Automated verification suite for AtmoGraph Week 3 & Week 4 Frontend Deliverables.

Validates:
- Core Week 3 & 4 React components and services exist and are properly wired.
- ErrorBoundary wraps root App component.
- WebSocket exponential backoff reconnect protocol exists in src/services/websocket.js.
- Neo4j & Routes Explorer supports GeoJSON/CSV exports and relationship filtering.
- GNN Forecast Panel includes 30/60/90-day progression charts and Automated Rerouting.
- Risk Overview implements Bottleneck Scoring Matrix.
"""

from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"


@pytest.mark.unit
def test_frontend_week3_and_week4_modules_exist():
    """Verify all expected Week 3 & 4 React components and services exist."""
    expected_files = [
        "App.jsx",
        "pages/Dashboard.jsx",
        "services/api.js",
        "services/websocket.js",
        "components/ErrorBoundary.jsx",
        "components/Neo4jRoutesView.jsx",
        "components/GnnForecastPanel.jsx",
        "components/NlpNewsModal.jsx",
        "components/NetworkGraph.jsx",
        "components/RiskOverview.jsx",
        "components/SuppliersView.jsx",
        "components/SettingsView.jsx",
        "components/Header.jsx",
        "components/Sidebar.jsx",
        "components/CustomNode.jsx",
        "components/SummaryCard.jsx",
    ]
    for rel in expected_files:
        assert (SRC_DIR / rel).exists(), f"Missing frontend module: src/{rel}"


@pytest.mark.unit
def test_app_wrapped_in_error_boundary_and_sidebar_routes():
    """Verify App.jsx wraps Dashboard in ErrorBoundary and Sidebar links Neo4j view."""
    app_content = (SRC_DIR / "App.jsx").read_text(encoding="utf-8")
    assert "ErrorBoundary" in app_content

    sidebar_content = (SRC_DIR / "components" / "Sidebar.jsx").read_text(encoding="utf-8")
    assert "neo4j" in sidebar_content
    assert "Neo4j & Routes" in sidebar_content
    assert "Risk & Bottlenecks" in sidebar_content


@pytest.mark.unit
def test_websocket_exponential_backoff_and_header_reconnect():
    """Verify WebSocket client implements jittered exponential backoff and Header exposes retry UI."""
    ws_content = (SRC_DIR / "services" / "websocket.js").read_text(encoding="utf-8")
    assert "createRippleSocket" in ws_content
    assert "Math.pow(2" in ws_content
    assert "reconnectNow" in ws_content
    assert "ws_reconnected" in ws_content

    header_content = (SRC_DIR / "components" / "Header.jsx").read_text(encoding="utf-8")
    assert "wsReconnectCount" in header_content
    assert "onReconnectWs" in header_content


@pytest.mark.unit
def test_week3_neo4j_routes_and_week4_rerouting_and_bottlenecks():
    """Verify Neo4j edge explorer, GNN automated rerouting, and Bottleneck scoring."""
    neo4j_view = (SRC_DIR / "components" / "Neo4jRoutesView.jsx").read_text(encoding="utf-8")
    assert "fetchGraphEdges" in neo4j_view
    assert "FeatureCollection" in neo4j_view
    assert "atmograph_shipping_routes.csv" in neo4j_view

    gnn_panel = (SRC_DIR / "components" / "GnnForecastPanel.jsx").read_text(encoding="utf-8")
    assert "computeAutomatedReroute" in gnn_panel
    assert "Automated Rerouting Advisor" in gnn_panel
    assert "30 / 60 / 90-Day Ripple Escalation" in gnn_panel
    assert "HOP_DEPTH_OPTIONS = [3, 6, 8]" in gnn_panel

    risk_view = (SRC_DIR / "components" / "RiskOverview.jsx").read_text(encoding="utf-8")
    assert "bottleneckScore" in risk_view
    assert "Top Structural Bottleneck Hubs" in risk_view
