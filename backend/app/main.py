"""FastAPI application factory and ASGI entry point for SpendWise-AI."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.session import dispose_engine

logger = logging.getLogger(__name__)


def _build_lifespan(settings: Settings, *, uses_default_db: bool):
    """Create a FastAPI lifespan handler bound to the provided settings."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.started_at = time.monotonic()
        logger.info("Starting %s (%s)", settings.service_name, settings.safe_summary())
        yield
        if uses_default_db:
            dispose_engine()
        logger.info("Shutting down %s", settings.service_name)

    return lifespan


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the SpendWise-AI FastAPI application instance."""
    uses_default_db = settings is None
    resolved_settings = settings if settings is not None else get_settings()
    configure_logging(resolved_settings.log_level)

    docs_enabled = not resolved_settings.is_production
    application = FastAPI(
        title=f"{resolved_settings.app_name} API",
        version=resolved_settings.app_version,
        description="Backend foundation API for SpendWise-AI creator investment intelligence.",
        debug=resolved_settings.app_debug,
        docs_url=f"{resolved_settings.api_v1_prefix}/docs" if docs_enabled else None,
        redoc_url=f"{resolved_settings.api_v1_prefix}/redoc" if docs_enabled else None,
        openapi_url=f"{resolved_settings.api_v1_prefix}/openapi.json" if docs_enabled else None,
        lifespan=_build_lifespan(resolved_settings, uses_default_db=uses_default_db),
    )

    # Store configuration and initial monotonic timestamp for direct/non-lifespan callers.
    application.state.settings = resolved_settings
    application.state.uses_default_db = uses_default_db
    application.state.started_at = time.monotonic()

    # Configure CORS safely (never combine wildcard origin with credentials,
    # and enforce non-wildcard origins in production even if validation is bypassed).
    if resolved_settings.cors_origins:
        if resolved_settings.is_production and "*" in resolved_settings.cors_origins:
            raise ValueError("Wildcard CORS_ORIGINS '*' is not allowed in production.")
        allow_credentials = "*" not in resolved_settings.cors_origins
        application.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origins,
            allow_credentials=allow_credentials,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["*"],
        )

    # Registered last so it runs outermost among user middleware.
    application.add_middleware(RequestContextMiddleware)

    register_exception_handlers(application)
    application.include_router(api_v1_router, prefix=resolved_settings.api_v1_prefix)

    return application


app = create_app()
