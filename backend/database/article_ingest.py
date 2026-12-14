"""Discover, validate and ingest main-tech article JSON into Neo4j.

The article envelope and original JSON are retained. New entity/risk values
are stored as properties; only validated identifier tokens become Cypher
labels or relationship types.
"""
import argparse
import hashlib
import json
import re
import sys
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from utils.json_validator import validate_dataset

DEFAULT_FILE = BACKEND_DIR / "data" / "articles" / "team_output.json"
DEFAULT_INPUT_DIR = BACKEND_DIR / "data" / "incoming"
EXCLUDED_FILE = re.compile(
    r"^(test|fixture|sample|backup|copy)"
    r"|(?:^|[._-])(test|fixture|sample|backup|bak)(?:$|[._-])"
    r"|(?:^|[._-])(?:old|copy)(?:$|[._-])",
    re.I,
)
SAFE_CYPHER_TOKEN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
CYPHER_RESERVED_WORDS = {
    "ALL", "AND", "AS", "ASC", "ASCENDING", "CALL", "CASE", "CREATE",
    "DELETE", "DESC", "DESCENDING", "DETACH", "DISTINCT", "ELSE", "END",
    "ENDS", "EXISTS", "FALSE", "IN", "IS", "LIMIT", "LOAD", "MATCH",
    "MERGE", "NODETACH", "NOT", "NULL", "ON", "OPTIONAL", "OR", "ORDER",
    "REMOVE", "RETURN", "SET", "SKIP", "STARTS", "THEN", "TRUE", "UNION",
    "UNWIND", "USE", "WHEN", "WHERE", "WITH", "XOR", "YIELD",
}
LEGACY_ENTITY_LABELS = {"REGION": "Region", "LOCATION": "Location", "PORT": "Port"}


def normalize_name(value):
    return " ".join(value.split()).casefold() if isinstance(value, str) else ""


def stable_id(category, value):
    return uuid.uuid5(uuid.NAMESPACE_URL, f"atmograph:{category}:{value}").hex


def _json_fingerprint(value):
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def content_fingerprint(article):
    """Conservative duplicate identity: source + date + normalized full text."""
    text = " ".join(article["article"].split()).casefold()
    metadata = article.get("metadata") or {}
    identity = [normalize_name(article.get("source", "")), metadata.get("date"), text]
    return _json_fingerprint(identity)


def record_key(article):
    record_id = article.get("record_id")
    if record_id is None or str(record_id).strip() == "":
        return f"content:{content_fingerprint(article)}"
    source = normalize_name(article.get("source", ""))
    return f"record:{_json_fingerprint([source, str(record_id)])}"


def load_json_file(path):
    with Path(path).open("r", encoding="utf-8") as file:
        return json.load(file)


def discover_json_files(input_dir=DEFAULT_INPUT_DIR, explicit_file=None):
    """Discover only JSON datasets placed in the designated incoming folder.

    Legacy team_output.json remains the default when the incoming folder is
    empty. Explicit paths are honored and are never filtered by filename.
    """
    if explicit_file is not None:
        path = Path(explicit_file).expanduser().resolve()
        if not path.is_file() or path.suffix.casefold() != ".json":
            raise FileNotFoundError(f"JSON input file not found: {path}")
        return [path]
    directory = Path(input_dir).expanduser().resolve()
    if not directory.exists():
        return [DEFAULT_FILE.resolve()] if DEFAULT_FILE.is_file() else []
    candidates = sorted(
        path.resolve() for path in directory.glob("*.json")
        if path.is_file() and not EXCLUDED_FILE.search(path.stem)
    )
    if candidates:
        return candidates
    return [DEFAULT_FILE.resolve()] if DEFAULT_FILE.is_file() else []


