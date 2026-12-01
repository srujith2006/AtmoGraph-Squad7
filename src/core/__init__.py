"""Core infrastructure package for AtmoGraph.

Exports configuration, structured logging, middleware, and exception handling.
"""

from src.core.config import Settings, get_settings
from src.core.logging import StructuredJSONFormatter, get_logger, request_id_ctx, setup_logging
from src.core.middleware import RequestLoggingMiddleware
from src.core.ratelimit import RateLimitMiddleware, SlidingWindowRateLimiter, extract_client_identifier
from src.core.exceptions import (
    AtmoGraphException,
    EntityNotFoundError,
    GraphDatabaseConnectionError,
    InferenceBridgeError,
    PayloadValidationError,
    register_exception_handlers,
)
from src.core.neo4j import Neo4jConnectionPool, get_neo4j_pool
from src.core.security import (
    AuthenticatedUser,
    create_access_token,
    decode_access_token,
    get_current_user,
    hash_password,
    require_role,
    verify_api_key,
    verify_password,
)
from src.core.auth import authenticate_user, get_user_profile, TokenResponse, UserLogin, UserProfile

__all__ = [
    "Settings",
    "get_settings",
    "setup_logging",
    "get_logger",
    "request_id_ctx",
    "StructuredJSONFormatter",
    "RequestLoggingMiddleware",
    "RateLimitMiddleware",
    "SlidingWindowRateLimiter",
    "extract_client_identifier",
    "AtmoGraphException",
    "EntityNotFoundError",
    "GraphDatabaseConnectionError",
    "InferenceBridgeError",
    "PayloadValidationError",
    "register_exception_handlers",
    "Neo4jConnectionPool",
    "get_neo4j_pool",
    "AuthenticatedUser",
    "create_access_token",
    "decode_access_token",
    "get_current_user",
    "hash_password",
    "verify_password",
    "verify_api_key",
    "require_role",
    "authenticate_user",
    "get_user_profile",
    "TokenResponse",
    "UserLogin",
    "UserProfile",
]
