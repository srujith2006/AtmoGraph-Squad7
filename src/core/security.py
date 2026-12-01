"""Cryptographic security, JWT tokens, password hashing, and API key verification.

Provides:
- PBKDF2-HMAC-SHA256 password hashing and timing-safe verification.
- Signed JSON Web Token (JWT) issuance and validation with expiration controls.
- Fast, secure API key header verification for programmatic integrations.
- Role-based FastAPI dependency injection providers.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import secrets
from typing import Any, Dict, List, Optional

import jwt
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer
from pydantic import BaseModel, Field

from src.core.config import get_settings
from src.core.logging import get_logger

logger = get_logger("atmograph.security")

# Security Schemes for OpenAPI documentation
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


class AuthenticatedUser(BaseModel):
    """Normalized authenticated principal representation."""
    username: str
    role: str = "analyst"  # admin | analyst | viewer | service
    scopes: List[str] = Field(default_factory=list)
    auth_type: str = "bearer"  # bearer | api_key


# ==============================================================================
# 1. Password Hashing & Verification (PBKDF2-HMAC-SHA256)
# ==============================================================================

def hash_password(password: str) -> str:
    """Hash password using PBKDF2 with SHA-256 and a cryptographically random salt."""
    salt = secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations=100_000
    )
    return f"{salt}${key.hex()}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password against stored salt and key using constant-time comparison."""
    try:
        salt, key_hex = hashed_password.split("$", 1)
        key = hashlib.pbkdf2_hmac(
            "sha256",
            plain_password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations=100_000
        )
        return hmac.compare_digest(key.hex(), key_hex)
    except Exception as exc:
        logger.warning(f"Password verification failure: {exc}")
        return False


# ==============================================================================
# 2. JWT Access Token Issuance and Decoding
# ==============================================================================

def create_access_token(
    subject: str,
    role: str = "analyst",
    scopes: Optional[List[str]] = None,
    expires_delta: Optional[timedelta] = None
) -> str:
    """Issue a signed JWT access token for an authenticated user."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.jwt_access_token_expire_minutes)

    payload = {
        "sub": subject,
        "role": role,
        "scopes": scopes or [],
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "iss": settings.app_name
    }

    encoded_jwt = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded_jwt


def decode_access_token(token: str) -> Dict[str, Any]:
    """Decode and validate a JWT access token signature and expiration."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat"]}
        )
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has expired",
            headers={"WWW-Authenticate": "Bearer error=\"invalid_token\", error_description=\"token has expired\""}
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid authentication token: {str(exc)}",
            headers={"WWW-Authenticate": "Bearer error=\"invalid_token\""}
        )


# ==============================================================================
# 3. API Key Verification
# ==============================================================================

def verify_api_key(key: str) -> bool:
    """Timing-safe verification of programmatic API keys against whitelist."""
    if not key:
        return False
    settings = get_settings()
    authorized_keys = settings.api_keys if isinstance(settings.api_keys, list) else [settings.api_keys]
    return any(hmac.compare_digest(key, auth_key) for auth_key in authorized_keys)


# ==============================================================================
# 4. FastAPI Authentication Dependencies
# ==============================================================================

async def get_current_user(
    token: Optional[str] = Security(oauth2_scheme),
    api_key: Optional[str] = Security(api_key_header)
) -> AuthenticatedUser:
    """Authenticate incoming request using either Bearer JWT or X-API-Key."""
    # Priority 1: Bearer JWT Token
    if token:
        payload = decode_access_token(token)
        username = payload.get("sub")
        if not username:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token payload missing subject identifier",
                headers={"WWW-Authenticate": "Bearer"}
            )
        return AuthenticatedUser(
            username=username,
            role=payload.get("role", "analyst"),
            scopes=payload.get("scopes", []),
            auth_type="bearer"
        )

    # Priority 2: X-API-Key Header
    if api_key:
        if verify_api_key(api_key):
            return AuthenticatedUser(
                username=f"apikey-client-{api_key[:8]}",
                role="service",
                scopes=["read", "write", "ingest"],
                auth_type="api_key"
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or unrecognized API key provided in X-API-Key header",
                headers={"WWW-Authenticate": "ApiKey"}
            )

    # Neither provided
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing authentication credentials. Provide Authorization Bearer token or X-API-Key header.",
        headers={"WWW-Authenticate": "Bearer, ApiKey"}
    )


async def get_optional_current_user(
    token: Optional[str] = Security(oauth2_scheme),
    api_key: Optional[str] = Security(api_key_header)
) -> Optional[AuthenticatedUser]:
    """Retrieve user if credentials are supplied, otherwise return None."""
    if not token and not api_key:
        return None
    try:
        return await get_current_user(token=token, api_key=api_key)
    except HTTPException:
        return None


def require_role(allowed_roles: List[str]):
    """Dependency factory enforcing role-based access control (RBAC)."""
    async def _role_checker(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.role not in allowed_roles and user.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access forbidden: User role '{user.role}' not permitted for this endpoint. Required: {allowed_roles}"
            )
        return user
    return _role_checker
