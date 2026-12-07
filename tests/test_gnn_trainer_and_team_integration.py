"""End-to-end team integration tests for Week 3/4 ML GNN, Lali GMRID JSON, WS stream, and UI."""

from __future__ import annotations

import json
from pathlib import Path
import pytest
from starlette.testclient import TestClient

import src.api.routes.graph as graph_routes
from src.ml.gnn_trainer import (
    FEATURE_NAMES,
    GraphSAGERippleRegressor,
    extract_graph_feature_matrix,
    train_and_save_gnn_model,
)
from src.schemas.graph import DisruptionSeverity
from src.services.cache import reset_topology_cache

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.unit
def test_graphsage_training_save_load_and_predictions(tmp_path):
    """Verify 2-layer GraphSAGE trains accurately on supply chain disruption features and serializes cleanly."""
    nodes = list(graph_routes._generate_default_nodes())
    edges = list(graph_routes._generate_default_edges())

    node_ids, feats, incoming = extract_graph_feature_matrix(
        nodes, edges, epicenter_node_id="node-4", severity=DisruptionSeverity.CRITICAL
    )
    assert len(node_ids) == len(nodes)
    assert len(feats[0]) == len(FEATURE_NAMES)

    ckpt_path = tmp_path / "test_gnn.pt"
    model, report = train_and_save_gnn_model(
        nodes=nodes,
        edges=edges,
        output_path=ckpt_path,
        epochs=60,
    )
    assert ckpt_path.exists()
    assert report.r2_score >= 0.80
    assert report.val_mae_days >= 0.0

    restored = GraphSAGERippleRegressor.load(ckpt_path)
    preds = restored.predict(nodes, edges, epicenter_node_id="node-6", severity=DisruptionSeverity.CRITICAL)
    assert "node-7" in preds
    assert preds["node-6"] > preds.get("node-1", 0.0)


@pytest.mark.api
def test_gnn_model_info_and_train_endpoints(client: TestClient):
    """Verify GET /api/v1/predictions/model-info and POST /api/v1/predictions/train endpoints."""
    res_info = client.get("/api/v1/predictions/model-info")
    assert res_info.status_code == 200
    info = res_info.json()
    assert info["architecture"] == "2-Layer GraphSAGE Node Regressor"
    assert info["weights_loaded_from_disk"] is True
    assert info["r2_score"] >= 0.85

    res_train = client.post("/api/v1/predictions/train?save_checkpoint=false")
    assert res_train.status_code == 200
    assert res_train.json()["model_version"] == "gnn-sage-v1.0.0"


@pytest.mark.api
def test_week3_lali_gmrid_json_ingest_and_batch_pipeline(client: TestClient):
    """Verify Lali's approved Week 3 ID 3390 JSON ingests directly and triggers GNN + WS broadcast."""
    sample_path = REPO_ROOT / "AtmoGraph_Week3_ID3390_Reviewed.json"
    assert sample_path.exists(), "AtmoGraph_Week3_ID3390_Reviewed.json missing from repository root"
    week3_record = json.loads(sample_path.read_text(encoding="utf-8"))

    saved_nodes = {k: v.model_copy(deep=True) for k, v in graph_routes._MOCK_NODES.items()}
    saved_edges = {k: v.model_copy(deep=True) for k, v in graph_routes._MOCK_EDGES.items()}
    try:
        res = client.post("/api/v1/nlp/ingest", json=week3_record)
        assert res.status_code == 201
        data = res.json()
        assert data["status"] == "ingested"
        assert data["severity"] == "HIGH"
        assert data["matched_nodes_count"] >= 1
        assert any(m["node_id"] == "node-10" for m in data["matched_nodes"])
        assert data["prediction_id"] is not None
        assert data["ws_broadcast_sent"] is True

        # Batch endpoint loads the reviewed sample seamlessly as well
        batch_res = client.post("/api/v1/nlp/ingest-batch?use_week3_reviewed_sample=true")
        assert batch_res.status_code == 201
        batch_data = batch_res.json()
        assert batch_data["processed_count"] == 1
        assert batch_data["failed_count"] == 0
        assert batch_data["total_matched_nodes"] >= 1
        assert batch_data["prediction_id"] is not None
    finally:
        graph_routes._MOCK_NODES.clear()
        graph_routes._MOCK_NODES.update(saved_nodes)
        graph_routes._MOCK_EDGES.clear()
        graph_routes._MOCK_EDGES.update(saved_edges)
        reset_topology_cache()


