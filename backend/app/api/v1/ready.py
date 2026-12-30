"""Database readiness endpoint."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from app.core.config import Settings
from app.db.session import check_database_connection
from app.schemas.health import ReadinessChecks, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ReadinessResponse,
            "description": "Database dependency is unavailable or not configured.",
        }
    },
    summary="Service readiness check",
    description=(
        "Performs a lightweight database connectivity check without exposing "
        "credentials, SQL internals, or connection strings."
    ),
)
def get_readiness(request: Request) -> ReadinessResponse | JSONResponse:
    """Verify PostgreSQL connectivity for readiness probes.

    Declared synchronously so FastAPI executes the blocking DB probe in its
    worker threadpool rather than blocking the event loop.
    """
    settings: Settings = request.app.state.settings
    uses_default_db: bool = getattr(request.app.state, "uses_default_db", False)
    override_settings = None if uses_default_db else settings
    is_ready, db_status = check_database_connection(settings=override_settings)

    payload = ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        service=settings.service_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
        checks=ReadinessChecks(database=db_status),
    )
    if not is_ready:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(mode="json"),
        )
    return payload
