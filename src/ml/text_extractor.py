"""Unstructured supply chain news text entity, hazard, and severity extractor.

Bridges raw news/incident text directly to Neo4j graph linking and the GraphSAGE
ripple-effect predictor without requiring pre-labeled JSON entities.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.schemas.graph import DisruptionSeverity, NLPExtractedEntity, SupplyChainNode
from src.schemas.nlp import NLPDetectedRisk, NLPRelationship

_RISK_PATTERNS: Tuple[Tuple[re.Pattern[str], str, DisruptionSeverity], ...] = (
    (
        re.compile(
            r"\b(?:cyclone|typhoon|hurricane|earthquake|tsunami|complete\s+lockdown|paraly[sz]ed|"
            r"catastrophic|halt(?:ed|s)|shut(?:ting)?\s+down|blockade|3\s*months?)\b",
            re.IGNORECASE,
        ),
        "Critical Infrastructure Halted",
        DisruptionSeverity.CRITICAL,
    ),
    (
        re.compile(
            r"\b(?:strike|walkout|fire|explosion|flood(?:ing)?|sanctions?|lockdown|"
            r"severe\s+(?:backlog|congestion|delay)|suspended|embargo|rerout(?:ed|ing))\b",
            re.IGNORECASE,
        ),
        "Severe Supply Disruption",
        DisruptionSeverity.HIGH,
    ),
    (
        re.compile(
            r"\b(?:congestion|backlog|shortage|bottleneck|delay(?:s|ed)?|slowdown|"
            r"monsoon|weather|labor\s+shortage|berthing)\b",
            re.IGNORECASE,
        ),
        "Logistics Congestion / Delay",
        DisruptionSeverity.MEDIUM,
    ),
    (
        re.compile(
            r"\b(?:advisory|maintenance|inspection|minor|monitoring|warning)\b",
            re.IGNORECASE,
        ),
        "Operational Advisory",
        DisruptionSeverity.LOW,
    ),
)

_SEVERITY_RANK: Dict[DisruptionSeverity, int] = {
    DisruptionSeverity.LOW: 1,
    DisruptionSeverity.MEDIUM: 2,
    DisruptionSeverity.HIGH: 3,
    DisruptionSeverity.CRITICAL: 4,
}

# Canonical known hub keywords + aliases -> search keyword
_KNOWN_GEO_ALIASES: Tuple[Tuple[str, str, str], ...] = (
    ("rotterdam", "Rotterdam", "PORT"),
    ("singapore", "Singapore", "PORT"),
    ("chennai", "Chennai", "PORT"),
    ("shenzhen", "Shenzhen", "FACILITY"),
    ("taiwan", "Taiwan", "GPE"),
    ("hsinchu", "Hsinchu", "GPE"),
    ("yokohama", "Yokohama", "PORT"),
    ("tokyo", "Tokyo", "GPE"),
    ("perth", "Perth", "GPE"),
    ("australia", "Australia", "GPE"),
    ("munich", "Munich", "FACILITY"),
    ("germany", "Germany", "GPE"),
    ("chicago", "Chicago", "FACILITY"),
    ("san jose", "San Jose", "GPE"),
    ("north america", "North America", "GPE"),
    ("usa", "USA", "GPE"),
    ("india", "India", "GPE"),
    ("china", "China", "GPE"),
    ("japan", "Japan", "GPE"),
    ("netherlands", "Netherlands", "GPE"),
    ("europe", "Rotterdam", "GPE"),
    ("semiconductor", "Semiconductor", "SHIPMENT"),
    ("electronics", "Electronics", "SHIPMENT"),
    ("lithium", "Lithium", "SHIPMENT"),
    ("wafer", "Wafer", "SHIPMENT"),
)

_NOVEL_HUB_RE = re.compile(
    r"\b(?:port\s+of|at|in|near)\s+([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){0,2})\b"
)
_IGNORED_CAP_WORDS = {
    "The", "This", "That", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
    "Saturday", "Sunday", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December", "Global",
}


@dataclass
class ExtractedTextSignals:
    """Structured extraction output derived purely from unstructured text."""

    entities: List[NLPExtractedEntity]
    detected_risks: List[NLPDetectedRisk]
    relationships: List[NLPRelationship]
    inferred_severity: DisruptionSeverity
    confidence_score: float
    primary_location: Optional[str]


def extract_signals_from_unstructured_text(
    article: str,
    title: Optional[str] = None,
    graph_nodes: Sequence[SupplyChainNode] = (),
) -> ExtractedTextSignals:
    """Extract entities, risks, relationships, and severity from raw news prose."""
    combined = f"{title or ''} {article or ''}".strip()
    lowered = combined.lower()

    entities: List[NLPExtractedEntity] = []
    seen_names: set[str] = set()

    def _add_entity(name: str, ent_type: str, conf: float = 0.92) -> None:
        clean = name.strip()
        key = clean.lower()
        if not clean or key in seen_names:
            return
        seen_names.add(key)
        start_idx = lowered.find(key)
        entities.append(
            NLPExtractedEntity(
                id=f"E{len(entities) + 1}",
                name=clean,
                type=ent_type,
                start_char=start_idx if start_idx >= 0 else None,
                end_char=(start_idx + len(clean)) if start_idx >= 0 else None,
                confidence=conf,
            )
        )

    # 1. Match dynamic live graph node names, cities, countries, and key outputs
    for node in graph_nodes:
        candidates = (
            (node.name, "FACILITY", 0.96),
            (node.country, "GPE", 0.94),
            ((node.location or "").split(",")[0].strip(), "LOCATION", 0.94),
        )
        for token, etype, conf in candidates:
            if token and len(token) >= 3 and token.lower() in lowered:
                _add_entity(token, etype, conf)

    # 2. Match known geo/port/commodity aliases (word boundaries prevent false substrings)
    for pattern_kw, display_name, ent_type in _KNOWN_GEO_ALIASES:
        if re.search(rf"\b{re.escape(pattern_kw)}s?\b", lowered):
            _add_entity(display_name, ent_type, 0.91)

    # 3. Extract novel capitalized hubs (e.g. "Port of Hamburg", "at Suez Canal")
    for match in _NOVEL_HUB_RE.finditer(combined):
        candidate = match.group(1).strip()
        if candidate not in _IGNORED_CAP_WORDS and len(candidate) >= 3:
            _add_entity(candidate, "PORT" if "port" in match.group(0).lower() else "GPE", 0.84)

    # 4. Detect risk categories and infer worst-case severity
    inferred_severity = DisruptionSeverity.MEDIUM
    matched_risk_labels: List[str] = []
    highest_rank = 0

    for pattern, risk_label, sev in _RISK_PATTERNS:
        if pattern.search(combined):
            matched_risk_labels.append(risk_label)
            rank = _SEVERITY_RANK[sev]
            if rank > highest_rank:
                highest_rank = rank
                inferred_severity = sev

    # Escalate severity when explicit multi-week / multi-month duration is mentioned
    if re.search(r"\b(?:[2-9]\s+months?|[1-9]\d\s+days?)\b", lowered):
        inferred_severity = DisruptionSeverity.CRITICAL
        highest_rank = max(highest_rank, 4)

    primary_loc: Optional[str] = next(
        (e.name for e in entities if e.type in ("PORT", "FACILITY", "LOCATION", "GPE")),
        entities[0].name if entities else None,
    )

    risk_name = matched_risk_labels[0] if matched_risk_labels else "Supply Chain Disruption"
    if matched_risk_labels:
        _add_entity(risk_name, "RISK", 0.9)

    first_sentence = next((s.strip() for s in re.split(r"[.!?]+", article or "") if s.strip()), combined[:200])
    detected_risks = [
        NLPDetectedRisk(
            risk=label,
            location=primary_loc,
            affected_entities=[e.name for e in entities if e.type != "RISK"][:4],
            severity=inferred_severity,
            evidence=first_sentence[:240],
        )
        for label in (matched_risk_labels[:3] or [risk_name])
    ]

    relationships: List[NLPRelationship] = []
    if primary_loc:
        relationships.append(
            NLPRelationship(
                entity_1=risk_name,
                entity_2=primary_loc,
                relation="LOCATED_IN",
                evidence=first_sentence[:240],
            )
        )

    confidence = round(min(0.98, 0.78 + 0.04 * len(entities) + (0.04 if highest_rank >= 3 else 0.0)), 2)
    return ExtractedTextSignals(
        entities=entities,
        detected_risks=detected_risks,
        relationships=relationships,
        inferred_severity=inferred_severity,
        confidence_score=confidence,
        primary_location=primary_loc,
    )
