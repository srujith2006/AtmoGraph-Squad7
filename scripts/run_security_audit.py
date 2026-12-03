"""Automated Security Vulnerability Audit CLI for AtmoGraph.

Executes:
1. Bandit Static Application Security Testing (SAST) across src/ using .bandit.yaml.
2. Configuration hygiene checks (CORS wildcard restriction, non-root Dockerfile user).
3. Input sanitization & injection detection regression probes.
"""

import json
from pathlib import Path
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.core.config import get_settings
from src.utils.sanitizer import detect_injection_threats, sanitize_text


def run_bandit_scan() -> dict:
    """Execute Bandit SAST scan on src/ at medium+ severity and parse JSON report."""
    config_path = REPO_ROOT / ".bandit.yaml"
    cmd = [
        sys.executable,
        "-m",
        "bandit",
        "-c",
        str(config_path),
        "-r",
        str(REPO_ROOT / "src"),
        "-ll",
        "-f",
        "json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        report = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except json.JSONDecodeError:
        report = {"raw_stdout": proc.stdout, "raw_stderr": proc.stderr}

    issues = report.get("results", [])
    return {
        "returncode": proc.returncode,
        "issues_count": len(issues),
        "issues": issues,
    }


def check_security_hygiene() -> list:
    """Audit runtime configuration and Docker setup for security anti-patterns."""
    failures = []
    settings = get_settings()

    origins = settings.cors_origins if isinstance(settings.cors_origins, list) else [settings.cors_origins]
    if "*" in origins:
        failures.append("Wildcard '*' CORS origin is disallowed when allow_credentials=True.")

    if len(settings.jwt_secret_key) < 16:
        failures.append("JWT secret key must be at least 16 characters.")

    dockerfile_backend = REPO_ROOT / "Dockerfile.backend"
    if dockerfile_backend.exists():
        content = dockerfile_backend.read_text(encoding="utf-8")
        if "USER appuser" not in content:
            failures.append("Dockerfile.backend must switch to non-root USER appuser.")

    return failures


def verify_sanitizer_probes() -> list:
    """Run adversarial sanitization vectors verifying XSS and Cypher injection filtering."""
    failures = []

    xss_input = "<script>alert('xss')</script>Port of Singapore disruption"
    cleaned_xss = sanitize_text(xss_input)
    if "<script>" in cleaned_xss.lower() or "alert(" in cleaned_xss.lower():
        failures.append(f"XSS script block survived sanitization: {cleaned_xss}")

    threats = detect_injection_threats("Test article; MATCH (n) DETACH DELETE n")
    if "cypher_injection" not in threats:
        failures.append("Failed to detect destructive Cypher injection pattern.")

    return failures


def main() -> int:
    print("=== AtmoGraph Automated Security Audit ===")

    bandit_res = run_bandit_scan()
    print(f"[1/3] Bandit SAST (Medium/High): {bandit_res['issues_count']} issue(s) detected")
    for issue in bandit_res["issues"]:
        print(f"  - {issue.get('test_id')}: {issue.get('issue_text')} ({issue.get('filename')}:{issue.get('line_number')})")

    hygiene_failures = check_security_hygiene()
    print(f"[2/3] Security Configuration Hygiene: {len(hygiene_failures)} failure(s)")
    for f in hygiene_failures:
        print(f"  - {f}")

    sanitizer_failures = verify_sanitizer_probes()
    print(f"[3/3] Input Sanitizer Adversarial Probes: {len(sanitizer_failures)} failure(s)")
    for f in sanitizer_failures:
        print(f"  - {f}")

    total_failures = bandit_res["issues_count"] + len(hygiene_failures) + len(sanitizer_failures)
    if total_failures == 0:
        print("AUDIT PASSED: 0 vulnerabilities or hygiene violations detected.")
        return 0

    print(f"AUDIT FAILED: {total_failures} total issue(s) found.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
