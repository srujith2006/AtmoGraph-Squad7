"""Automated test suite validating JWT authentication, API keys, and RBAC authorization.

Tests:
- Password hashing and timing-safe verification.
- Signed JWT token creation, decoding, and expiration enforcement.
- API key verification via X-API-Key header.
- OAuth2 password login endpoint (/api/v1/auth/token) via JSON and form data.
- Profile retrieval (/api/v1/auth/me) with Bearer token and API key.
- Role-based access control (RBAC) permissions and 403 Forbidden enforcement.
"""

from datetime import timedelta
import pytest
from fastapi import HTTPException

from src.core.auth import authenticate_user, get_user_profile
from src.core.security import (
    AuthenticatedUser,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_api_key,
    verify_password,
)


@pytest.mark.unit
def test_password_hashing_and_verification():
    """Verify passwords are salted and hashed with timing-safe validation."""
    raw_pass = "SecurePassphrase2026!"
    hashed = hash_password(raw_pass)

    assert hashed != raw_pass
    assert "$" in hashed
    assert verify_password(raw_pass, hashed) is True
    assert verify_password("WrongPassword123", hashed) is False
    assert verify_password(raw_pass, "corrupted_hash") is False


@pytest.mark.unit
def test_jwt_token_creation_and_payload_decoding():
    """Verify JWT access tokens contain proper claims and expiration."""
    token = create_access_token(
        subject="test_user",
        role="analyst",
        scopes=["read", "write"]
    )
    assert isinstance(token, str)

    payload = decode_access_token(token)
    assert payload["sub"] == "test_user"
    assert payload["role"] == "analyst"
    assert "read" in payload["scopes"]
    assert "write" in payload["scopes"]
    assert "exp" in payload
    assert "iat" in payload


@pytest.mark.unit
def test_jwt_token_expiration_rejection():
    """Verify expired JWT tokens raise HTTP 401 Unauthorized."""
    expired_token = create_access_token(
        subject="expired_user",
        expires_delta=timedelta(seconds=-10)
    )

    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(expired_token)

    assert exc_info.value.status_code == 401
    assert "expired" in exc_info.value.detail.lower()


@pytest.mark.unit
def test_jwt_invalid_token_rejection():
    """Verify tampered or garbage JWT tokens are rejected."""
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token("not.a.valid.jwt.token")

    assert exc_info.value.status_code == 401


@pytest.mark.unit
def test_api_key_verification():
    """Verify valid and invalid programmatic API keys."""
    valid_key = "atmograph_live_webhook_key_2026"
    assert verify_api_key(valid_key) is True
    assert verify_api_key("invalid_fake_key_12345") is False
    assert verify_api_key("") is False


@pytest.mark.unit
def test_user_authentication_service():
    """Verify credential matching against in-memory user registry."""
    admin_user = authenticate_user("admin", "AtmographAdmin2026!")
    assert admin_user is not None
    assert admin_user["role"] == "admin"

    bad_pass = authenticate_user("admin", "WrongPass123!")
    assert bad_pass is None

    unknown_user = authenticate_user("nonexistent_user", "SomePass123!")
    assert unknown_user is None


