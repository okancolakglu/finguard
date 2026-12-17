"""Application factory. Run with: uvicorn app.main:create_app --factory"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import metrics, openapi
from app.api.errors import register_exception_handlers
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.resources import AppResources
from app.core.startup_checks import ensure_safe_to_start
from app.middleware.body_limit import BodySizeLimitMiddleware
from app.middleware.metrics import MetricsMiddleware
from app.middleware.rate_limit_headers import RateLimitHeadersMiddleware
from app.middleware.request_context import RequestContextMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.middleware.trusted_proxy import TrustedProxyMiddleware

# Response headers a browser client may read (CORS).
_EXPOSED_HEADERS = [
    "X-Request-ID",
    "Retry-After",
    "Idempotent-Replayed",
    "X-RateLimit-Limit",
    "X-RateLimit-Remaining",
    "X-RateLimit-Reset",
]
_ALLOWED_HEADERS = [
    "Authorization",
    "Content-Type",
    "Idempotency-Key",
    "X-Client-Location",
    "X-Device-Id",
    "X-Request-ID",
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    resources = AppResources.build(settings)
    app.state.resources = resources
    try:
        yield
    finally:
        await resources.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    ensure_safe_to_start(settings)
    configure_logging(level=settings.log_level, json_output=settings.log_json)

    docs_enabled = not settings.is_production
    app = FastAPI(
        title=settings.app_name,
        version=openapi.API_VERSION,
        description=openapi.DESCRIPTION,
        openapi_tags=openapi.TAGS,
        lifespan=lifespan,
        debug=settings.debug,
        docs_url="/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.settings = settings

    register_exception_handlers(app)
    _add_middleware(app, settings)
    app.include_router(api_router)
    app.include_router(metrics.router)
    return app


def _add_middleware(app: FastAPI, settings: Settings) -> None:
    """Added innermost first; the last one added runs first on every request."""
    app.add_middleware(RateLimitHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=_ALLOWED_HEADERS,
        expose_headers=_EXPOSED_HEADERS,
        allow_credentials=False,  # bearer tokens, no cookies
        max_age=600,
    )
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_body_bytes)
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.is_production)
    app.add_middleware(TrustedProxyMiddleware, trusted=settings.trusted_proxy_networks)
    app.add_middleware(MetricsMiddleware)
    app.add_middleware(RequestContextMiddleware)
