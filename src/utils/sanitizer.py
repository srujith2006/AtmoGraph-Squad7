"""Input sanitization and injection detection utilities for AtmoGraph.

Protects NLP webhook ingestion, graph node metadata, and Cypher query parameters
against XSS payloads, control-character smuggling, and destructive query injection.
"""

import html
import re
import unicodedata
from typing import List, Optional

# Strip full <script> / <style> / <iframe> blocks including inner contents
_DANGEROUS_BLOCK_RE = re.compile(
    r"<\s*(script|style|iframe|object|embed)\b[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
# Strip remaining HTML tags
_HTML_TAG_RE = re.compile(r"<[^>]+>")
# Control characters except \t, \n, \r
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
# Collapse repeated spaces/tabs while preserving single newlines
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")

# Threat detection patterns
_XSS_PATTERNS = (
    re.compile(r"<\s*script\b", re.IGNORECASE),
    re.compile(r"javascript\s*:", re.IGNORECASE),
    re.compile(r"\bon(?:load|error|click|mouseover|focus)\s*=", re.IGNORECASE),
)

_CYPHER_INJECTION_PATTERNS = (
    re.compile(r"\bDETACH\s+DELETE\b", re.IGNORECASE),
    re.compile(r"\bCALL\s+dbms\.", re.IGNORECASE),
    re.compile(r"\bLOAD\s+CSV\s+FROM\b", re.IGNORECASE),
    re.compile(r"\bDROP\s+(?:INDEX|CONSTRAINT|DATABASE)\b", re.IGNORECASE),
    re.compile(r";\s*(?:MATCH|CREATE|MERGE|DELETE|DROP)\b", re.IGNORECASE),
)


def sanitize_text(value: Optional[str], max_length: int = 10000) -> str:
    """Normalize Unicode, strip dangerous HTML/script blocks, and remove control bytes."""
    if not value:
        return ""

    cleaned = unicodedata.normalize("NFKC", str(value))
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = _DANGEROUS_BLOCK_RE.sub(" ", cleaned)
    cleaned = _HTML_TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"javascript\s*:", "", cleaned, flags=re.IGNORECASE)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()

    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip()
    return cleaned


def detect_injection_threats(value: Optional[str]) -> List[str]:
    """Identify potential XSS or destructive Cypher injection payloads in untrusted text."""
    if not value:
        return []

    threats: List[str] = []
    for pattern in _XSS_PATTERNS:
        if pattern.search(value):
            threats.append("xss_payload")
            break

    for pattern in _CYPHER_INJECTION_PATTERNS:
        if pattern.search(value):
            threats.append("cypher_injection")
            break

    return threats


def sanitize_cypher_identifier(identifier: str, max_length: int = 80) -> str:
    """Validate and clean node/alert identifiers to safe characters."""
    cleaned = unicodedata.normalize("NFKC", str(identifier)).strip()
    cleaned = re.sub(r"[^A-Za-z0-9_\-\.\s]", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if not cleaned:
        raise ValueError("Identifier contains no valid alphanumeric characters after sanitization.")
    return cleaned[:max_length]