@pytest.mark.api
def test_login_json_payload_success(client):
    """Verify POST /api/v1/auth/token with JSON body returns JWT token."""
    response = client.post(
        "/api/v1/auth/token",
        json={"username": "admin", "password": "AtmographAdmin2026!"}
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["username"] == "admin"
    assert data["role"] == "admin"


@pytest.mark.api
def test_login_form_data_success(client):
    """Verify POST /api/v1/auth/token with form-data (OAuth2 standard)."""
    response = client.post(
        "/api/v1/auth/token",
        data={"username": "analyst", "password": "SupplyChainRisk2026!"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["username"] == "analyst"
    assert data["role"] == "analyst"


@pytest.mark.api
def test_login_invalid_credentials_returns_401(client):
    """Verify invalid credentials return 401 Unauthorized."""
    response = client.post(
        "/api/v1/auth/token",
        json={"username": "admin", "password": "WrongPassword!"}
    )
    assert response.status_code == 401
    err_msg = response.json().get("error", {}).get("message", "") or response.json().get("detail", "")
    assert "incorrect username or password" in err_msg.lower()


@pytest.mark.api
def test_get_current_user_profile_with_bearer_token(client):
    """Verify GET /api/v1/auth/me returns profile when presented with Bearer token."""
    # Obtain token
    login_resp = client.post(
        "/api/v1/auth/token",
        json={"username": "analyst", "password": "SupplyChainRisk2026!"}
    )
    token = login_resp.json()["access_token"]

    # Request profile
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    profile = response.json()
    assert profile["username"] == "analyst"
    assert profile["role"] == "analyst"
    assert profile["email"] == "analyst@atmograph.internal"


@pytest.mark.api
def test_get_current_user_profile_with_api_key(client):
    """Verify GET /api/v1/auth/me authenticates via X-API-Key header."""
    response = client.get(
        "/api/v1/auth/me",
        headers={"X-API-Key": "atmograph_live_webhook_key_2026"}
    )
    assert response.status_code == 200
    profile = response.json()
    assert "apikey-client" in profile["username"]
    assert profile["role"] == "service"


@pytest.mark.api
def test_get_current_user_profile_missing_credentials_returns_401(client):
    """Verify GET /api/v1/auth/me without credentials returns 401 Unauthorized."""
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    err_msg = response.json().get("error", {}).get("message", "") or response.json().get("detail", "")
    assert "missing authentication credentials" in err_msg.lower()


@pytest.mark.api
def test_verify_api_key_endpoint(client):
    """Verify POST /api/v1/auth/verify-key endpoint."""
    resp_valid = client.post(
        "/api/v1/auth/verify-key",
        json={"api_key": "atmograph_live_webhook_key_2026"}
    )
    assert resp_valid.status_code == 200
    assert resp_valid.json()["valid"] is True

    resp_invalid = client.post(
        "/api/v1/auth/verify-key",
        json={"api_key": "completely_invalid_key_999"}
    )
    assert resp_invalid.status_code == 200
    assert resp_invalid.json()["valid"] is False


@pytest.mark.api
def test_rbac_admin_endpoint_authorization(client):
    """Verify GET /api/v1/auth/admin-only allows admin and rejects analyst/viewer with 403."""
    # 1. Admin login -> 200 OK
    admin_login = client.post(
        "/api/v1/auth/token",
        json={"username": "admin", "password": "AtmographAdmin2026!"}
    )
    admin_token = admin_login.json()["access_token"]
    admin_resp = client.get(
        "/api/v1/auth/admin-only",
        headers={"Authorization": f"Bearer {admin_token}"}
    )
    assert admin_resp.status_code == 200
    assert admin_resp.json()["status"] == "authorized"

    # 2. Analyst login -> 403 Forbidden
    analyst_login = client.post(
        "/api/v1/auth/token",
        json={"username": "analyst", "password": "SupplyChainRisk2026!"}
    )
    analyst_token = analyst_login.json()["access_token"]
    analyst_resp = client.get(
        "/api/v1/auth/admin-only",
        headers={"Authorization": f"Bearer {analyst_token}"}
    )
    assert analyst_resp.status_code == 403
    err_msg = analyst_resp.json().get("error", {}).get("message", "") or analyst_resp.json().get("detail", "")
    assert "not permitted" in err_msg.lower()

    # 3. Viewer login -> 403 Forbidden
    viewer_login = client.post(
        "/api/v1/auth/token",
        json={"username": "viewer", "password": "AtmographViewer2026!"}
    )
    viewer_token = viewer_login.json()["access_token"]
    viewer_resp = client.get(
        "/api/v1/auth/admin-only",
        headers={"Authorization": f"Bearer {viewer_token}"}
    )
    assert viewer_resp.status_code == 403
