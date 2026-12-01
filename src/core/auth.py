"""Authentication data contracts, user registry, and credential authentication service.

Provides:
- Pydantic v2 schemas for OAuth2 token responses, login requests, and user profiles.
- In-memory secured user registry with pre-hashed credentials.
- Credential validation and token issuance service.
"""

from typing import Dict, List, Optional
from pydantic import BaseModel, Field

from src.core.security import hash_password, verify_password, create_access_token


class UserLogin(BaseModel):
    """User login request payload."""
    username: str = Field(..., description="Unique user identifier", min_length=3)
    password: str = Field(..., description="Account password", min_length=6)


class TokenResponse(BaseModel):
    """OAuth2 compliant JWT access token response."""
    access_token: str = Field(..., description="Signed JWT access token")
    token_type: str = Field(default="bearer", description="Token type")
    expires_in: int = Field(default=3600, description="Token lifetime in seconds")
    username: str = Field(..., description="Authenticated user identifier")
    role: str = Field(..., description="Assigned authorization role")
    scopes: List[str] = Field(default_factory=list, description="Granted authorization scopes")


class UserProfile(BaseModel):
    """User account details response."""
    username: str
    role: str
    scopes: List[str]
    is_active: bool = True
    full_name: str
    email: str


class APIKeyVerificationRequest(BaseModel):
    """Request payload to test an API key."""
    api_key: str = Field(..., min_length=8, description="API key to validate")


class APIKeyVerificationResponse(BaseModel):
    """API key verification status response."""
    valid: bool
    status: str
    key_prefix: str


# ==============================================================================
# In-Memory Secured User Store (Initialized with PBKDF2 Hashed Passwords)
# ==============================================================================

_USER_DATABASE: Dict[str, dict] = {
    "admin": {
        "username": "admin",
        "hashed_password": hash_password("AtmographAdmin2026!"),
        "role": "admin",
        "scopes": ["read", "write", "admin", "ingest"],
        "full_name": "AtmoGraph Lead Administrator",
        "email": "admin@atmograph.internal",
        "is_active": True
    },
    "analyst": {
        "username": "analyst",
        "hashed_password": hash_password("SupplyChainRisk2026!"),
        "role": "analyst",
        "scopes": ["read", "write", "ingest"],
        "full_name": "Supply Chain Risk Analyst",
        "email": "analyst@atmograph.internal",
        "is_active": True
    },
    "viewer": {
        "username": "viewer",
        "hashed_password": hash_password("AtmographViewer2026!"),
        "role": "viewer",
        "scopes": ["read"],
        "full_name": "Read-Only Dashboard Viewer",
        "email": "viewer@atmograph.internal",
        "is_active": True
    }
}


def authenticate_user(username: str, password: str) -> Optional[dict]:
    """Authenticate user credentials against user store."""
    user = _USER_DATABASE.get(username)
    if not user:
        return None
    if not user.get("is_active", True):
        return None
    if not verify_password(password, user["hashed_password"]):
        return None
    return user


def get_user_profile(username: str) -> Optional[UserProfile]:
    """Retrieve user profile by username."""
    user = _USER_DATABASE.get(username)
    if not user:
        return None
    return UserProfile(
        username=user["username"],
        role=user["role"],
        scopes=user["scopes"],
        full_name=user["full_name"],
        email=user["email"],
        is_active=user["is_active"]
    )
