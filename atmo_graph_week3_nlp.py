import ast
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import pandas as pd


RISK_PATTERNS: Dict[str, str] = {
    "Port Congestion": r"\b(congestion|berthing delay|waiting time|vessel queue|anchorage|yard density)\b",
    "Shipment Backlog": r"\b(backlog|backlogs|delay|delays|delayed|cargo rush|shipping volume)\b",
    "Port Closure / Restriction": r"\b(port closure|closed|lockdown|quarantine|restriction|restrictions|port condition whiskey|shutdown|shut down)\b",
    "Weather / Storm Hazard": r"\b(storm|typhoon|cyclone|gale|flooding|wind warning|bad weather|stormy weather|heavy rain|high winds)\b",
    "Transport / Rail / Maritime Incident": r"\b(derail|derailed|stuck|collision|grounding|accident|outage|strike|protest|protesters|march|marched)\b",
}

NEGATION_PATTERNS = re.compile(
    r"\b(no congestion|not immediately clear|no injuries|decreased|resumed|not imposing|normalise|normalize|not expected to make landfall)\b",
    re.IGNORECASE,
)

CAUSE_VERBS_PATTERN = re.compile(
    r"\b(causes?|caused|causing|leads? to|led to|results? in|resulted in|due to|amid|because of|as a result of)\b",
    re.IGNORECASE,
)

SEVERITY_MAP: Dict[str, str] = {
    "Minor": "LOW",
    "Moderate": "MEDIUM",
    "Severe": "HIGH",
    "Extreme": "CRITICAL",
}

FACILITY_REGEX = re.compile(
    r"\b(?:Port of [A-Z][A-Za-z-]+(?:\s+(?:of|the|and|[A-Z][A-Za-z-]+)){0,3}|"
    r"[A-Z][A-Za-z-]+(?:\s+[A-Z][A-Za-z-]+){0,3}\s+(?:Port|Container Terminal|Terminal|Rail Yard|Railway Bridge|Bridge))\b"
)

STOP_BOUNDARY_WORDS = re.compile(
    r"\b(?:is|are|was|were|has|have|had|will|would|could|should|on|in|at|for|to|from|by|with|amid|due|faces|facing|reported|reports|and|or)\b.*$",
    re.IGNORECASE,
)


def parse_found_ports(raw_val: Any) -> List[str]:
    if pd.isna(raw_val):
        return []
    if isinstance(raw_val, list):
        return [str(p).strip() for p in raw_val if str(p).strip()]
    try:
        parsed = ast.literal_eval(str(raw_val))
        if isinstance(parsed, list):
            return [str(p).strip() for p in parsed if str(p).strip()]
    except (ValueError, SyntaxError):
        pass
    return []


def parse_gpt_label(raw_val: Any) -> Dict[str, Any]:
    if pd.isna(raw_val):
        return {"category": None, "specific_tags": []}
    if isinstance(raw_val, dict):
        return raw_val
    try:
        parsed = json.loads(str(raw_val))
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    return {"category": None, "specific_tags": []}


def split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def clean_facility_name(raw_name: str) -> str:
    name = re.sub(r"\s+", " ", raw_name).strip(" ,;:-")
    # Trim trailing clauses if regex captured too far
    if not re.match(r"^(?:Port of [A-Z][A-Za-z-]+(?:\s+[A-Z][A-Za-z-]+)?)$", name):
        trimmed = STOP_BOUNDARY_WORDS.sub("", name).strip(" ,;:-")
        if len(trimmed) >= 4:
            name = trimmed
    return name


