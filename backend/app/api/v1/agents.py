"""Thin HTTP adapter exposing the existing M5 LangGraph campaign analysis workflow."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, Request

from app.api.v1.auth_deps import compute_rate_limit, get_current_principal
from app.agents.workflow import (
    CampaignAnalysisRequest,
    CampaignAnalysisState,
    execute_campaign_analysis_workflow,
)
from app.core.errors import BadRequestError, ServiceUnavailableError
from app.ml.creator_model import use_model_path

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/agents",
    tags=["agents"],
    dependencies=[Depends(get_current_principal)],
)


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
) -> CampaignAnalysisState:
    """Invoke the existing synchronous LangGraph workflow using configured model path."""
    configured = getattr(request.app.state, "ml_model_path", None)
    model_path = Path(configured) if configured is not None else None
    try:
        with use_model_path(model_path):
            return execute_campaign_analysis_workflow(payload)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc
    except Exception as exc:
        logger.exception("LangGraph workflow failed safely type=%s", type(exc).__name__)
        raise ServiceUnavailableError(
            "The campaign analysis workflow could not complete this request.",
            code="AGENT_WORKFLOW_UNAVAILABLE",
        ) from exc
