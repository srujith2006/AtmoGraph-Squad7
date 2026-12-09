from __future__ import annotations

import importlib
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_NLP_FUNCTIONS = (
    "extract_supply_chain_info",
    "extract_from_record",
    "process_article",
    "analyze_text",
    "run_nlp",
)

DEFAULT_GNN_FUNCTIONS = (
    "predict_supply_chain_impact",
    "predict_delay",
    "predict_ripple",
    "run_gnn_inference",
)


def safe_import_module(module_name: str) -> Optional[Any]:
    """Import a module safely without crashing if it is not yet in the path."""
    try:
        return importlib.import_module(module_name)
    except Exception as exc:
        print(f"[WARN] Module '{module_name}' not imported: {exc}")
        return None


def _normalize_nlp_output(raw: Any, fallback_note: str = "") -> Dict[str, Any]:
    """Ensure NLP output always has consistent keys."""
    if not isinstance(raw, dict):
        return {
            "entities": [],
            "relationships": [],
            "detected_risks": [],
            "severity_note": fallback_note or "Non-dict NLP output normalized",
            "risk_review_candidates": [],
        }
    return {
        "entities": raw.get("entities", []),
        "relationships": raw.get("relationships", []),
        "detected_risks": raw.get("detected_risks", []),
        "severity_note": raw.get("severity_note", fallback_note),
        "risk_review_candidates": raw.get("risk_review_candidates", []),
    }


def _normalize_gnn_output(raw: Any, fallback_note: str = "") -> Dict[str, Any]:
    """Ensure GNN output always follows a clean backend-friendly structure."""
    if not isinstance(raw, dict):
        return {
            "delay_risk_tier": "UNKNOWN",
            "predicted_direct_delay_hours": 0.0,
            "downstream_ripple_predictions": [],
            "model_version": "SupplyChainGNN-v1.0",
            "note": fallback_note or "Non-dict GNN output normalized",
        }
    return {
        "delay_risk_tier": raw.get("delay_risk_tier", "UNKNOWN"),
        "predicted_direct_delay_hours": raw.get("predicted_direct_delay_hours", 0.0),
        "downstream_ripple_predictions": raw.get("downstream_ripple_predictions", []),
        "model_version": raw.get("model_version", "SupplyChainGNN-v1.0"),
        "note": raw.get("note", fallback_note),
    }


def run_nlp_stage(nlp_mod: Optional[Any], record: Dict[str, Any]) -> Dict[str, Any]:
    """Execute Week 3 NLP logic on a single incident record."""
    article = (record.get("article") or "").strip()
    if not article:
        return _normalize_nlp_output(
            {},
            fallback_note="Skipped NLP: empty or missing article text",
        )

    if nlp_mod is not None:
        for fn_name in DEFAULT_NLP_FUNCTIONS:
            fn = getattr(nlp_mod, fn_name, None)
            if callable(fn):
                try:
                    try:
                        output = fn(record)
                    except TypeError:
                        output = fn(article)
                    return _normalize_nlp_output(output)
                except Exception as exc:
                    return _normalize_nlp_output(
                        {},
                        fallback_note=f"NLP error in '{fn_name}': {exc}",
                    )

    return _normalize_nlp_output(
        {},
        fallback_note="Fallback NLP result: map your exact function in DEFAULT_NLP_FUNCTIONS",
    )


def run_gnn_stage(
    gnn_mod: Optional[Any],
    record: Dict[str, Any],
    nlp_output: Dict[str, Any],
) -> Dict[str, Any]:
    """Execute Week 3 GNN inference using record context and NLP output."""
    if gnn_mod is not None:
        for fn_name in DEFAULT_GNN_FUNCTIONS:
            fn = getattr(gnn_mod, fn_name, None)
            if callable(fn):
                try:
                    try:
                        output = fn(record, nlp_output)
                    except TypeError:
                        output = fn(nlp_output)
                    return _normalize_gnn_output(output)
                except Exception as exc:
                    return _normalize_gnn_output(
                        {},
                        fallback_note=f"GNN error in '{fn_name}': {exc}",
                    )

    return _normalize_gnn_output(
        {},
        fallback_note="Fallback GNN result: map your exact function in DEFAULT_GNN_FUNCTIONS",
    )


def run_single_record(
    record: Dict[str, Any],
    nlp_mod: Optional[Any],
    gnn_mod: Optional[Any],
) -> Dict[str, Any]:
    """Run the full Week 4 pipeline for one supply-chain incident."""
    t0 = time.perf_counter()
    nlp_data = run_nlp_stage(nlp_mod, record)
    gnn_data = run_gnn_stage(gnn_mod, record, nlp_data)
    latency_ms = round((time.perf_counter() - t0) * 1000, 2)

    has_nlp_fallback = "Fallback" in str(nlp_data.get("severity_note", ""))
    has_gnn_fallback = "Fallback" in str(gnn_data.get("note", ""))

    return {
        "record_id": record.get("record_id", "W4_REC_UNKNOWN"),
        "source": record.get("source", "week4_pipeline"),
        "article": record.get("article", ""),
        "metadata": record.get("metadata", {}),
        "entities": nlp_data["entities"],
        "relationships": nlp_data["relationships"],
        "detected_risks": nlp_data["detected_risks"],
        "severity_note": nlp_data["severity_note"],
        "risk_review_candidates": nlp_data["risk_review_candidates"],
        "gnn_predictions": gnn_data,
        "pipeline_meta": {
            "stage": "week4_integration",
            "latency_ms": latency_ms,
            "mode": "fallback_safe_mode" if (has_nlp_fallback or has_gnn_fallback) else "live_w3_connected",
        },
    }


def run_week4_pipeline(
    records: List[Dict[str, Any]],
    output_json_path: Optional[str] = "AtmoGraph_Week4_Pipeline_Output.json",
) -> List[Dict[str, Any]]:
    """Run Week 4 batch integration across multiple records and optionally save JSON."""
    nlp_mod = safe_import_module("atmo_graph_week3_nlp")
    gnn_mod = safe_import_module("atmo_graph_week3_gnn")

    results = [run_single_record(rec, nlp_mod, gnn_mod) for rec in records]

    if output_json_path:
        out_path = Path(output_json_path)
        out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    return results


if __name__ == "__main__":
    sample_batch = [
        {
            "record_id": "W4_NORM_01",
            "source": "week4_test",
            "article": "Severe port congestion in Rotterdam delayed container unloading by 36 hours.",
            "metadata": {"region": "Europe", "domain": "maritime"},
        },
        {
            "record_id": "W4_NEG_02",
            "source": "week4_test",
            "article": "Officials clarified that earlier rumors of a rail strike were false and operations remain normal.",
            "metadata": {"region": "North America", "domain": "rail"},
        },
        {
            "record_id": "W4_EDGE_03",
            "source": "week4_test",
            "article": "",
            "metadata": {"region": "Asia", "domain": "unknown"},
        },
    ]

    output = run_week4_pipeline(sample_batch)
    print(json.dumps(output, indent=2))