@pytest.mark.api
def test_realtime_ml_pipeline_streams_to_websocket_clients(client: TestClient):
    """Week 4 Real-Time Integration: ML ripple inference pushes live events to /ws/ripple-stream."""
    with client.websocket_connect("/ws/ripple-stream?client_id=ml-stream-verifier") as ws:
        welcome = ws.receive_json()
        assert welcome["type"] == "connection_established"

        pred_res = client.post(
            "/api/v1/predictions/ripple",
            json={"root_node_id": "node-4", "severity": "CRITICAL", "alert_id": "ws-live-check"},
        )
        assert pred_res.status_code == 200
        pred_id = pred_res.json()["prediction_id"]

        pushed = ws.receive_json()
        assert pushed["type"] == "gnn_ripple_broadcast"
        assert pushed["data"]["prediction_id"] == pred_id
        assert pushed["data"]["root_node_id"] == "node-4"


@pytest.mark.unit
def test_frontend_team_week3_week4_features_present():
    """Verify UI exports Excel reports alongside GeoJSON/CSV and includes Week 3 GMRID #3390 preset."""
    routes_view = (REPO_ROOT / "src" / "components" / "Neo4jRoutesView.jsx").read_text(encoding="utf-8")
    assert "handleExportExcel" in routes_view
    assert "getExportDownloadUrl" in routes_view
    assert "Excel (.xlsx)" in routes_view

    nlp_modal = (REPO_ROOT / "src" / "components" / "NlpNewsModal.jsx").read_text(encoding="utf-8")
    assert "Week 3 GMRID #3390" in nlp_modal
    assert "Auto-detect from text" in nlp_modal


@pytest.mark.api
def test_final_review_unstructured_text_to_gnn_multi_hop_delay_pipeline(client: TestClient):
    """Final Review Gate: raw unstructured news text auto-extracts entities & predicts multi-hop GNN delays."""
    saved_nodes = {k: v.model_copy(deep=True) for k, v in graph_routes._MOCK_NODES.items()}
    saved_edges = {k: v.model_copy(deep=True) for k, v in graph_routes._MOCK_EDGES.items()}
    try:
        res = client.post(
            "/api/v1/predictions/from-text",
            json={
                "title": "Transatlantic Freight Paralysis",
                "text": (
                    "A severe 3-month dockworkers strike at Rotterdam Gateway has halted semiconductor "
                    "and electronics exports to Munich Automotive Electronics."
                ),
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "predicted"
        assert body["inferred_severity"] == "CRITICAL"
        assert any(m["node_id"] == "node-6" for m in body["matched_nodes"])

        prediction = body["prediction"]
        assert prediction["root_node_id"] == "node-6"
        p30 = prediction["predictions_by_horizon"]["30_day"]
        p90 = prediction["predictions_by_horizon"]["90_day"]
        assert p30["mean_network_delay_days"] <= p90["mean_network_delay_days"]
        assert any(n["node_id"] == "node-7" for n in p90["impacted_nodes"])
    finally:
        graph_routes._MOCK_NODES.clear()
        graph_routes._MOCK_NODES.update(saved_nodes)
        graph_routes._MOCK_EDGES.clear()
        graph_routes._MOCK_EDGES.update(saved_edges)
        reset_topology_cache()