def load_and_validate_files(paths):
    """Load each file independently; invalid files produce report entries."""
    loaded, reports = [], []
    for path in paths:
        try:
            data = load_json_file(path)
        except (OSError, json.JSONDecodeError) as error:
            reports.append({"file": str(path), "status": "invalid", "errors": [str(error)]})
            continue
        records, errors = validate_dataset(data)
        if errors:
            reports.append({"file": str(path), "status": "invalid", "errors": errors})
            continue
        loaded.extend((path, item) for item in records)
        reports.append({"file": str(path), "status": "valid", "records": len(records)})
    return loaded, reports


def prepare_entities(entities):
    """Create deterministic identities and indexes by name, type and input ID."""
    prepared, names, input_ids = [], {}, {}
    seen = set()
    for entity in entities or []:
        entity_type = entity["type"].strip()
        entity_name = entity["name"].strip()
        if not entity_name:
            continue
        normalized = normalize_name(entity_name)
        source_id = entity.get("id")
        unique_key = (entity_type.casefold(), normalized, str(source_id) if source_id is not None else None)
        if unique_key in seen:
            continue
        seen.add(unique_key)
        if source_id is None:
            # Preserve the deterministic IDs written by the original backend.
            entity_id = stable_id(entity_type.upper(), normalized)
        else:
            identity = [entity_type.casefold(), normalized, str(source_id)]
            entity_id = stable_id(entity_type.upper(), json.dumps(identity, ensure_ascii=False))
        prepared_entity = {
            "id": entity_id,
            "name": entity_name,
            "normalized_name": normalized,
            "type": entity_type,
            "source_id": str(source_id) if source_id is not None else None,
        }
        prepared.append(prepared_entity)
        names.setdefault(normalized, []).append(prepared_entity)
        if source_id is not None:
            input_ids.setdefault(str(source_id).casefold(), []).append(prepared_entity)
    return prepared, {"names": names, "ids": input_ids}


def _risk_index(detected_risks):
    risks = []
    for risk in detected_risks or []:
        name = risk.get("risk", "").strip()
        if not name:
            continue
        risks.append({"id": stable_id("RISK", normalize_name(name)), "name": name,
                      "normalized_name": normalize_name(name), "type": "RISK"})
    return risks


def resolve_endpoint(index, risk_index, endpoint):
    """Resolve a literal name or input entity ID only when one candidate exists."""
    if not isinstance(endpoint, str) or not endpoint.strip():
        return None, "unmatched"
    key = normalize_name(endpoint)
    candidates = list(index["ids"].get(key, []))
    candidates.extend(index["names"].get(key, []))
    candidates.extend(r for r in risk_index if r["normalized_name"] == key)
    # Collapse duplicate paths to the same stable node while preserving distinct
    # types/IDs as ambiguity.
    unique = {item["id"]: item for item in candidates}
    if len(unique) == 1:
        return next(iter(unique.values())), "resolved"
    return None, "ambiguous" if unique else "unmatched"


def _article_properties(article, key, fingerprint, payload_hash):
    metadata = article.get("metadata") or {}
    gpt_label = metadata.get("gpt_4o_label") or {}
    category = metadata.get("category")
    if not (isinstance(category, str) or
            (isinstance(category, list) and all(isinstance(item, str) for item in category))):
        category = None
    properties = {
        "article_key": key,
        "record_id": article.get("record_id"),
        "record_keys": [key],
        "content_fingerprint": fingerprint,
        "payload_fingerprint": payload_hash,
        "source": article.get("source"),
        "text": article["article"],
        "severity_note": article.get("severity_note"),
        "original_json": json.dumps(article, ensure_ascii=False, sort_keys=True),
        "metadata_json": json.dumps(metadata, ensure_ascii=False, sort_keys=True),
        "raw_fields_json": json.dumps(article.get("raw_fields", {}), ensure_ascii=False, sort_keys=True),
        "risk_review_candidates_previous_json": json.dumps(article.get("risk_review_candidates_previous", []), ensure_ascii=False),
        "detected_risks_initial_json": json.dumps(article.get("detected_risks_initial", []), ensure_ascii=False),
        "date": metadata.get("date"), "region": metadata.get("region"),
        "latitude": metadata.get("latitude"), "longitude": metadata.get("longitude"),
        "maritime_label": metadata.get("maritime_label"),
        "found_ports": metadata.get("found_ports", []),
        "contains_port_info": metadata.get("contains_port_info"),
        "if_labeled": metadata.get("if_labeled"), "year": metadata.get("year"),
        "month": metadata.get("month"), "week": metadata.get("week"),
        "category_json": json.dumps(metadata.get("category"), ensure_ascii=False),
        "category": category,
        "summarized_label": metadata.get("summarized_label"),
        "gpt_4o_category": gpt_label.get("category"),
        "gpt_4o_specific_tags": gpt_label.get("specific_tags", []),
        "source_severity": metadata.get("source_severity"),
    }
    return properties


