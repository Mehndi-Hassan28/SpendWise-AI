"""Thin HTTP adapter exposing the existing M5 LangGraph campaign analysis workflow."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from app.api.v1.auth_deps import compute_rate_limit, get_current_principal
from app.agents.workflow import (
    CampaignAnalysisRequest,
    CampaignAnalysisState,
    execute_campaign_analysis_workflow,
)
from app.core.errors import BadRequestError, ServiceUnavailableError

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
def analyze_campaign(payload: CampaignAnalysisRequest) -> CampaignAnalysisState:
    """Invoke the existing synchronous LangGraph workflow without altering its logic."""
    try:
        return execute_campaign_analysis_workflow(payload)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc
    except Exception as exc:
        logger.exception("LangGraph workflow failed safely type=%s", type(exc).__name__)
        raise ServiceUnavailableError(
            "The campaign analysis workflow could not complete this request.",
            code="AGENT_WORKFLOW_UNAVAILABLE",
        ) from exc
