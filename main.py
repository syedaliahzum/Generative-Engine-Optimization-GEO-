"""
Main FastAPI application for MetricAI.

Production-grade API with comprehensive middleware, error handling, and monitoring.
Implements all security best practices and performance optimizations.
"""

from contextlib import asynccontextmanager
from typing import Dict, Any

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from prometheus_fastapi_instrumentator import Instrumentator

from api.routers import auth, products, prompts, tracking, comparison, optimization, competitors, tracking_direct, public
from api.database import init_database, check_database_connection, dispose_database
from api.middleware.security import SecurityHeadersMiddleware
from api.middleware.rate_limiter import RateLimitMiddleware
from api.middleware.cdn_auth import CDNAuthMiddleware
from api.core.exceptions import (
    MetricAIException,
    NotFoundError,
    ValidationError,
    PermissionDeniedError,
    AuthenticationError,
    RateLimitError,
    AIServiceError
)
from api.core.cache import CacheService
from shared.config import settings

import logging
import time
import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s' if settings.LOG_FORMAT == "text" else None
)
logger = logging.getLogger(__name__)

# Initialize Sentry if configured
if settings.SENTRY_DSN:
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.SENTRY_ENVIRONMENT or settings.ENVIRONMENT,
        integrations=[
            FastApiIntegration(transaction_style="endpoint"),
            SqlalchemyIntegration()
        ],
        traces_sample_rate=0.1 if settings.is_production else 1.0,
        profiles_sample_rate=0.1 if settings.is_production else 1.0,
        attach_stacktrace=True,
        send_default_pii=False  # Don't send personally identifiable information
    )
    logger.info("Sentry error tracking initialized")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager.

    Handles startup and shutdown tasks.
    """
    # Startup
    logger.info(f"Starting MetricAI API - Environment: {settings.ENVIRONMENT}")

    # Check database connection
    if not await check_database_connection():
        logger.error("Failed to connect to database")
        raise RuntimeError("Database connection failed")

    # Initialize database tables
    await init_database()

    # Initialize cache
    cache_manager = CacheService()
    # await cache_manager.clear_pattern("*:expired:*")  # Clear expired cache entries

    logger.info("MetricAI API started successfully")

    yield

    # Shutdown
    logger.info("Shutting down MetricAI API...")

    # Dispose database connections
    dispose_database()

    logger.info("MetricAI API shutdown complete")


# Create FastAPI application
app = FastAPI(
    title="MetricAI API",
    description="Production-grade API for AI platform brand visibility tracking",
    version="1.0.0",
    docs_url="/api/docs",  # Always enabled for testing and development
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan
)

# ============================================================================
# Middleware Configuration (Order matters!)
# ============================================================================

# 1. CDN Authentication (must be first for security)
app.add_middleware(CDNAuthMiddleware)

# 2. Trusted Host middleware (security)
if settings.is_production:
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.ALLOWED_HOSTS
    )

# 3. CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:[0-9]+)?",  # Allow localhost/127.0.0.1 with any port
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Total-Count", "X-Page", "X-Per-Page"]
)

# 4. GZip compression
app.add_middleware(GZipMiddleware, minimum_size=1000)

# 5. Security headers
app.add_middleware(SecurityHeadersMiddleware)

# 6. Rate limiting
if settings.RATE_LIMIT_ENABLED:
    app.add_middleware(RateLimitMiddleware)

# 7. Request ID middleware
@app.middleware("http")
async def add_request_id(request: Request, call_next):
    """Add unique request ID for tracing."""
    import uuid
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id

    # Add to response headers
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response

# 8. Timing middleware
@app.middleware("http")
async def add_process_time(request: Request, call_next):
    """Add request processing time to headers."""
    start_time = time.perf_counter()

    response = await call_next(request)

    process_time = time.perf_counter() - start_time
    response.headers["X-Process-Time"] = f"{process_time:.3f}"

    # Log slow requests
    if process_time > 1.0:
        logger.warning(
            f"Slow request: {request.method} {request.url.path} took {process_time:.2f}s"
        )

    return response

# ============================================================================
# Exception Handlers
# ============================================================================

@app.exception_handler(MetricAIException)
async def handle_api_exception(request: Request, exc: MetricAIException):
    """Handle custom API exceptions."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": exc.error_code,
            "message": exc.message,
            "details": exc.details,
            "request_id": getattr(request.state, "request_id", None)
        }
    )