def ingest_article_node(tx, article_data):
    """Upsert canonical Article and immutable source-payload evidence."""
    key = record_key(article_data)
    fingerprint = content_fingerprint(article_data)
    payload_hash = _json_fingerprint(article_data)
    properties = _article_properties(article_data, key, fingerprint, payload_hash)
    lookup = tx.run("""
        MATCH (a:Article)
        WHERE a.article_key = $key
           OR $key IN coalesce(a.record_keys, [])
           OR (a.record_id = $record_id AND $record_id IS NOT NULL
               AND coalesce(a.source, '') = $source)
           OR a.content_fingerprint = $fingerprint
        WITH a, CASE WHEN a.article_key = $key OR $key IN coalesce(a.record_keys, []) THEN 0
                      WHEN a.record_id = $record_id AND $record_id IS NOT NULL
                           AND coalesce(a.source, '') = $source THEN 1
                      ELSE 2 END AS match_preference
        ORDER BY match_preference
        LIMIT 1
        RETURN a.article_key AS article_key,
               a.content_fingerprint AS content_fingerprint,
               a.payload_fingerprint AS payload_fingerprint,
               coalesce(a.record_keys, []) AS record_keys
        """, key=key, record_id=article_data.get("record_id"),
        source=article_data.get("source", ""), fingerprint=fingerprint)
    existing = lookup.single()
    if existing is None:
        tx.run("""
            MERGE (a:Article {article_key: $key})
            SET a += $properties
            """, key=key, properties=properties)
        status = "inserted"
    else:
        existing_fp = existing.get("content_fingerprint")
        existing_payload = existing.get("payload_fingerprint")
        existing_key = existing.get("article_key")
        existing_keys = list(existing.get("record_keys") or [])
        alias_keys = list(dict.fromkeys(existing_keys + [key]))
        is_cross_id_duplicate = existing_fp == fingerprint and existing_key != key and key not in existing_keys
        if is_cross_id_duplicate:
            status = "rejected_duplicate"
            tx.run("""
                MATCH (a:Article)
                WHERE a.article_key = $existing_key
                   OR (a.record_id = $record_id AND a.article_key IS NULL
                       AND coalesce(a.source, '') = $source)
                SET a.article_key = coalesce(a.article_key, $new_key),
                    a.record_keys = $record_keys
                """, existing_key=existing_key, new_key=key,
                record_id=article_data.get("record_id"), source=article_data.get("source", ""),
                record_keys=alias_keys)
            key = existing_key or key
        else:
            status = "already_existing" if existing_payload == payload_hash else "updated"
            properties["record_keys"] = alias_keys
            tx.run("""
                MATCH (a:Article)
                WHERE a.article_key = $existing_key
                   OR (a.record_id = $record_id AND a.article_key IS NULL
                       AND coalesce(a.source, '') = $source)
                SET a += $properties
                """, existing_key=existing_key, record_id=article_data.get("record_id"),
                source=article_data.get("source", ""),
                properties=properties)
            key = existing_key or key

    evidence_id = stable_id("ARTICLE_EVIDENCE", payload_hash)
    tx.run("""
        MATCH (a:Article {article_key: $key})
        MERGE (e:ArticleEvidence {evidence_id: $evidence_id})
        ON CREATE SET e.original_json = $original_json,
                      e.source = $source,
                      e.record_id = $record_id,
                      e.content_fingerprint = $fingerprint
        MERGE (a)-[:HAS_EVIDENCE]->(e)
        """, key=key, evidence_id=evidence_id,
        original_json=json.dumps(article_data, ensure_ascii=False, sort_keys=True),
        source=article_data.get("source"), record_id=article_data.get("record_id"),
        fingerprint=fingerprint)
    return key, status