def extract_entities(
    headline: str,
    details: str,
    region: Optional[str],
    found_ports: List[str],
    detected_risks: List[Dict[str, Any]],
) -> List[Dict[str, str]]:
    full_text = f"{headline}. {details}"
    entities: List[Dict[str, str]] = []
    seen = set()

    def add_entity(name: str, etype: str) -> None:
        clean = re.sub(r"\s+", " ", name).strip(" ,;:-")
        if len(clean) < 2:
            return
        key = (clean.lower(), etype)
        if key not in seen:
            seen.add(key)
            entities.append({"name": clean, "type": etype})

    for match in FACILITY_REGEX.findall(full_text):
        cleaned_fac = clean_facility_name(match)
        if cleaned_fac:
            add_entity(cleaned_fac, "FACILITY")

    # Tag port/location mentions cleanly without mislabeling non-port events
    for loc in found_ports:
        add_entity(loc, "LOCATION_MENTION")

    if region and str(region).strip():
        add_entity(str(region).strip(), "REGION")

    for r in detected_risks:
        add_entity(r["risk"], "RISK")

    for term_match in re.findall(
        r"\b(quarantine|lockdown|congestion|backlogs?|delays?|disruptions?|flooding|storm|gale|strike|protests?|outage)\b",
        full_text,
        re.IGNORECASE,
    ):
        add_entity(term_match.lower(), "OPERATIONAL_SIGNAL")

    return entities


