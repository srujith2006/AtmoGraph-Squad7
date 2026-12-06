"""Pydantic schemas for NLP news ingestion webhook, entity extraction, and disruption alerts."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.schemas.graph import DisruptionSeverity, NLPExtractedEntity, NLPDisruptionAlert


class NLPRelationship(BaseModel):
    """Semantic relation between two extracted entities in breaking news text."""
    entity_1: str = Field(description="First entity mention")
    entity_2: str = Field(description="Second entity mention")
    relation: str = Field(description="Relation predicate: e.g. LOCATED_IN, CAUSES, AFFECTED_BY, EXPERIENCING")
    evidence: Optional[str] = Field(default=None, description="Supporting sentence excerpt")

    @model_validator(mode="before")
    @classmethod
    def normalize_week3_aliases(cls, data: Any) -> Any:
        """Accept both entity_1/entity_2/relation and Week 3 source/target/relationship keys."""
        if isinstance(data, dict):
            normalized = dict(data)
            if "entity_1" not in normalized and "source" in normalized:
                normalized["entity_1"] = normalized["source"]
            if "entity_2" not in normalized and "target" in normalized:
                normalized["entity_2"] = normalized["target"]
            if "relation" not in normalized and "relationship" in normalized:
                normalized["relation"] = normalized["relationship"]
            return normalized
        return data


class NLPDetectedRisk(BaseModel):
    """Domain risk event classified by NLP model."""
    risk: str = Field(description="Risk taxonomy description, e.g. 'Port congestion', 'Factory strike'")
    location: Optional[str] = Field(default=None, description="Geographic location of event")
    affected_entities: List[str] = Field(default_factory=list, description="Target companies, facilities, or commodities")
    severity: DisruptionSeverity = Field(default=DisruptionSeverity.MEDIUM, description="Assessed severity level")
    evidence: Optional[str] = Field(default=None, description="Sentence text proving the risk")

    model_config = ConfigDict(use_enum_values=True)


class NLPIngestRequest(BaseModel):
    """Payload sent by spaCy / HuggingFace worker to the ingestion webhook."""
    record_id: Optional[Union[int, str]] = Field(default=None, description="Optional upstream dataset record ID (e.g. GMRID 3390)")
    article: str = Field(description="Raw news article text or breaking report excerpt")
    title: Optional[str] = Field(default=None, description="Article headline")
    source: Optional[str] = Field(default="spaCy/HuggingFace NER Pipeline", description="News origin or crawler ID")
    entities: List[NLPExtractedEntity] = Field(default_factory=list, description="Named entities identified in text")
    relationships: List[NLPRelationship] = Field(default_factory=list, description="Extracted entity relationships")
    detected_risks: List[NLPDetectedRisk] = Field(default_factory=list, description="Categorized supply chain risks")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Optional dataset metadata (region, found_ports, coords)")
    raw_fields: Dict[str, Any] = Field(default_factory=dict, description="Optional raw dataset columns from Week 3 JSON")
    severity_note: Optional[str] = Field(default=None, description="Model explanation for severity classification")
    confidence_score: float = Field(default=0.90, ge=0.0, le=1.0, description="Overall NLP confidence (0-1)")

    model_config = ConfigDict(use_enum_values=True, extra="ignore")

    @model_validator(mode="after")
    def populate_headline_default(self) -> "NLPIngestRequest":
        """Derive headline from Week 3 raw_fields if title is omitted."""
        if not self.title:
            raw_headline = self.raw_fields.get("Headline") if isinstance(self.raw_fields, dict) else None
            self.title = str(raw_headline) if raw_headline else "Live Breaking News Disruption"
        return self


class MatchedNodeImpact(BaseModel):
    """Graph node linked to an extracted entity from the news text."""
    node_id: str
    node_name: str
    country: str
    matched_entity: str
    previous_risk_level: str
    new_risk_level: str
    disruption_applied: bool


class NLPIngestResponse(BaseModel):
    """Response returned by webhook upon successful ingestion and entity linking."""
    status: str = Field(default="ingested", description="Processing status")
    alert_id: str = Field(description="Created disruption alert UUID")
    title: str = Field(description="Alert headline")
    severity: str = Field(description="Applied severity level")
    entities_count: int = Field(description="Total named entities received")
    matched_nodes_count: int = Field(description="Count of supply chain graph nodes impacted")
    matched_nodes: List[MatchedNodeImpact] = Field(default_factory=list, description="Linked graph nodes details")
    neo4j_persisted: bool = Field(default=True, description="Whether incident and entities were persisted to Neo4j graph layer")
    neo4j_mode: str = Field(default="mock_fallback", description="Neo4j persistence mode: live | mock_fallback")
    prediction_id: Optional[str] = Field(default=None, description="Live GNN ripple forecast ID triggered by this ingestion")
    ws_broadcast_sent: bool = Field(default=False, description="True if live prediction/risk update streamed to WebSocket clients")
    ingested_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class NLPBatchIngestRequest(BaseModel):
    """Batch ingestion payload accepting Week 3 reviewed/final GMRID JSON records."""
    records: List[NLPIngestRequest] = Field(default_factory=list, description="List of NLP disruption records to ingest")
    trigger_gnn_ripple: bool = Field(default=True, description="Trigger GNN cascade prediction and WS stream on primary match")


class NLPBatchIngestResponse(BaseModel):
    """Summary metrics from batch NLP ingestion."""
    status: str = Field(default="batch_completed")
    total_submitted: int
    processed_count: int
    failed_count: int
    total_matched_nodes: int
    alert_ids: List[str] = Field(default_factory=list)
    prediction_id: Optional[str] = Field(default=None)
    errors: List[Dict[str, Any]] = Field(default_factory=list)