def ingest_entities(tx, article_key, entities):
    for entity in entities:
        legacy_label = LEGACY_ENTITY_LABELS.get(entity["type"].upper())
        labels = ":Entity" + (f":{legacy_label}" if legacy_label else "")
        tx.run(f"""
            MERGE (e {{entity_id: $entity_id}})
            SET e{labels},
                e.name = $name, e.normalized_name = $normalized_name,
                e.entity_type = $entity_type, e.source_id = $source_id
            WITH e MATCH (a:Article {{article_key: $article_key}})
            MERGE (a)-[:MENTIONS]->(e)
            """, entity_id=entity["id"], name=entity["name"],
            normalized_name=entity["normalized_name"], entity_type=entity["type"],
            source_id=entity.get("source_id"), article_key=article_key)


def ingest_ports(tx, article_key, article_data):
    for port_name in (article_data.get("metadata") or {}).get("found_ports", []):
        normalized = normalize_name(port_name)
        port_id = stable_id("PORT", normalized)
        tx.run("""
            MERGE (p:Port {entity_id: $port_id})
            SET p.name = $name, p.normalized_name = $normalized,
                p.entity_type = 'PORT'
            WITH p MATCH (a:Article {article_key: $article_key})
            MERGE (a)-[:MENTIONS_PORT]->(p)
            """, port_id=port_id, name=port_name,
            normalized=normalized, article_key=article_key)


def _store_unresolved_relationship(tx, article_key, relation_id, relationship, outcomes):
    tx.run("""
        MATCH (a:Article {article_key: $article_key})
        MERGE (r:ExtractedRelationship {relationship_id: $id})
        SET r.original_json = $original_json,
            r.source = $source, r.target = $target,
            r.relationship_type = $relationship_type,
            r.source_resolution = $source_resolution,
            r.target_resolution = $target_resolution
        MERGE (a)-[:HAS_RELATIONSHIP]->(r)
        """, article_key=article_key, id=relation_id,
        original_json=json.dumps(relationship, ensure_ascii=False, sort_keys=True),
        source=relationship["source"], target=relationship["target"],
        relationship_type=relationship["relationship"],
        source_resolution=outcomes[0], target_resolution=outcomes[1])


