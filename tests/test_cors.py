"""Automated test suite for CORS whitelist hardening, security headers, and TLS settings (Day 18).

Validates:
- Wildcard '*' CORS origin rejection when credentials are enabled.
- Explicit http:// or https:// scheme enforcement in Settings.
- Preflight OPTIONS and GET Origin header enforcement against trusted vs untrusted domains.
- OWASP security headers attached to FastAPI HTTP responses.
- nginx/ssl.conf TLS 1.2/1.3, HSTS, OCSP stapling, and HTTPS redirect directives.
"""

from pathlib import Path
import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from src.core.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent
SSL_CONF_PATH = REPO_ROOT / "nginx" / "ssl.conf"


@pytest.mark.unit
def test_wildcard_cors_with_credentials_is_rejected():
    """Verify Settings blocks wildcard '*' CORS origins when credentials are enabled."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(cors_origins=["*"], cors_allow_credentials=True)
    assert "wildcard" in str(exc_info.value).lower()


@pytest.mark.unit
def test_invalid_cors_origin_scheme_is_rejected():
    """Verify Settings rejects origins missing explicit http:// or https:// schemes."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(cors_origins=["ftp://insecure.example.com"])
    assert "scheme" in str(exc_info.value).lower()


@pytest.mark.unit
def test_cors_trailing_slash_is_normalized():
    """Verify trailing slashes are stripped cleanly during origin normalization."""
    s = Settings(cors_origins=["https://app.atmograph.io/"])
    assert s.cors_origins == ["https://app.atmograph.io"]


@pytest.mark.api
def test_trusted_origin_cors_and_preflight(client: TestClient):
    """Verify whitelisted origin succeeds on GET and preflight OPTIONS requests."""
    trusted_origin = "http://127.0.0.1:5173"

    res_get = client.get("/health", headers={"Origin": trusted_origin})
    assert res_get.status_code == 200
    assert res_get.headers.get("access-control-allow-origin") == trusted_origin
    assert res_get.headers.get("access-control-allow-credentials") == "true"

    res_opt = client.options(
        "/api/v1/graph/topology",
        headers={
            "Origin": trusted_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        },
    )
    assert res_opt.status_code == 200
    assert res_opt.headers.get("access-control-allow-origin") == trusted_origin
    allowed_methods = res_opt.headers.get("access-control-allow-methods", "")
    assert "POST" in allowed_methods


@pytest.mark.api
def test_untrusted_origin_and_disallowed_method_rejected(client: TestClient):
    """Verify untrusted third-party origins and disallowed methods are blocked."""
    evil_origin = "https://malicious-attacker.example"

    res_get = client.get("/health", headers={"Origin": evil_origin})
    assert res_get.status_code == 200
    assert "access-control-allow-origin" not in res_get.headers

    res_opt = client.options(
        "/api/v1/graph/topology",
        headers={
            "Origin": evil_origin,
            "Access-Control-Request-Method": "POST",
        },
    )
    assert res_opt.status_code == 400

    res_trace = client.options(
        "/api/v1/graph/topology",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "TRACE",
        },
    )
    assert res_trace.status_code == 400


@pytest.mark.api
def test_security_response_headers_present(client: TestClient):
    """Verify OWASP HTTP hardening headers are injected on API responses."""
    res = client.get("/health")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "geolocation=()" in res.headers.get("Permissions-Policy", "")


@pytest.mark.unit
def test_nginx_ssl_conf_tls_hardening():
    """Verify nginx/ssl.conf enforces TLS 1.2/1.3, HSTS, OCSP stapling, and HTTPS redirect."""
    assert SSL_CONF_PATH.exists(), "nginx/ssl.conf is missing"
    content = SSL_CONF_PATH.read_text(encoding="utf-8")

    assert "listen 443 ssl http2;" in content
    assert "return 301 https://$host$request_uri;" in content
    assert "ssl_protocols TLSv1.2 TLSv1.3;" in content
    assert "Strict-Transport-Security" in content
    assert "ssl_stapling on;" in content
    assert "X-Frame-Options" in content
    assert "X-Content-Type-Options" in content
    assert "location /ws/" in content
    assert "proxy_set_header Upgrade $http_upgrade;" in content
