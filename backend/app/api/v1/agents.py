"""Thin HTTP adapter exposing the existing M5 LangGraph campaign analysis workflow."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import time

from fastapi import APIRouter, Depends, Request
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.v1.auth_deps import compute_rate_limit, get_current_principal
from app.agents.workflow import (
    CampaignAnalysisRequest,
    CampaignAnalysisState,
    CampaignExplanationRequest,
    CampaignExplanationResponse,
    execute_campaign_analysis_workflow,
    explain_campaign_results,
)
from app.core.errors import BadRequestError, ServiceUnavailableError
from app.ml.creator_history import (
    enrich_optimization_problem,
    get_optional_db,
    resolve_campaign_start,
    safe_enrich_creator_inputs,
)
from app.ml.creator_model import use_model_path

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/agents",
    tags=["agents"],
    dependencies=[Depends(get_current_principal)],
)


def _log_api_failure(
    *,
    endpoint: str,
    error_type: str,
    error_category: str,
    duration_ms: float,
    request_id: str | None,
) -> None:
    """Emit safe structured failure metadata without tracebacks, paths, or payloads."""
    payload = {
        "event": "agent_endpoint_failed",
        "endpoint": endpoint,
        "error_category": error_category,
        "error_type": error_type,
        "duration_ms": duration_ms,
    }
    if request_id:
        payload["request_id"] = request_id
    logger.error(json.dumps(payload, sort_keys=True, separators=(",", ":")))


@router.post(
    "/analyze",
    response_model=CampaignAnalysisState,
    dependencies=[Depends(compute_rate_limit("agent_analyze"))],
    summary="Run the M5 LangGraph campaign analysis workflow",
    description=(
        "Executes validation, M3.4 campaign prediction, M3.5 risk assessment, "
        "M4.3 budget allocation, and grounded recommendation generation."
    ),
)
def analyze_campaign(
    payload: CampaignAnalysisRequest,
    request: Request,
    db: Session | None = Depends(get_optional_db),
) -> CampaignAnalysisState:
    """Invoke the existing synchronous LangGraph workflow using configured model path."""
    configured = getattr(request.app.state, "ml_model_path", None)
    model_path = Path(configured) if configured is not None else None
    request_id = getattr(request.state, "request_id", None)
    started = time.monotonic()
    try:
        campaign = payload.prediction_request.campaign
        target_start = resolve_campaign_start(
            db,
            explicit_start=campaign.start_date,
            campaign_id=campaign.campaign_id,
        )
        enriched_creators = safe_enrich_creator_inputs(
            db,
            [creator.model_dump(mode="python", exclude_none=True) for creator in payload.prediction_request.creators],
            target_start=target_start,
            target_campaign_id=campaign.campaign_id,
        )
        creator_input_type = type(payload.prediction_request.creators[0])
        creator_input_fields = creator_input_type.model_fields
        prediction_request = payload.prediction_request.model_copy(update={
            "creators": [
                # Shared enrichment also returns optimizer-only fields; project its
                # derived values onto this endpoint's strict prediction schema.
                creator_input_type.model_validate({
                    key: value for key, value in item.items() if key in creator_input_fields
                })
                for item in enriched_creators
            ]
        })
        optimization_problem = enrich_optimization_problem(db, payload.optimization_problem)
        enriched_payload = payload.model_copy(update={
            "prediction_request": prediction_request,
            "optimization_problem": optimization_problem,
        })
        with use_model_path(model_path):
            return execute_campaign_analysis_workflow(enriched_payload, request_id=request_id)
    except ValidationError as exc:
        _log_api_failure(
            endpoint="/agents/analyze",
            error_type=type(exc).__name__,
            error_category="validation",
            duration_ms=round((time.monotonic() - started) * 1000.0, 3),
            request_id=request_id,
        )
        raise BadRequestError("Campaign analysis request is invalid.") from exc
    except ValueError as exc:
        _log_api_failure(
            endpoint="/agents/analyze",
            error_type=type(exc).__name__,
            error_category="validation",
            duration_ms=round((time.monotonic() - started) * 1000.0, 3),
            request_id=request_id,
        )
        raise BadRequestError(str(exc)) from exc
    except Exception as exc:
        _log_api_failure(
            endpoint="/agents/analyze",
            error_type=type(exc).__name__,
            error_category="workflow_unavailable",
            duration_ms=round((time.monotonic() - started) * 1000.0, 3),
            request_id=request_id,
        )
        raise ServiceUnavailableError(
            "The campaign analysis workflow could not complete this request.",
            code="AGENT_WORKFLOW_UNAVAILABLE",
        ) from exc


@router.post(
    "/explain",
    response_model=CampaignExplanationResponse,
    dependencies=[Depends(compute_rate_limit("agent_explain"))],
    summary="Generate grounded explanations from pre-computed M3/M4 outputs",
    description=(
        "Builds an immutable Evidence Ledger and grounded explanation from already-computed "
        "prediction, risk, and allocation results without rerunning M3 or M4."
    ),
)
def explain_campaign(
    payload: CampaignExplanationRequest,
    request: Request,
) -> CampaignExplanationResponse:
    """Invoke the decoupled M5-B explanation flow without executing M3/M4."""
    configured = getattr(request.app.state, "ml_model_path", None)
    model_path = Path(configured) if configured is not None else None
    request_id = getattr(request.state, "request_id", None)
    started = time.monotonic()
    try:
        with use_model_path(model_path):
            return explain_campaign_results(payload, request_id=request_id)
    except ValidationError as exc:
        _log_api_failure(
            endpoint="/agents/explain",
            error_type=type(exc).__name__,
            error_category="validation",
            duration_ms=round((time.monotonic() - started) * 1000.0, 3),
            request_id=request_id,
        )
        raise BadRequestError("Campaign explanation request is invalid.") from exc
    except ValueError as exc:
        _log_api_failure(
            endpoint="/agents/explain",
            error_type=type(exc).__name__,
            error_category="validation",
            duration_ms=round((time.monotonic() - started) * 1000.0, 3),
            request_id=request_id,
        )
        raise BadRequestError(str(exc)) from exc
    except Exception as exc:
        _log_api_failure(
            endpoint="/agents/explain",
            error_type=type(exc).__name__,
            error_category="explain_unavailable",
            duration_ms=round((time.monotonic() - started) * 1000.0, 3),
            request_id=request_id,
        )
        raise ServiceUnavailableError(
            "The campaign explanation service could not complete this request.",
            code="AGENT_EXPLAIN_UNAVAILABLE",
        ) from exc