def ingest_relationships(tx, article_key, entity_index, risk_index, relationships):
    warnings = []
    for relationship in relationships or []:
        source, source_status = resolve_endpoint(entity_index, risk_index, relationship["source"])
        target, target_status = resolve_endpoint(entity_index, risk_index, relationship["target"])
        rel_id = stable_id("ARTICLE_RELATIONSHIP", json.dumps(
            [article_key, relationship], sort_keys=True, ensure_ascii=False))
        rel_type = relationship["relationship"]
        if source is None or target is None:
            _store_unresolved_relationship(tx, article_key, rel_id, relationship,
                                           (source_status, target_status))
            warnings.append(f"Relationship retained for review ({source_status}/{target_status}): {relationship['source']} -> {relationship['target']}")
            continue
        # Main-tech relationship types remain native graph edges. Novel safe
        # types are also supported dynamically; unsafe names remain data.
        if SAFE_CYPHER_TOKEN.fullmatch(rel_type) and rel_type.upper() not in CYPHER_RESERVED_WORDS:
            cypher_type = rel_type
            original_type = rel_type
        else:
            cypher_type = "NLP_RELATION"
            original_type = rel_type
        query = f"""
            MATCH (s) WHERE s.entity_id = $source_id OR s.risk_id = $source_id
            MATCH (t) WHERE t.entity_id = $target_id OR t.risk_id = $target_id
            MATCH (a:Article {{article_key: $article_key}})
            MERGE (s)-[r:{cypher_type}]->(t)
            ON CREATE SET r.evidence = $evidence,
                          r.original_relationship_type = $original_type
            MERGE (e:ArticleRelationshipEvidence {{relationship_id: $relationship_id}})
            ON CREATE SET e.source = $source_name, e.target = $target_name,
                          e.relationship_type = $original_type, e.evidence = $evidence,
                          e.original_json = $original_json
            MERGE (a)-[:HAS_RELATIONSHIP]->(s)
            MERGE (a)-[:HAS_RELATIONSHIP]->(t)
            MERGE (a)-[:HAS_RELATIONSHIP]->(e)
            MERGE (e)-[:SOURCE]->(s)
            MERGE (e)-[:TARGET]->(t)
            """
        params = {"source_id": source["id"], "target_id": target["id"],
                  "article_key": article_key, "relationship_id": rel_id,
                  "evidence": relationship.get("evidence"),
                  "original_type": original_type,
                  "source_name": relationship["source"],
                  "target_name": relationship["target"],
                  "original_json": json.dumps(relationship, ensure_ascii=False, sort_keys=True)}
        tx.run(query, **params)
    return warnings


def ingest_detected_risks(tx, article_key, entity_index, risk_index, detected_risks):
    warnings = []
    for risk in detected_risks or []:
        name = risk["risk"].strip()
        risk_id = stable_id("RISK", normalize_name(name))
        evidence_id = stable_id("ARTICLE_RISK_EVIDENCE", json.dumps(
            [article_key, risk], sort_keys=True, ensure_ascii=False))
        tx.run("""
            MERGE (r:Risk {risk_id: $risk_id})
            ON CREATE SET r.name = $risk_name, r.normalized_name = $normalized_name
            WITH r MATCH (a:Article {article_key: $article_key})
            MERGE (a)-[dr:HAS_DETECTED_RISK {evidence_id: $evidence_id}]->(r)
            ON CREATE SET dr.severity = $severity, dr.evidence = $evidence,
                          dr.location = $location
            """, risk_id=risk_id, risk_name=name,
            normalized_name=normalize_name(name), article_key=article_key,
            evidence_id=evidence_id, severity=risk.get("severity"),
            evidence=risk.get("evidence"), location=risk.get("location"))
        location = risk.get("location")
        if not location:
            continue
        resolved, resolution = resolve_endpoint(entity_index, [], location)
        if resolved is None:
            warnings.append(f"Risk location retained as text for review ({resolution}): {location}")
            continue
        tx.run("""
            MATCH (r:Risk {risk_id: $risk_id})
            MATCH (l {entity_id: $location_id})
            MERGE (r)-[:OCCURS_IN]->(l)
            """, risk_id=risk_id, location_id=resolved["id"])
    return warnings


