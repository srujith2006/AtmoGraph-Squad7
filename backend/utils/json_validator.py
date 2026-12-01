"""Structural validation for main-tech article JSON."""
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_JSON_FILE = BACKEND_DIR / "data" / "articles" / "team_output.json"


def _check(condition, errors, path, expectation):
    if not condition:
        errors.append(f"{path} {expectation}.")


def _string(value, path, errors, optional=False):
    if optional and value is None:
        return
    _check(isinstance(value, str) and bool(value.strip()), errors, path, "must be a non-empty string")


def validate_article(article):
    errors = []
    _check(isinstance(article, dict), errors, "Article", "must be an object")
    if not isinstance(article, dict):
        return errors

    # record_id is optional: content fingerprints provide a stable identity
    # when main-tech submits a structurally valid record without one.
    if "record_id" in article:
        rid = article["record_id"]
        _check(isinstance(rid, (str, int)) and not isinstance(rid, bool) and bool(str(rid).strip()),
               errors, "record_id", "must be a non-empty string or integer")
    _string(article.get("article"), "article", errors)
    _string(article.get("source"), "source", errors, optional=True)

    metadata = article.get("metadata", {})
    _check(isinstance(metadata, dict), errors, "metadata", "must be an object")
    if isinstance(metadata, dict):
        for field in ("date", "region", "category", "summarized_label", "source_severity"):
            if field in metadata:
                _string(metadata[field], f"metadata.{field}", errors, optional=True)
        for field in ("latitude", "longitude"):
            value = metadata.get(field)
            _check(value is None or (isinstance(value, (int, float)) and not isinstance(value, bool)),
                   errors, f"metadata.{field}", "must be a number or null")
        for field in ("maritime_label", "contains_port_info"):
            if field in metadata:
                _check(isinstance(metadata[field], bool), errors, f"metadata.{field}", "must be a boolean")
        if "if_labeled" in metadata:
            _check(metadata["if_labeled"] is None or isinstance(metadata["if_labeled"], bool),
                   errors, "metadata.if_labeled", "must be a boolean or null")
        for field in ("year", "month", "week"):
            value = metadata.get(field)
            _check(value is None or (isinstance(value, int) and not isinstance(value, bool)),
                   errors, f"metadata.{field}", "must be an integer or null")
        if "found_ports" in metadata:
            _check(isinstance(metadata["found_ports"], list), errors, "metadata.found_ports", "must be a list")
            if isinstance(metadata["found_ports"], list):
                for i, value in enumerate(metadata["found_ports"]):
                    _string(value, f"metadata.found_ports[{i}]", errors)
        if "gpt_4o_label" in metadata:
            _check(isinstance(metadata["gpt_4o_label"], dict), errors, "metadata.gpt_4o_label", "must be an object")

    if "raw_fields" in article:
        _check(isinstance(article["raw_fields"], dict), errors, "raw_fields", "must be an object")
    for field in ("entities", "relationships", "detected_risks", "risk_review_candidates",
                  "risk_review_candidates_previous", "detected_risks_initial"):
        values = article.get(field, [])
        _check(isinstance(values, list), errors, field, "must be a list")
        if not isinstance(values, list):
            continue
        for i, item in enumerate(values):
            path = f"{field}[{i}]"
            _check(isinstance(item, dict), errors, path, "must be an object")
            if not isinstance(item, dict):
                continue
            if field == "entities":
                for key in ("name", "type"):
                    _string(item.get(key), f"{path}.{key}", errors)
            elif field == "relationships":
                for key in ("source", "target", "relationship"):
                    _string(item.get(key), f"{path}.{key}", errors)
                if "evidence" in item:
                    _string(item["evidence"], f"{path}.evidence", errors, optional=True)
            elif field in ("detected_risks", "risk_review_candidates"):
                _string(item.get("risk"), f"{path}.risk", errors)
                for key in ("location", "evidence"):
                    if key in item:
                        _string(item[key], f"{path}.{key}", errors, optional=True)
                if "severity" in item:
                    _string(item["severity"], f"{path}.severity", errors)
                if field == "risk_review_candidates":
                    if "status" in item:
                        _string(item["status"], f"{path}.status", errors)
                    source_locations = item.get("source_locations", [])
                    _check(isinstance(source_locations, list), errors, f"{path}.source_locations", "must be a list")
                    if isinstance(source_locations, list):
                        for j, value in enumerate(source_locations):
                            _string(value, f"{path}.source_locations[{j}]", errors)
    if "severity_note" in article:
        _string(article["severity_note"], "severity_note", errors, optional=True)
    return errors


def validate_dataset(data):
    records = [data] if isinstance(data, dict) else data
    if not isinstance(records, list):
        return [], ["JSON input must be an object or a list of objects."]
    valid, errors = [], []
    for index, record in enumerate(records):
        record_errors = validate_article(record)
        if record_errors:
            errors.extend(f"Record at index {index}: {error}" for error in record_errors)
        else:
            valid.append(record)
    return valid, errors


def validate_json_file(file_path=DEFAULT_JSON_FILE):
    path = Path(file_path)
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as error:
        print(f"ERROR: Unable to load JSON file: {error}")
        return False
    valid, errors = validate_dataset(data)
    total = len(data) if isinstance(data, list) else 1
    print(f"\n========== JSON VALIDATION REPORT ==========\nFile: {path.name}\nTotal records: {total}\nValid records: {len(valid)}\nInvalid records: {total-len(valid)}")
    for error in errors[:50]:
        print(f"- {error}")
    if len(errors) > 50:
        print(f"... and {len(errors)-50} more errors.")
    print("\nVALIDATION SUCCESSFUL." if not errors else "\nVALIDATION FAILED.")
    return not errors


if __name__ == "__main__":
    validate_json_file(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_JSON_FILE)
