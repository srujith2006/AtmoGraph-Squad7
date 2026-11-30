"""Authentication and security REST API route handlers.

Endpoints:
- POST /api/v1/auth/token: Exchange username/password for signed JWT access token.
- GET  /api/v1/auth/me: Retrieve current authenticated principal identity.
- POST /api/v1/auth/verify-key: Test validity of an X-API-Key programmatic token.
- GET  /api/v1/auth/admin-only: RBAC test endpoint accessible exclusively by administrators.
"""

from typing import Optional
import urllib.parse
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm

from src.core.auth import (
    APIKeyVerificationRequest,
    APIKeyVerificationResponse,
    TokenResponse,
    UserLogin,
    UserProfile,
    authenticate_user,
    get_user_profile
)
from src.core.config import get_settings
from src.core.logging import get_logger
from src.core.security import (
    AuthenticatedUser,
    create_access_token,
    get_current_user,
    require_role,
    verify_api_key
)

logger = get_logger("atmograph.api.auth")
router = APIRouter(prefix="/auth", tags=["Security & Authentication"])


@router.post(
    "/token",
    response_model=TokenResponse,
    summary="Authenticate user and issue JWT access token",
    description="Accepts username/password and issues a signed JWT access token valid for 60 minutes."
)
async def login_for_access_token(request: Request):
    """Authenticate user via form-data (Swagger OAuth2 standard) or JSON payload."""
    settings = get_settings()

    content_type = request.headers.get("content-type", "")
    username: Optional[str] = None
    password: Optional[str] = None

    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        try:
            form = await request.form()
            username = form.get("username")
            password = form.get("password")
        except Exception:
            raw_body = (await request.body()).decode("utf-8")
            parsed = urllib.parse.parse_qs(raw_body)
            username = parsed.get("username", [None])[0]
            password = parsed.get("password", [None])[0]
    else:
        try:
            body = await request.json()
            if isinstance(body, dict):
                username = body.get("username")
                password = body.get("password")
        except Exception:
            pass

    if not username or not password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username and password are required for token generation"
        )

    user = authenticate_user(username, password)
    if not user:
        logger.warning(f"Failed authentication attempt for username='{username}'")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"}
        )

    access_token = create_access_token(
        subject=user["username"],
        role=user["role"],
        scopes=user["scopes"]
    )

    logger.info(f"Issued JWT access token for user='{username}' [role={user['role']}]")
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.jwt_access_token_expire_minutes * 60,
        username=user["username"],
        role=user["role"],
        scopes=user["scopes"]
    )


@router.get(
    "/me",
    response_model=UserProfile,
    summary="Get current user profile",
    description="Returns detailed account attributes for the authenticated token bearer."
)
async def read_current_user_profile(
    current_user: AuthenticatedUser = Depends(get_current_user)
):
    """Retrieve profile of the currently authenticated principal."""
    profile = get_user_profile(current_user.username)
    if profile:
        return profile

    # Fallback profile for programmatic service keys
    return UserProfile(
        username=current_user.username,
        role=current_user.role,
        scopes=current_user.scopes,
        full_name=f"Service Principal ({current_user.auth_type.upper()})",
        email="service@atmograph.internal",
        is_active=True
    )


@router.post(
    "/verify-key",
    response_model=APIKeyVerificationResponse,
    summary="Verify programmatic API key",
    description="Tests an API key against the server's configured whitelist without exposing secret keys."
)
async def verify_programmatic_api_key(body: APIKeyVerificationRequest):
    """Verify validity of an API key."""
    is_valid = verify_api_key(body.api_key)
    prefix = body.api_key[:12] + "..." if len(body.api_key) >= 12 else body.api_key
    return APIKeyVerificationResponse(
        valid=is_valid,
        status="active" if is_valid else "rejected",
        key_prefix=prefix
    )


@router.get(
    "/admin-only",
    summary="Admin role authorization test probe",
    description="Endpoint restricted strictly to users with the 'admin' role."
)
async def admin_authorization_probe(
    admin_user: AuthenticatedUser = Depends(require_role(["admin"]))
):
    """Validate that RBAC blocks non-admin callers."""
    return {
        "status": "authorized",
        "message": f"Welcome, administrator {admin_user.username}.",
        "role": admin_user.role
    }