def detect_risks(
    headline: str,
    details: str,
    source_severity: str,
    region: Optional[str],
    found_ports: List[str],
    category: Optional[str],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    sentences = split_sentences(f"{headline}. {details}")
    mapped_severity = SEVERITY_MAP.get(str(source_severity).strip(), "MEDIUM")
    primary_location = found_ports[0] if found_ports else (region if region else None)
    cat_lower = (category or "").lower()

    detected_risks: List[Dict[str, Any]] = []
    review_candidates: List[Dict[str, Any]] = []

    for risk_name, pattern in RISK_PATTERNS.items():
        # Avoid false Port Congestion on non-port protests/strikes unless port/berth/terminal/congestion is mentioned
        if risk_name == "Port Congestion" and ("protest" in cat_lower or "strike" in cat_lower):
            if not re.search(r"\b(port|terminal|berth|congestion|anchorage|vessel queue)\b", f"{headline} {details}", re.IGNORECASE):
                continue

        matched_sentence = None
        for sent in sentences:
            if re.search(pattern, sent, re.IGNORECASE):
                matched_sentence = sent
                break

        if matched_sentence:
            if NEGATION_PATTERNS.search(matched_sentence):
                review_candidates.append(
                    {
                        "risk": risk_name,
                        "location": primary_location,
                        "severity": mapped_severity,
                        "evidence": matched_sentence,
                        "status": "CONTRADICTED",
                    }
                )
            else:
                detected_risks.append(
                    {
                        "risk": risk_name,
                        "location": primary_location,
                        "severity": mapped_severity,
                        "evidence": matched_sentence,
                    }
                )
                review_candidates.append(
                    {
                        "risk": risk_name,
                        "location": primary_location,
                        "severity": mapped_severity,
                        "evidence": matched_sentence,
                        "status": "CANDIDATE",
                    }
                )

    return detected_risks, review_candidates


def extract_relationships(
    headline: str,
    details: str,
    entities: List[Dict[str, str]],
    detected_risks: List[Dict[str, Any]],
) -> List[Dict[str, str]]:
    sentences = split_sentences(f"{headline}. {details}")
    relationships: List[Dict[str, str]] = []
    seen = set()

    def add_rel(src: str, rel: str, tgt: str, ev: str) -> None:
        key = (src.lower(), rel, tgt.lower(), ev)
        if key not in seen and src.lower() != tgt.lower():
            seen.add(key)
            relationships.append(
                {
                    "source": src,
                    "relationship": rel,
                    "target": tgt,
                    "evidence": ev,
                }
            )

    facilities_or_locs = [
        e["name"] for e in entities if e["type"] in ("FACILITY", "LOCATION_MENTION", "REGION")
    ]
    for risk_item in detected_risks:
        loc = risk_item.get("location") or (
            facilities_or_locs[0] if facilities_or_locs else None
        )
        if loc:
            add_rel(loc, "EXPERIENCING", risk_item["risk"], risk_item["evidence"])

    # Extract causal links only between operational signals/risks/facilities (not REGION)
    causal_nodes = [
        e["name"]
        for e in entities
        if e["type"] in ("FACILITY", "OPERATIONAL_SIGNAL", "RISK")
    ]
    for sent in sentences:
        if CAUSE_VERBS_PATTERN.search(sent):
            present = [name for name in causal_nodes if name.lower() in sent.lower()]
            present.sort(key=lambda n: sent.lower().find(n.lower()))
            if len(present) >= 2 and present[0].lower() != present[-1].lower():
                add_rel(present[0], "CAUSES", present[-1], sent)

    return relationships


def process_row(row: pd.Series) -> Dict[str, Any]:
    headline = "" if pd.isna(row.get("Headline")) else str(row.get("Headline")).strip()
    details = "" if pd.isna(row.get("Details")) else str(row.get("Details")).strip()
    article_text = f"{headline} {details}".strip()
    found_ports = parse_found_ports(row.get("found_ports"))
    region = None if pd.isna(row.get("Region")) else str(row.get("Region")).strip()
    category = None if pd.isna(row.get("Category")) else str(row.get("Category")).strip()
    source_severity = (
        "Moderate" if pd.isna(row.get("Severity")) else str(row.get("Severity")).strip()
    )
    mapped_severity = SEVERITY_MAP.get(source_severity, "MEDIUM")

    detected_risks, review_candidates = detect_risks(
        headline=headline,
        details=details,
        source_severity=source_severity,
        region=region,
        found_ports=found_ports,
        category=category,
    )
    entities = extract_entities(
        headline=headline,
        details=details,
        region=region,
        found_ports=found_ports,
        detected_risks=detected_risks,
    )
    relationships = extract_relationships(
        headline=headline,
        details=details,
        entities=entities,
        detected_risks=detected_risks,
    )

    lat_val = None if pd.isna(row.get("lat")) else float(row.get("lat"))
    lon_val = None if pd.isna(row.get("lon")) else float(row.get("lon"))
    if_labeled_val = None if pd.isna(row.get("if_labeled")) else bool(row.get("if_labeled"))

    return {
        "record_id": int(row["id"]),
        "source": "GMRID_v3-test.csv",
        "article": article_text,
        "metadata": {
            "date": None if pd.isna(row.get("Datetime")) else str(row.get("Datetime")),
            "region": region,
            "latitude": lat_val,
            "longitude": lon_val,
            "maritime_label": bool(row.get("maritime_label")),
            "found_ports": found_ports,
            "contains_port_info": bool(row.get("contains_port_info")),
            "if_labeled": if_labeled_val,
            "year": int(row["Year"]) if not pd.isna(row.get("Year")) else None,
            "month": int(row["Month"]) if not pd.isna(row.get("Month")) else None,
            "week": int(row["Week"]) if not pd.isna(row.get("Week")) else None,
            "category": category,
            "summarized_label": (
                None if pd.isna(row.get("Summarized_label")) else str(row.get("Summarized_label"))
            ),
            "gpt_4o_label": parse_gpt_label(row.get("gpt-4o_label")),
            "source_severity": source_severity,
        },
        "entities": entities,
        "relationships": relationships,
        "detected_risks": detected_risks,
        "severity_note": f"{source_severity} mapped to {mapped_severity}.",
        "risk_review_candidates": review_candidates,
    }


def run_pipeline(
    csv_path: str = "GMRID_v3-test.csv",
    output_path: str = "AtmoGraph_Week3_Backend_Integration_Test.json",
    row_indices: Optional[List[int]] = None,
    limit: Optional[int] = 18,
) -> List[Dict[str, Any]]:
    df = pd.read_csv(csv_path)
    if row_indices:
        valid_idx = [i for i in row_indices if 0 <= i < len(df)]
        subset = df.iloc[valid_idx]
    elif limit is not None:
        subset = df.head(limit)
    else:
        subset = df

    records = [process_row(row) for _, row in subset.iterrows()]
    Path(output_path).write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    return records


if __name__ == "__main__":
    diverse_indices = [1, 2, 3, 5, 10, 18, 25, 40, 65, 90, 120, 160, 210, 280, 360, 450, 580, 750]
    out = run_pipeline(row_indices=diverse_indices)
    print(f"Generated {len(out)} records into AtmoGraph_Week3_Backend_Integration_Test.json")
