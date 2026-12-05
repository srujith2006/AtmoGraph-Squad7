"""Centralized application configuration management for AtmoGraph.

Loads environment variables with type validation, defaults, and cached access.
"""

from functools import lru_cache
from typing import List, Optional, Union
import json
import os

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
    from pydantic import Field, field_validator, model_validator
except ImportError:  # pragma: no cover
    # Graceful fallback if pydantic-settings is not yet installed in clean environment
    from pydantic import BaseModel as BaseSettings, Field  # type: ignore
    SettingsConfigDict = dict  # type: ignore
    def field_validator(*args, **kwargs):  # type: ignore
        def decorator(f):
            return f
        return decorator
    def model_validator(*args, **kwargs):  # type: ignore
        def decorator(f):
            return f
        return decorator


class Settings(BaseSettings):
    """AtmoGraph runtime environment configuration."""

    # Application Metadata
    app_name: str = Field(default="AtmoGraph Ripple Predictor", description="Application display name")
    app_version: str = Field(default="1.0.0", description="Semantic version")
    environment: str = Field(default="development", description="Runtime environment: development | staging | production")
    debug: bool = Field(default=True, description="Enable verbose debug mode and tracebacks")
    api_prefix: str = Field(default="/api/v1", description="Global REST API route prefix")

    # Network / Host
    host: str = Field(default="127.0.0.1", description="Bind IP address")
    port: int = Field(default=8000, description="Listening TCP port")

    # Security & CORS
    cors_origins: Union[List[str], str] = Field(
        default=[
            "http://localhost:3000",
            "http://localhost:5173",
            "http://127.0.0.1:3000",
            "http://127.0.0.1:5173",
        ],
        description="Allowed CORS origin domains"
    )
    cors_allow_credentials: bool = Field(
        default=True,
        description="Allow credentials (Authorization/cookies) in CORS requests"
    )
    cors_allowed_methods: List[str] = Field(
        default=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        description="Explicit HTTP methods permitted across CORS"
    )
    cors_allowed_headers: List[str] = Field(
        default=["Authorization", "Content-Type", "X-API-Key", "X-Webhook-Secret", "X-Request-ID"],
        description="Explicit HTTP request headers permitted across CORS"
    )
    cors_origin_regex: Optional[str] = Field(
        default=None,
        description="Optional strict regex pattern for dynamic HTTPS preview origins"
    )
    jwt_secret_key: str = Field(
        default="atmograph-secret-jwt-key-squad7-2026",
        description="Secret key for signing JWT tokens"
    )
    jwt_algorithm: str = Field(default="HS256", description="Algorithm for signing JWT tokens")
    jwt_access_token_expire_minutes: int = Field(
        default=60,
        description="Expiration time for access tokens in minutes"
    )
    api_keys: Union[List[str], str] = Field(
        default=["atmograph_live_webhook_key_2026", "atmograph_internal_service_key_2026"],
        description="Authorized programmatic API keys"
    )
    rate_limit_enabled: bool = Field(default=True, description="Enable sliding-window rate limiting middleware")
    rate_limit_requests_per_minute: int = Field(
        default=120,
        description="Maximum general HTTP requests per client per sliding window"
    )
    rate_limit_gnn_per_minute: int = Field(
        default=30,
        description="Maximum heavy GNN/simulation requests per client per sliding window"
    )
    rate_limit_window_seconds: int = Field(
        default=60,
        description="Sliding window duration in seconds for rate limiting"
    )

    # Observability & Structured Logging
    log_level: str = Field(default="INFO", description="Standard logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)")
    log_json_format: bool = Field(default=True, description="Output structured JSON instead of plain text")
    request_id_header: str = Field(default="X-Request-ID", description="HTTP header key for distributed correlation ID")

    # Graph Database (Neo4j)
    neo4j_uri: str = Field(default="bolt://localhost:7687", description="Neo4j Bolt connection URI")
    neo4j_user: str = Field(default="neo4j", description="Neo4j authentication user")
    neo4j_password: str = Field(default="password", description="Neo4j authentication password")
    neo4j_database: str = Field(default="neo4j", description="Target Neo4j graph database")
    neo4j_max_connection_pool_size: int = Field(default=50, description="Max connection pool size")
    neo4j_connection_timeout: float = Field(default=5.0, description="Connection timeout in seconds")
    neo4j_leak_threshold_seconds: float = Field(
        default=10.0,
        gt=0.0,
        description="Threshold in seconds after which an unclosed Neo4j session lease is flagged as a leak",
    )
    neo4j_auto_init_indexes: bool = Field(
        default=True,
        description="Automatically apply idempotent Cypher constraints and indexes during API startup",
    )

    # NLP Ingestion & GNN Bridge
    nlp_webhook_secret: str = Field(
        default="atmo-graph-secret-key-change-in-prod",
        description="Shared HMAC secret for verifying NLP worker webhooks"
    )
    gnn_model_path: str = Field(default="models/gnn_ripple_predictor.pt", description="Path to trained GNN weights")
    gnn_device: str = Field(default="cpu", description="Compute device for PyTorch Geometric (cpu, cuda, mps)")

    # Performance & Dual-Tier Caching (LRU + Redis)
    cache_enabled: bool = Field(
        default=True,
        description="Enable dual-tier L1 LRU and L2 Redis caching for topology queries"
    )
    cache_max_entries: int = Field(
        default=256,
        ge=1,
        description="Maximum number of entries in L1 in-memory LRU cache"
    )
    cache_default_ttl_seconds: int = Field(
        default=60,
        ge=1,
        description="Default time-to-live in seconds for cached topology and metrics entries"
    )
    redis_url: Optional[str] = Field(
        default=None,
        description="Optional Redis server URL for L2 distributed cache (e.g. redis://localhost:6379/0)"
    )
    redis_connect_timeout: float = Field(
        default=1.0,
        gt=0.0,
        description="Socket and connect timeout in seconds for Redis adapter"
    )
    cache_key_prefix: str = Field(
        default="atmograph:cache:",
        description="Namespace prefix applied to all topology cache keys"
    )

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Union[str, List[str]]) -> List[str]:
        """Parse CORS origins whether provided as a JSON array or comma-separated string."""
        if isinstance(value, str):
            value = value.strip()
            if value.startswith("[") and value.endswith("]"):
                try:
                    return json.loads(value)
                except json.JSONDecodeError:
                    pass
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def validate_cors_security(self) -> "Settings":
        """Enforce strict CORS origin whitelist rules against wildcard credential exposure."""
        origins = self.cors_origins if isinstance(self.cors_origins, list) else [self.cors_origins]
        normalized: List[str] = []
        for origin in origins:
            cleaned = origin.strip().rstrip("/")
            if cleaned == "*":
                if self.cors_allow_credentials:
                    raise ValueError(
                        "Wildcard '*' CORS origin cannot be combined with cors_allow_credentials=True."
                    )
                normalized.append(cleaned)
                continue
            if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
                raise ValueError(
                    f"Invalid CORS origin '{origin}': must specify an explicit http:// or https:// scheme."
                )
            normalized.append(cleaned)
        self.cors_origins = normalized
        return self

    @field_validator("api_keys", mode="before")
    @classmethod
    def parse_api_keys(cls, value: Union[str, List[str]]) -> List[str]:
        """Parse API keys list whether provided as a JSON array or comma-separated string."""
        if isinstance(value, str):
            value = value.strip()
            if value.startswith("[") and value.endswith("]"):
                try:
                    return json.loads(value)
                except json.JSONDecodeError:
                    pass
            return [key.strip() for key in value.split(",") if key.strip()]
        return value

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False
    ) if "SettingsConfigDict" in globals() else {}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Retrieve cached instance of application settings."""
    return Settings()