def ingest_risk_review_candidates(tx, article_key, candidates):
    for candidate in candidates or []:
        candidate_id = stable_id("RISK_REVIEW_CANDIDATE", json.dumps(
            [article_key, candidate], sort_keys=True, ensure_ascii=False))
        tx.run("""
            MATCH (a:Article {article_key: $article_key})
            MERGE (c:RiskReviewCandidate {candidate_id: $candidate_id})
            ON CREATE SET c.original_json = $original_json,
                          c.risk = $risk, c.location = $location,
                          c.source_locations_json = $source_locations_json,
                          c.severity = $severity, c.evidence = $evidence,
                          c.status = $status
            MERGE (a)-[:HAS_REVIEW_CANDIDATE]->(c)
            """, article_key=article_key, candidate_id=candidate_id,
            original_json=json.dumps(candidate, ensure_ascii=False, sort_keys=True),
            risk=candidate["risk"], location=candidate.get("location"),
            source_locations_json=json.dumps(candidate.get("source_locations", []), ensure_ascii=False),
            severity=candidate.get("severity"), evidence=candidate.get("evidence"),
            status=candidate.get("status"))


def ingest_article_transaction(tx, article_data):
    article_key, status = ingest_article_node(tx, article_data)
    entities, entity_index = prepare_entities(article_data.get("entities", []))
    risks = _risk_index(article_data.get("detected_risks", []))
    ingest_entities(tx, article_key, entities)
    ingest_ports(tx, article_key, article_data)
    warnings = ingest_relationships(tx, article_key, entity_index, risks,
                                    article_data.get("relationships", []))
    warnings.extend(ingest_detected_risks(tx, article_key, entity_index, risks,
                                          article_data.get("detected_risks", [])))
    ingest_risk_review_candidates(tx, article_key, article_data.get("risk_review_candidates", []))
    return {"status": status, "warnings": warnings}


def _arguments(argv=None):
    parser = argparse.ArgumentParser(description="Validate and ingest article JSON datasets.")
    parser.add_argument("input_file", nargs="?", help="Explicit JSON file to process")
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR,
                        help=f"Discover JSON files from this directory (default: {DEFAULT_INPUT_DIR})")
    parser.add_argument("--validate-only", action="store_true", help="Validate inputs without connecting to Neo4j")
    return parser.parse_args(argv)


def main(argv=None):
    args = _arguments(argv)
    try:
        paths = discover_json_files(args.input_dir, args.input_file)
    except OSError as error:
        print(f"Input selection failed: {error}")
        return 2
    if not paths:
        print(f"No eligible JSON datasets found in {args.input_dir}.")
        return 2
    records, reports = load_and_validate_files(paths)
    print("\n========== INPUT FILE REPORT ==========")
    for report in reports:
        print(f"{report['status'].upper()} | {report['file']} | records={report.get('records', 0)}")
        for error in report.get("errors", [])[:20]:
            print(f"  - {error}")
        if len(report.get("errors", [])) > 20:
            print(f"  ... and {len(report['errors'])-20} more errors")
    print(f"\nValid article records: {len(records)}")
    if not records or args.validate_only:
        return 0 if records and all(r["status"] == "valid" for r in reports) else (2 if not records else 1)

    # Keep validation and all pure helper tests usable without Neo4j
    # credentials. The connection is loaded only for an actual ingestion run.
    from database.connection import driver

    try:
        driver.verify_connectivity()
    except Exception as error:
        print(f"Neo4j connection failed: {error}")
        return 2

    outcomes = {key: 0 for key in ("inserted", "already_existing", "updated", "rejected_duplicate", "failed")}
    for path, article in records:
        label = article.get("record_id", "<content fingerprint>")
        try:
            with driver.session() as session:
                result = session.execute_write(ingest_article_transaction, article)
            outcomes[result["status"]] += 1
            print(f"{result['status'].upper()} | {path.name} | record={label}")
            for warning in result["warnings"]:
                print(f"WARNING | record={label} | {warning}")
        except Exception as error:
            outcomes["failed"] += 1
            print(f"FAILED | {path.name} | record={label} | {error}")
    print("\n========== INGESTION SUMMARY ==========")
    for status, count in outcomes.items():
        print(f"{status}: {count}")
    return 1 if outcomes["failed"] or any(r["status"] == "invalid" for r in reports) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        connection_module = sys.modules.get("database.connection")
        if connection_module is not None:
            connection_module.driver.close()
