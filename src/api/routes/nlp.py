"""NLP Ingestion API Bridge receiving spaCy and HuggingFace NER disruption entities.

Provides webhook ingestion, automatic graph entity linking, live disruption propagation,
and historical alert query routes.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import uuid
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Header, HTTPException, Query, status

from src.core.config import get_settings
from src.core.logging import get_logger
from src.core.exceptions import EntityNotFoundError, PayloadValidationError
from src.core.neo4j import get_neo4j_pool
from src.ml.text_extractor import extract_signals_from_unstructured_text
from src.services.cache import get_topology_cache
from src.services.gnn_bridge import get_gnn_bridge
from src.services.websocket_manager import get_connection_manager
from src.utils.sanitizer import detect_injection_threats, sanitize_text
from src.schemas.graph import (
    DisruptionSeverity,
    NodeType,
    RiskLevel,
    NodeStatus,
    NLPDisruptionAlert,
    SupplyChainNode,
    ShippingRouteEdge,
    RelationshipType,
    TransportMode,
)
from src.schemas.nlp import (
    NLPBatchIngestRequest,
    NLPBatchIngestResponse,
    NLPIngestRequest,
    NLPIngestResponse,
    MatchedNodeImpact,
)
import src.api.routes.graph as graph_state

logger = get_logger("atmograph.nlp")

router = APIRouter(prefix="/nlp", tags=["NLP Ingestion Engine"])

# In-memory storage for processed disruption alerts
_PROCESSED_ALERTS: Dict[str, NLPDisruptionAlert] = {}


def _resolve_entities_to_graph_nodes(
    request: NLPIngestRequest,
    target_severity: DisruptionSeverity,
) -> List[MatchedNodeImpact]:
    """Link extracted news entities to supply chain graph nodes and apply risk state changes."""
    matched_nodes: List[MatchedNodeImpact] = []
    seen_node_ids = set()

    # Search tokens from named entities, detected risks, and Week 3 metadata
    search_terms = set()
    for ent in request.entities:
        search_terms.add(ent.name.strip().lower())
    for risk in request.detected_risks:
        if risk.location:
            search_terms.add(risk.location.strip().lower())
        for affected in risk.affected_entities:
            search_terms.add(affected.strip().lower())
    if isinstance(request.metadata, dict):
        for port_name in request.metadata.get("found_ports", []) or []:
            if isinstance(port_name, str) and port_name.strip():
                search_terms.add(port_name.strip().lower())
        region_val = request.metadata.get("region")
        if isinstance(region_val, str) and region_val.strip():
            search_terms.add(region_val.strip().lower())

    # Map DisruptionSeverity to Node RiskLevel
    risk_mapping = {
        DisruptionSeverity.LOW: RiskLevel.LOW,
        DisruptionSeverity.MEDIUM: RiskLevel.MEDIUM,
        DisruptionSeverity.HIGH: RiskLevel.HIGH,
        DisruptionSeverity.CRITICAL: RiskLevel.CRITICAL,
    }
    new_risk = risk_mapping.get(target_severity, RiskLevel.HIGH)

    # Search against existing nodes in graph state
    for node_id, node in graph_state._MOCK_NODES.items():
        if node_id in seen_node_ids:
            continue

        node_name_lower = node.name.lower()
        country_lower = node.country.lower()
        location_lower = (node.location or "").lower()
        key_output_lower = (node.key_output or "").lower()

        matched_term = None
        for term in search_terms:
            if len(term) < 3:
                continue
            if (
                term in node_name_lower
                or term in country_lower
                or term in location_lower
                or term in key_output_lower
            ):
                matched_term = term
                break

        if matched_term:
            prev_risk = node.risk_level
            # Apply disruption to node state
            node.risk_level = new_risk
            node.status = NodeStatus.DISRUPTED if new_risk in (RiskLevel.HIGH, RiskLevel.CRITICAL) else NodeStatus.DEGRADED
            node.metadata["last_nlp_incident"] = request.title
            node.metadata["nlp_matched_term"] = matched_term
            node.metadata["nlp_ingested_at"] = datetime.now(timezone.utc).isoformat()

            # Propagate delays to connected routes
            for edge in graph_state._MOCK_EDGES.values():
                if edge.from_id == node_id or edge.to_id == node_id:
                    edge.active_disruption = True
                    edge.lead_time_days += 10.0
                    edge.risk_multiplier = 3.0
                    edge.notes = f"Delayed by NLP detected event: {request.title}"

            seen_node_ids.add(node_id)
            matched_nodes.append(
                MatchedNodeImpact(
                    node_id=node.id,
                    node_name=node.name,
                    country=node.country,
                    matched_entity=matched_term,
                    previous_risk_level=prev_risk,
                    new_risk_level=new_risk,
                    disruption_applied=True,
                )
            )

    primary_loc = (
        request.detected_risks[0].location.strip().lower()
        if request.detected_risks and request.detected_risks[0].location
        else ""
    )
    if primary_loc and len(matched_nodes) > 1:
        matched_nodes.sort(
            key=lambda m: (
                0
                if (primary_loc in m.node_name.lower() or primary_loc in m.country.lower() or primary_loc == m.matched_entity)
                else 1
            )
        )

    return matched_nodes


@router.post("/ingest", response_model=NLPIngestResponse, status_code=status.HTTP_201_CREATED)
async def ingest_nlp_entities(
    payload: NLPIngestRequest,
    x_webhook_secret: Optional[str] = Header(None, alias="X-Webhook-Secret"),
) -> NLPIngestResponse:
    """Webhook endpoint receiving NLP entity extraction payloads from spaCy / HuggingFace pipelines.

    Resolves mentioned geopolitical entities and organizations onto graph nodes,
    updates risk states, and stores the processed alert.
    """
    settings = get_settings()

    # Optional webhook token authentication
    if x_webhook_secret is not None:
        if x_webhook_secret != settings.nlp_webhook_secret:
            logger.warning(
                "Unauthorized NLP ingestion webhook attempt: invalid secret header",
                extra={"provided_header": x_webhook_secret[:4] + "***"}
            )
            raise PayloadValidationError(
                message="Invalid webhook authentication secret header 'X-Webhook-Secret'.",
                details={"status": "unauthorized"}
            )

    if not payload.article or not payload.article.strip():
        raise PayloadValidationError(
            message="Article text cannot be empty.",
            details={"field": "article"}
        )

    # Reject explicit destructive Cypher injection payloads and sanitize XSS/HTML tags
    for field_name, raw_val in (("title", payload.title), ("article", payload.article)):
        threats = detect_injection_threats(raw_val)
        if "cypher_injection" in threats:
            logger.warning(f"Blocked suspected Cypher injection in NLP field '{field_name}'")
            raise PayloadValidationError(
                message=f"Unsafe Cypher query pattern detected in '{field_name}'.",
                details={"field": field_name, "threats": threats},
            )

    payload.article = sanitize_text(payload.article)
    if payload.title:
        payload.title = sanitize_text(payload.title, max_length=300)
    if payload.source:
        payload.source = sanitize_text(payload.source, max_length=150)
    if not payload.article:
        raise PayloadValidationError(
            message="Article text contains no valid content after sanitization.",
            details={"field": "article"},
        )

    # Auto-extract structured entities, risks, and severity when raw unstructured text is supplied
    if not payload.entities or not payload.detected_risks:
        extracted = extract_signals_from_unstructured_text(
            article=payload.article,
            title=payload.title,
            graph_nodes=list(graph_state._MOCK_NODES.values()),
        )
        if not payload.entities:
            payload.entities = extracted.entities
        if not payload.detected_risks:
            payload.detected_risks = extracted.detected_risks
        if not payload.relationships:
            payload.relationships = extracted.relationships

    # Determine dominant severity from detected risks
    severities = [r.severity for r in payload.detected_risks if r.severity]
    if DisruptionSeverity.CRITICAL in severities:
        applied_severity = DisruptionSeverity.CRITICAL
    elif DisruptionSeverity.HIGH in severities:
        applied_severity = DisruptionSeverity.HIGH
    elif DisruptionSeverity.MEDIUM in severities:
        applied_severity = DisruptionSeverity.MEDIUM
    else:
        applied_severity = DisruptionSeverity.LOW

    # 1. Resolve entities and update graph topology (or dynamically insert new hub if unmatched)
    matched_impacts = _resolve_entities_to_graph_nodes(payload, applied_severity)
    if not matched_impacts:
        fallback_loc = (
            (payload.detected_risks[0].location if payload.detected_risks else None)
            or (payload.entities[0].name if payload.entities else None)
        )
        if fallback_loc and len(fallback_loc.strip()) >= 3:
            new_node_id = f"node-nlp-{uuid.uuid4().hex[:6]}"
            risk_map = {
                DisruptionSeverity.LOW: RiskLevel.LOW,
                DisruptionSeverity.MEDIUM: RiskLevel.MEDIUM,
                DisruptionSeverity.HIGH: RiskLevel.HIGH,
                DisruptionSeverity.CRITICAL: RiskLevel.CRITICAL,
            }
            new_risk = risk_map.get(applied_severity, RiskLevel.HIGH)
            new_node = SupplyChainNode(
                id=new_node_id,
                name=f"{fallback_loc.strip()} Logistics Hub",
                node_type=NodeType.PORT,
                country=fallback_loc.strip(),
                location=fallback_loc.strip(),
                tier="NLP Inserted Hub",
                status=NodeStatus.DISRUPTED if new_risk in (RiskLevel.HIGH, RiskLevel.CRITICAL) else NodeStatus.DEGRADED,
                risk_level=new_risk,
                capacity="65%",
                lead_time="12 days",
                transit_method=TransportMode.OCEAN_FREIGHT,
                key_output="Inbound Maritime Freight",
                metadata={"last_nlp_incident": payload.title or "NLP Disruption"},
            )
            graph_state._MOCK_NODES[new_node_id] = new_node
            if "node-6" in graph_state._MOCK_EDGES or "node-6" in graph_state._MOCK_NODES:
                edge_id = f"e-{new_node_id}-6"
                graph_state._MOCK_EDGES[edge_id] = ShippingRouteEdge(
                    id=edge_id,
                    from_id=new_node_id,
                    to_id="node-6",
                    type=RelationshipType.SHIPS_TO,
                    transport_mode=TransportMode.OCEAN_FREIGHT,
                    lead_time_days=16.0,
                    risk_multiplier=3.0,
                    active_disruption=True,
                    notes=f"Dynamically linked by NLP event: {payload.title}",
                )
            matched_impacts.append(
                MatchedNodeImpact(
                    node_id=new_node_id,
                    node_name=new_node.name,
                    country=new_node.country,
                    matched_entity=fallback_loc.strip().lower(),
                    previous_risk_level=RiskLevel.LOW.value,
                    new_risk_level=new_risk.value if hasattr(new_risk, "value") else str(new_risk),
                    disruption_applied=True,
                )
            )

    impacted_node_ids = [m.node_id for m in matched_impacts]

    # 2. Construct Disruption Alert Record
    alert_id = f"alert-{uuid.uuid4().hex[:12]}"
    headline = payload.title or (payload.article.splitlines()[0] if payload.article else "Supply Chain Disruption Alert")
    primary_risk_name = payload.detected_risks[0].risk if payload.detected_risks else "Supply Chain Disruption"
    location_name = payload.detected_risks[0].location if payload.detected_risks else None

    alert_record = NLPDisruptionAlert(
        alert_id=alert_id,
        title=headline,
        source=payload.source or "spaCy / HuggingFace Ingestion",
        published_at=datetime.now(timezone.utc),
        severity=applied_severity,
        primary_risk=primary_risk_name,
        location=location_name,
        affected_node_ids=impacted_node_ids,
        entities=payload.entities,
        evidence_text=payload.article[:300],
        confidence_score=payload.confidence_score,
    )

    _PROCESSED_ALERTS[alert_id] = alert_record

    severity_str = (
        str(applied_severity.value)
        if hasattr(applied_severity, "value")
        else str(applied_severity)
    )

    # 3. Persist Disruption Alert, Entities, and Relationships into Neo4j Graph Pool
    neo4j_result = await get_neo4j_pool().persist_nlp_disruption(
        alert_id=alert_id,
        title=headline,
        source=alert_record.source,
        severity=severity_str,
        location=location_name,
        published_at=alert_record.published_at.isoformat(),
        matched_nodes=[m.model_dump() for m in matched_impacts],
        entities=[e.model_dump() for e in payload.entities],
    )

    # 4. Invalidate cached topology/metrics so dashboards observe the updated disruption state
    await get_topology_cache().invalidate_topology()

    # 5. Week 4 Real-Time ML -> WebSocket Stream: trigger GNN forecast & broadcast updates
    prediction_id: Optional[str] = None
    ws_sent = False
    ws_manager = get_connection_manager()
    for impact in matched_impacts:
        node_obj = graph_state._MOCK_NODES.get(impact.node_id)
        node_status = (
            str(node_obj.status.value if hasattr(node_obj.status, "value") else node_obj.status)
            if node_obj
            else "Disrupted"
        )
        await ws_manager.broadcast_node_risk_update(
            node_id=impact.node_id,
            node_name=impact.node_name,
            previous_risk=impact.previous_risk_level,
            new_risk=impact.new_risk_level,
            status=node_status,
            reason=headline,
        )
        ws_sent = True

    if impacted_node_ids:
        sev_enum = (
            applied_severity
            if isinstance(applied_severity, DisruptionSeverity)
            else DisruptionSeverity(str(applied_severity))
        )
        prediction = await get_gnn_bridge().predict_ripple_effect(
            root_node_id=impacted_node_ids[0],
            disruption_severity=sev_enum,
            alert_id=alert_id,
        )
        prediction_id = prediction.prediction_id
        p90 = prediction.predictions_by_horizon.get("90_day")
        await ws_manager.broadcast_ripple_event(
            prediction_id=prediction.prediction_id,
            root_node_id=prediction.root_node_id,
            root_node_name=prediction.root_node_name,
            severity=severity_str,
            critical_path=prediction.critical_delay_path,
            impacted_nodes_count=len(p90.impacted_nodes) if p90 else 0,
        )
        ws_sent = True

    logger.info(
        f"NLP disruption alert processed: {alert_id} - matched {len(matched_impacts)} nodes [neo4j={neo4j_result['mode']}]",
        extra={
            "alert_id": alert_id,
            "severity": severity_str,
            "matched_nodes_count": len(matched_impacts),
            "matched_node_ids": impacted_node_ids,
            "neo4j_mode": neo4j_result["mode"],
            "prediction_id": prediction_id,
        }
    )

    return NLPIngestResponse(
        status="ingested",
        alert_id=alert_id,
        title=headline,
        severity=severity_str,
        entities_count=len(payload.entities),
        matched_nodes_count=len(matched_impacts),
        matched_nodes=matched_impacts,
        neo4j_persisted=neo4j_result.get("persisted", True),
        neo4j_mode=neo4j_result.get("mode", "mock_fallback"),
        prediction_id=prediction_id,
        ws_broadcast_sent=ws_sent,
        ingested_at=datetime.now(timezone.utc),
    )


@router.post("/ingest-batch", response_model=NLPBatchIngestResponse, status_code=status.HTTP_201_CREATED)
async def ingest_nlp_batch(
    payload: Optional[NLPBatchIngestRequest] = None,
    use_week3_reviewed_sample: bool = Query(
        False,
        description="Load Lali's approved Week 3 reviewed JSON (AtmoGraph_Week3_ID3390_Reviewed.json) if no records are passed",
    ),
    limit: int = Query(default=25, ge=1, le=200, description="Maximum records to process per batch"),
) -> NLPBatchIngestResponse:
    """Ingest a batch of Week 3/4 GMRID NLP extraction records into Graph, Neo4j, GNN, and WS stream."""
    records_to_process: List[NLPIngestRequest] = []
    if payload and payload.records:
        records_to_process = payload.records[:limit]
    elif use_week3_reviewed_sample:
        sample_path = Path(__file__).resolve().parent.parent.parent.parent / "AtmoGraph_Week3_ID3390_Reviewed.json"
        if sample_path.exists():
            raw_obj = json.loads(sample_path.read_text(encoding="utf-8"))
            items = raw_obj if isinstance(raw_obj, list) else [raw_obj]
            records_to_process = [NLPIngestRequest.model_validate(item) for item in items[:limit]]

    if not records_to_process:
        raise PayloadValidationError(
            message="No NLP batch records supplied (pass records[] or set use_week3_reviewed_sample=true).",
            details={"field": "records"},
        )

    processed = 0
    failed = 0
    matched_total = 0
    alert_ids: List[str] = []
    errors: List[Dict[str, Any]] = []
    last_prediction_id: Optional[str] = None

    for idx, rec in enumerate(records_to_process):
        try:
            res = await ingest_nlp_entities(payload=rec, x_webhook_secret=None)
            processed += 1
            matched_total += res.matched_nodes_count
            alert_ids.append(res.alert_id)
            if res.prediction_id:
                last_prediction_id = res.prediction_id
        except Exception as exc:
            failed += 1
            errors.append({"index": idx, "record_id": rec.record_id, "error": str(exc)})

    return NLPBatchIngestResponse(
        status="batch_completed",
        total_submitted=len(records_to_process),
        processed_count=processed,
        failed_count=failed,
        total_matched_nodes=matched_total,
        alert_ids=alert_ids,
        prediction_id=last_prediction_id,
        errors=errors,
    )


@router.get("/alerts", response_model=List[NLPDisruptionAlert], status_code=status.HTTP_200_OK)
async def list_disruption_alerts(
    severity: Optional[DisruptionSeverity] = Query(None, description="Filter by disruption severity rating"),
    node_id: Optional[str] = Query(None, description="Filter alerts affecting a specific node ID"),
) -> List[NLPDisruptionAlert]:
    """Retrieve history of processed NLP disruption alerts."""
    alerts = list(_PROCESSED_ALERTS.values())
    if severity:
        alerts = [a for a in alerts if a.severity == severity]
    if node_id:
        alerts = [a for a in alerts if node_id in a.affected_node_ids]
    return sorted(alerts, key=lambda a: a.published_at, reverse=True)


@router.get("/alerts/{alert_id}", response_model=NLPDisruptionAlert, status_code=status.HTTP_200_OK)
async def get_disruption_alert_by_id(alert_id: str) -> NLPDisruptionAlert:
    """Retrieve detailed NLP disruption alert by its unique alert ID."""
    if alert_id not in _PROCESSED_ALERTS:
        raise EntityNotFoundError(entity_type="DisruptionAlert", entity_id=alert_id)
    return _PROCESSED_ALERTS[alert_id]


@router.delete("/alerts", status_code=status.HTTP_200_OK)
async def clear_alerts_for_testing():
    """Clear in-memory alert history for testing purposes."""
    _PROCESSED_ALERTS.clear()
    return {"status": "cleared", "total_alerts": 0}
