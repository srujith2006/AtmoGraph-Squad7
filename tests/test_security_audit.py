"""Automated security audit and input sanitization test suite (Day 17).

Validates:
- Sanitization removes script blocks, HTML tags, javascript: URIs, and control bytes.
- Cypher injection detection flags destructive query directives.
- NLP webhook strips XSS payloads and blocks Cypher injection with HTTP 422.
- Bandit SAST scan (.bandit.yaml) and scripts/run_security_audit.py pass with 0 Medium/High findings.
"""

from pathlib import Path
import pytest
from starlette.testclient import TestClient

from scripts.run_security_audit import (
    check_security_hygiene,
    run_bandit_scan,
    verify_sanitizer_probes,
)
from src.utils.sanitizer import (
    detect_injection_threats,
    sanitize_cypher_identifier,
    sanitize_text,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.unit
def test_sanitize_text_strips_xss_and_control_bytes():
    """Verify HTML/script tags, javascript URIs, and null/control characters are stripped."""
    dirty = "<script>alert(1)</script><b>Singapore</b>\x00 Port javascript:void(0) Delay"
    cleaned = sanitize_text(dirty)
    assert "<script>" not in cleaned.lower()
    assert "alert(" not in cleaned.lower()
    assert "javascript:" not in cleaned.lower()
    assert "\x00" not in cleaned
    assert "Singapore" in cleaned
    assert "Port" in cleaned
    assert "Delay" in cleaned
    assert sanitize_text(None) == ""


@pytest.mark.unit
def test_detect_injection_threats():
    """Verify XSS and destructive Cypher injection payloads are flagged."""
    assert "xss_payload" in detect_injection_threats("<img src=x onerror=alert(1)>")
    assert "cypher_injection" in detect_injection_threats("News; MATCH (n) DETACH DELETE n")
    assert "cypher_injection" in detect_injection_threats("CALL dbms.security.listUsers()")
    assert detect_injection_threats("Typhoon disrupts maritime shipping at Rotterdam.") == []
    assert detect_injection_threats("") == []


@pytest.mark.unit
def test_sanitize_cypher_identifier():
    """Verify identifiers preserve safe names and strip dangerous characters."""
    assert sanitize_cypher_identifier("node-10; DROP INDEX") == "node-10 DROP INDEX"
    with pytest.raises(ValueError):
        sanitize_cypher_identifier("!!!@@@###")


@pytest.mark.api
def test_nlp_ingest_sanitizes_xss_and_blocks_cypher_injection(client: TestClient):
    """Verify POST /api/v1/nlp/ingest cleans XSS in title/article and rejects Cypher injection."""
    # 1. XSS payload is safely stripped while valid text ingests cleanly
    xss_payload = {
        "title": "<script>alert('pwn')</script>Rotterdam Strike Update",
        "article": "<iframe src='evil'></iframe>Port of Rotterdam freight backlog continues.",
        "source": "<b>Reuters</b>",
        "entities": [{"id": "E1", "name": "Rotterdam", "type": "GPE", "confidence": 0.95}],
        "detected_risks": [{"risk": "Strike", "location": "Rotterdam", "severity": "HIGH"}],
    }
    res_xss = client.post("/api/v1/nlp/ingest", json=xss_payload)
    assert res_xss.status_code == 201
    data = res_xss.json()
    assert "<script>" not in data["title"].lower()
    assert "Rotterdam Strike Update" in data["title"]

    # 2. Destructive Cypher injection is blocked with 422
    cypher_payload = {
        "title": "Normal headline",
        "article": "Port delay; MATCH (n) DETACH DELETE n",
        "entities": [],
        "detected_risks": [],
    }
    res_cypher = client.post("/api/v1/nlp/ingest", json=cypher_payload)
    assert res_cypher.status_code == 422
    assert res_cypher.json()["error"]["error_code"] == "PAYLOAD_VALIDATION_ERROR"


@pytest.mark.unit
def test_automated_security_audit_passes_zero_high_medium_findings():
    """Verify .bandit.yaml, Bandit SAST scan, hygiene checks, and sanitizer probes pass cleanly."""
    assert (REPO_ROOT / ".bandit.yaml").exists(), ".bandit.yaml is missing"

    bandit_res = run_bandit_scan()
    assert bandit_res["issues_count"] == 0, f"Bandit detected security issues: {bandit_res['issues']}"
    assert check_security_hygiene() == []
    assert verify_sanitizer_probes() == []
