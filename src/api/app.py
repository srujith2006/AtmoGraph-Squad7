"""FastAPI application factory and middleware wiring for AtmoGraph."""

from contextlib import asynccontextmanager
from typing import AsyncGenerator
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.core.config import get_settings
from src.core.logging import setup_logging, get_logger
from src.core.middleware import RequestLoggingMiddleware
from src.core.ratelimit import RateLimitMiddleware, SlidingWindowRateLimiter
from src.core.exceptions import register_exception_handlers
from src.core.neo4j import get_neo4j_pool
from src.services.cache import get_topology_cache
from src.api.routes.health import router as health_router
from src.api.routes.graph import router as graph_router
from src.api.routes.nlp import router as nlp_router
from src.api.routes.predictions import router as predictions_router
from src.api.routes.websocket import router as websocket_router, rest_ws_router
from src.api.routes.telemetry import router as telemetry_router
from src.api.routes.auth import router as auth_router
from src.api.routes.export import router as export_router

logger = get_logger("atmograph.api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager initializing resources and structured logging."""
    settings = get_settings()
    setup_logging(log_level=settings.log_level, json_format=settings.log_json_format)
    logger.info(
        f"Starting {settings.app_name} v{settings.app_version} [{settings.environment}]",
        extra={"environment": settings.environment, "debug": settings.debug}
    )
    # Initialize Neo4j connection pool and dual-tier LRU/Redis cache with resilient fallback
    pool = get_neo4j_pool()
    await pool.connect(max_retries=1, initial_delay=0.1)
    if settings.neo4j_auto_init_indexes:
        await pool.ensure_indexes()
    cache = get_topology_cache()
    await cache.initialize()
    yield
    logger.info(f"Shutting down {settings.app_name}")
    await cache.shutdown()
    await pool.close()


def create_app() -> FastAPI:
    """Build and configure the FastAPI application instance."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "AtmoGraph API: Supply Chain Ripple Effect Predictor. "
            "Predicting multi-hop delays by mapping live news disruptions onto a global supply chain graph."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # 1. Register Centralized Exception Handlers
    register_exception_handlers(app)

    # 2. Attach Sliding-Window Rate Limiting Middleware (inner to logging so 429s are logged)
    rate_limiter = SlidingWindowRateLimiter(
        general_limit=settings.rate_limit_requests_per_minute,
        heavy_limit=settings.rate_limit_gnn_per_minute,
        window_seconds=settings.rate_limit_window_seconds,
    )
    app.state.rate_limiter = rate_limiter
    app.add_middleware(
        RateLimitMiddleware,
        limiter=rate_limiter,
        enabled=settings.rate_limit_enabled,
    )

    # 3. Attach Custom Observability & Request Logging Middleware
    app.add_middleware(RequestLoggingMiddleware, header_name=settings.request_id_header)

    # 4. Attach Hardened CORS Middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins if isinstance(settings.cors_origins, list) else [settings.cors_origins],
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=settings.cors_allow_credentials,
        allow_methods=settings.cors_allowed_methods,
        allow_headers=settings.cors_allowed_headers,
        max_age=600,
        expose_headers=[
            settings.request_id_header,
            "X-Process-Time-Ms",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
            "Retry-After",
            "X-Cache",
            "Content-Disposition",
        ],
    )

    # 4. Mount System Routers
    app.include_router(health_router)
    app.include_router(auth_router, prefix=settings.api_prefix)
    app.include_router(graph_router, prefix=settings.api_prefix)
    app.include_router(nlp_router, prefix=settings.api_prefix)
    app.include_router(predictions_router, prefix=settings.api_prefix)
    app.include_router(websocket_router)
    app.include_router(rest_ws_router, prefix=settings.api_prefix)
    app.include_router(telemetry_router, prefix=settings.api_prefix)
    app.include_router(export_router, prefix=settings.api_prefix)

    @app.get("/", tags=["Root"], summary="API Service Discovery")
    async def root_service_info():
        """Provide friendly API discovery metadata when visiting backend root '/'."""
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "status": "operational",
            "frontend_dashboard": "http://127.0.0.1:5173/",
            "documentation": {
                "swagger_ui": "/docs",
                "redoc": "/redoc",
                "openapi_json": "/openapi.json",
            },
            "endpoints": {
                "health": "/health",
                "neo4j_health": "/health/neo4j",
                "graph_topology": f"{settings.api_prefix}/graph/topology",
                "graph_metrics": f"{settings.api_prefix}/graph/metrics",
                "gnn_ripple": f"{settings.api_prefix}/predictions/ripple",
                "nlp_ingest": f"{settings.api_prefix}/nlp/ingest",
                "websocket_stream": "/ws/ripple-stream",
            },
        }

    return app


# Module-level instance for ASGI servers (uvicorn src.api.app:app)
app = create_app()
