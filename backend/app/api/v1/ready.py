"""Service readiness endpoint (database + required ML artifact)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from app.core.config import Settings
from app.db.session import check_database_connection
from app.ml.creator_model import (
    DEFAULT_MODEL_PATH,
    ModelArtifactCompatibilityError,
    load_creator_model,
    model_artifact_cache_key,
)
from app.schemas.health import MLModelStatus, ReadinessChecks, ReadinessResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


def check_ml_artifact_readiness(request: Request) -> tuple[bool, MLModelStatus]:
    """Verify the required M3.3 ML model artifact exists and is loadable without leaking paths."""
    configured = getattr(request.app.state, "ml_model_path", None)
    model_path = Path(configured) if configured is not None else DEFAULT_MODEL_PATH
    try:
        stat = model_path.stat()
    except FileNotFoundError:
        logger.warning("Readiness check: ML model artifact missing.")
        return False, "missing"
    except OSError as exc:
        logger.warning("Readiness check: ML model artifact inaccessible type=%s", type(exc).__name__)
        return False, "unavailable"

    try:
        cache_key = model_artifact_cache_key(model_path)
    except OSError as exc:
        logger.warning("Readiness check: ML model metadata inaccessible type=%s", type(exc).__name__)
        return False, "unavailable"
    cached = getattr(request.app.state, "_ml_bundle_cache", None)
    if cached is not None and cached[0] == cache_key:
        return True, "ok"

    try:
        bundle = load_creator_model(model_path)
    except FileNotFoundError:
        return False, "missing"
    except ModelArtifactCompatibilityError as exc:
        logger.warning("Readiness check: ML model artifact incompatible type=%s", type(exc).__name__)
        return False, "incompatible"
    except Exception as exc:
        logger.warning("Readiness check: ML model artifact invalid type=%s", type(exc).__name__)
        return False, "invalid"

    request.app.state._ml_bundle_cache = (cache_key, bundle)
    return True, "ok"


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ReadinessResponse,
            "description": "Database or required ML model dependency is unavailable.",
        }
    },
    summary="Service readiness check",
    description=(
        "Performs lightweight database connectivity and ML artifact availability checks "
        "without exposing credentials, file paths, SQL internals, or connection strings."
    ),
)
def get_readiness(request: Request) -> ReadinessResponse | JSONResponse:
    """Verify PostgreSQL connectivity and ML artifact availability for readiness probes.

    Declared synchronously so FastAPI executes blocking checks in its worker
    threadpool rather than blocking the event loop.
    """
    settings: Settings = request.app.state.settings
    uses_default_db: bool = getattr(request.app.state, "uses_default_db", False)
    override_settings = None if uses_default_db else settings
    db_ready, db_status = check_database_connection(settings=override_settings)
    ml_ready, ml_status = check_ml_artifact_readiness(request)
    is_ready = db_ready and ml_ready

    payload = ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        service=settings.service_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
        checks=ReadinessChecks(database=db_status, ml_model=ml_status),
    )
    if not is_ready:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(mode="json"),
        )
    return payload
