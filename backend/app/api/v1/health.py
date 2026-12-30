"""Health check endpoint."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request

from app.core.config import Settings
from app.schemas.health import HealthChecks, HealthResponse

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service health check",
    description="Returns structured service status, version, environment, and uptime metadata.",
)
async def get_health(request: Request) -> HealthResponse:
    """Return structured health information without exposing secrets or internals."""
    settings: Settings = request.app.state.settings
    started_at: float = request.app.state.started_at
    uptime_seconds = round(max(0.0, time.monotonic() - started_at), 3)

    return HealthResponse(
        status="ok",
        service=settings.service_name,
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
        uptime_seconds=uptime_seconds,
        checks=HealthChecks(api="ok"),
    )
