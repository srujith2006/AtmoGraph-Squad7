"""Validation for main-tech article JSON.

The input schema is deliberately structural: newly encountered entity,
relationship, risk and severity values are accepted as data. Invalid shapes and
missing type names are reported with a path so schema evolution stays visible.
"""
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_JSON_FILE = BACKEND_DIR / "data" / "articles" / "team_output.json"


def _object(value, path, errors):
    if not isinstance(value, dict):
        errors.append(f"{path} must be an object.")
        return False
    return True


def _string(value, path, errors, required=True):
    if value is None and not required:
        return
    if not isinstance(value, str) or (required and not value.strip()):
        errors.append(f"{path} must be a {'non-empty ' if required else ''}string" + (" or null." if not required else "."))


def _list(value, path, errors):
    if not isinstance(value, list):
        errors.append(f"{path} must be a list.")
        return False
    return True


def validate_article(article):
    errors = []
    if not _object(article, "Article", errors):
        return errors

    # These fields define the stable main-tech article envelope. All additional
    # fields are retained and passed through unchanged.
    required = ("record_id", "source", "article", "metadata", "raw_fields",
                "entities", "relationships", "detected_risks", "severity_note",
                "risk_review_candidates_previous", "detected_risks_initial",
                "risk_review_candidates")
    for field in required:
        if field not in article:
            errors.append(f"Article is missing required field '{field}'.")

    rid = article.get("record_id")
    if isinstance(rid, bool) or not isinstance(rid, int):
        errors.append("'record_id' must be an integer.")
    _string(article.get("source"), "source", errors)
    _string(article.get("article"), "article", errors)
    _string(article.get("severity_note"), "severity_note", errors, required=False)

    if _object(article.get("metadata"), "metadata", errors):
        metadata = article["metadata"]
        for field in ("date", "region", "latitude", "longitude", "maritime_label",
                      "found_ports", "contains_port_info", "if_labeled", "year",
                      "month", "week", "category", "summarized_label",
                      "gpt_4o_label", "source_severity"):
            if field not in metadata:
                errors.append(f"Metadata is missing required field '{field}'.")
        for field in ("date", "region", "category", "summarized_label", "source_severity"):
            if field in metadata:
                _string(metadata[field], f"metadata.{field}", errors)
        for field in ("latitude", "longitude"):
            v = metadata.get(field)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))):
                errors.append(f"metadata.{field} must be a number or null.")
        for field in ("maritime_label", "contains_port_info"):
            if field in metadata and not isinstance(metadata[field], bool):
                errors.append(f"metadata.{field} must be a boolean.")
        if metadata.get("if_labeled") is not None and not isinstance(metadata.get("if_labeled"), bool):
            errors.append("metadata.if_labeled must be a boolean or null.")
        for field in ("year", "month", "week"):
            v = metadata.get(field)
            if v is not None and (isinstance(v, bool) or not isinstance(v, int)):
                errors.append(f"metadata.{field} must be an integer or null.")
        if _list(metadata.get("found_ports"), "metadata.found_ports", errors):
            for i, port in enumerate(metadata["found_ports"]):
                _string(port, f"metadata.found_ports[{i}]", errors)
        gpt = metadata.get("gpt_4o_label")
        if _object(gpt, "metadata.gpt_4o_label", errors):
            if "category" in gpt:
                _string(gpt["category"], "metadata.gpt_4o_label.category", errors)
            if "specific_tags" in gpt and _list(gpt["specific_tags"], "metadata.gpt_4o_label.specific_tags", errors):
                for i, tag in enumerate(gpt["specific_tags"]):
                    _string(tag, f"metadata.gpt_4o_label.specific_tags[{i}]", errors)

    _object(article.get("raw_fields"), "raw_fields", errors)
    for field in ("entities", "relationships", "detected_risks", "risk_review_candidates_previous", "detected_risks_initial", "risk_review_candidates"):
        if _list(article.get(field), field, errors):
            for i, item in enumerate(article[field]):
                path = f"{field}[{i}]"
                if not _object(item, path, errors):
                    continue
                if field == "entities":
                    _string(item.get("name"), f"{path}.name", errors)
                    _string(item.get("type"), f"{path}.type", errors)
                elif field == "relationships":
                    for key in ("source", "target", "relationship"):
                        _string(item.get(key), f"{path}.{key}", errors)
                    _string(item.get("evidence"), f"{path}.evidence", errors, required=False)
                elif field in ("detected_risks", "risk_review_candidates"):
                    _string(item.get("risk"), f"{path}.risk", errors)
                    _string(item.get("location"), f"{path}.location", errors, required=False)
                    _string(item.get("evidence"), f"{path}.evidence", errors, required=False)
                    _string(item.get("severity"), f"{path}.severity", errors)
                    if field == "risk_review_candidates":
                        _string(item.get("status"), f"{path}.status", errors)
                        if _list(item.get("source_locations"), f"{path}.source_locations", errors):
                            for j, val in enumerate(item["source_locations"]):
                                _string(val, f"{path}.source_locations[{j}]", errors)
    return errors


def validate_dataset(data):
    records = [data] if isinstance(data, dict) else data
    if not isinstance(records, list):
        return [], ["JSON input must be an object or a list of objects."]
    valid, errors, seen = [], [], set()
    for i, record in enumerate(records):
        record_errors = validate_article(record)
        if isinstance(record, dict):
            rid = record.get("record_id")
            if isinstance(rid, int) and not isinstance(rid, bool):
                if rid in seen:
                    record_errors.append(f"Duplicate record_id within input dataset: {rid}.")
                seen.add(rid)
        if record_errors:
            errors.extend(f"Record at index {i}: {e}" for e in record_errors)
        else:
            valid.append(record)
    return valid, errors


def validate_json_file(file_path=DEFAULT_JSON_FILE):
    path = Path(file_path)
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: Unable to load JSON file: {exc}")
        return False
    valid, errors = validate_dataset(data)
    total = len(data) if isinstance(data, list) else 1
    print("\n========== JSON VALIDATION REPORT ==========")
    print(f"File: {path.name}\nTotal records: {total}\nValid records: {len(valid)}\nInvalid records: {total-len(valid)}")
    for error in errors[:50]:
        print(f"- {error}")
    if len(errors) > 50:
        print(f"... and {len(errors)-50} more errors.")
    print("\nVALIDATION SUCCESSFUL." if not errors else "\nVALIDATION FAILED.")
    return not errors


if __name__ == "__main__":
    validate_json_file(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_JSON_FILE)