@app.exception_handler(StarletteHTTPException)
async def handle_http_exception(request: Request, exc: StarletteHTTPException):
    """Handle Starlette HTTP exceptions."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": f"HTTP_{exc.status_code}",
            "message": exc.detail,
            "request_id": getattr(request.state, "request_id", None)
        }
    )

@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError):
    """Handle request validation errors."""
    # Convert error details to JSON-serializable format
    errors = []
    for error in exc.errors():
        error_dict = {
            "loc": error.get("loc", []),
            "msg": str(error.get("msg", "")),
            "type": error.get("type", "")
        }
        # Convert any non-serializable context values to strings
        if "ctx" in error:
            error_dict["ctx"] = {k: str(v) for k, v in error["ctx"].items()}
        errors.append(error_dict)

    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": "VALIDATION_ERROR",
            "message": "Request validation failed",
            "details": errors,
            "request_id": getattr(request.state, "request_id", None)
        }
    )

@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception):
    """Handle unexpected errors."""
    logger.error(f"Unexpected error: {str(exc)}", exc_info=True)

    # Send to Sentry if configured
    if settings.SENTRY_DSN:
        sentry_sdk.capture_exception(exc)

    # Don't expose internal errors in production
    if settings.is_production:
        message = "An unexpected error occurred"
    else:
        message = str(exc)

    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "INTERNAL_SERVER_ERROR",
            "message": message,
            "request_id": getattr(request.state, "request_id", None)
        }
    )

# ============================================================================
# Routes
# ============================================================================

# Include routers
app.include_router(public.router, prefix=f"{settings.API_PREFIX}/v1")  # Public endpoints (no auth required)
app.include_router(auth.router, prefix=f"{settings.API_PREFIX}/v1")
app.include_router(products.router, prefix=f"{settings.API_PREFIX}/v1")
app.include_router(prompts.router, prefix=f"{settings.API_PREFIX}/v1")
app.include_router(tracking.router, prefix=f"{settings.API_PREFIX}/v1")
app.include_router(tracking_direct.router, prefix=f"{settings.API_PREFIX}/v1/tracking")
app.include_router(comparison.router, prefix=f"{settings.API_PREFIX}/v1")
app.include_router(optimization.router, prefix=f"{settings.API_PREFIX}/v1")
app.include_router(competitors.router, prefix=f"{settings.API_PREFIX}/v1")

# ============================================================================
# Health Check & Status Endpoints
# ============================================================================

@app.get("/health", tags=["Health"])
async def health_check():
    """
    Health check endpoint.

    Returns basic health status.
    """
    return {
        "status": "healthy",
        "service": "MetricAI API",
        "environment": settings.ENVIRONMENT
    }

@app.get("/api/v1/status", tags=["Health"])
async def detailed_status():
    """
    Detailed status endpoint.

    Returns comprehensive service status.
    """
    # Check database
    db_status = "healthy" if await check_database_connection() else "unhealthy"

    # Check cache
    cache_manager = CacheService()
    try:
        await cache_manager.set("health_check", "ok", ttl=1)
        cache_status = "healthy"
    except:
        cache_status = "unhealthy"

    # Check Celery (if we have access to it)
    celery_status = "unknown"  # Would need to import celery app to check

    return {
        "status": "healthy" if db_status == "healthy" and cache_status == "healthy" else "degraded",
        "service": "MetricAI API",
        "version": "1.0.0",
        "environment": settings.ENVIRONMENT,
        "components": {
            "database": db_status,
            "cache": cache_status,
            "celery": celery_status
        }
    }

@app.get("/api/v1/health", tags=["Health"])
async def health_check():
    """Simple health check endpoint."""
    return {"status": "healthy"}

@app.get("/", tags=["Root"])
async def root():
    """
    Root endpoint.

    Redirects to API documentation or returns basic info.
    """
    return {
        "service": "MetricAI API",
        "version": "1.0.0",
        "documentation": f"{settings.API_PREFIX}/docs" if not settings.is_production else None,
        "health": "/health",
        "status": f"{settings.API_PREFIX}/v1/status"
    }

# ============================================================================
# Metrics & Monitoring
# ============================================================================

if settings.PROMETHEUS_ENABLED:
    # Setup Prometheus metrics
    instrumentator = Instrumentator(
        should_group_status_codes=True,
        should_ignore_untemplated=True,
        should_respect_env_var=True,
        should_instrument_requests_inprogress=True,
        excluded_handlers=["/health", "/metrics"],
        env_var_name="ENABLE_METRICS",
        inprogress_name="metricai_inprogress",
        inprogress_labels=True
    )

    instrumentator.instrument(app).expose(app, endpoint="/metrics")

    logger.info("Prometheus metrics enabled at /metrics")

# ============================================================================
# Application Info
# ============================================================================

@app.on_event("startup")
async def log_application_info():
    """Log application configuration on startup."""
    logger.info("=" * 60)
    logger.info("MetricAI API Configuration")
    logger.info("=" * 60)
    logger.info(f"Environment: {settings.ENVIRONMENT}")
    logger.info(f"Debug Mode: {settings.DEBUG}")
    logger.info(f"API Version: v1")
    logger.info(f"Rate Limiting: {'Enabled' if settings.RATE_LIMIT_ENABLED else 'Disabled'}")
    logger.info(f"CORS Origins: {settings.ALLOWED_ORIGINS}")
    logger.info(f"Database Pool Size: {settings.DB_POOL_SIZE}")
    logger.info(f"Redis Cache TTL: {settings.REDIS_CACHE_TTL}s")
    logger.info(f"JWT Token Expiry: {settings.ACCESS_TOKEN_EXPIRE_MINUTES} minutes")
    logger.info(f"Sentry: {'Enabled' if settings.SENTRY_DSN else 'Disabled'}")
    logger.info(f"Prometheus: {'Enabled' if settings.PROMETHEUS_ENABLED else 'Disabled'}")
    logger.info("=" * 60)


# ============================================================================
# Main Entry Point
# ============================================================================

if __name__ == "__main__":
    import uvicorn

    # Development server configuration
    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.is_development,
        log_level=settings.LOG_LEVEL.lower(),
        access_log=True
    )