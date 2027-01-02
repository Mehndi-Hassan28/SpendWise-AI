"""M4.6 optimization, scenario, and comparison endpoints."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.v1.auth_deps import compute_rate_limit, get_current_principal
from app.api.v1.ml import _load_model_bundle_safely
from app.core.errors import AppError, ServiceUnavailableError
from app.ml.creator_history import enrich_optimization_problem, get_optional_db
from app.optimization.allocation_service import allocate_campaign
from app.optimization.comparison_service import compare_alternative_scenarios
from app.optimization.scenario_service import generate_alternative_scenarios
from app.schemas.optimization_api import (
    AlternativeScenarioApiResponse,
    BudgetOptimizationApiResponse,
    BudgetOptimizationRequest,
    ScenarioComparisonApiResponse,
    ScenarioComparisonRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/optimization",
    tags=["optimization"],
    dependencies=[Depends(get_current_principal)],
)
_MODEL_REQUIRED_OBJECTIVES = {"maximize_expected_engagements", "maximize_engagement_rate"}
_SOLVER_FAILURE_STATUSES = {"SOLVER_ERROR", "UNKNOWN", "MODEL_INVALID", "RISK_ASSESSMENT_ERROR"}


def _warnings_as_details(plan) -> list[dict]:
    return [item.model_dump(mode="json") for item in plan.warnings]


@router.post(
    "/allocate",
    response_model=BudgetOptimizationApiResponse,
    dependencies=[Depends(compute_rate_limit("opt_allocate"))],
    summary="Optimize creator selection and campaign budget allocation",
    description=(
        "Runs the M4.3 risk-gated OR-Tools CP-SAT allocation service. "
        "Note: the objective maximizes binary creator selection based on predicted "
        "outcomes, not continuous spend utilization; surplus budget may remain unallocated "
        "when selected creators' minimum fees are below total_budget_usd."
    ),
)
def optimize_allocation(
    payload: BudgetOptimizationRequest,
    request: Request,
    db: Session | None = Depends(get_optional_db),
) -> BudgetOptimizationApiResponse:
    """Run the M4.3 risk-gated allocation service for one campaign problem."""
    problem = enrich_optimization_problem(db, payload.problem)
    bundle = None
    if problem.optimization_objective in _MODEL_REQUIRED_OBJECTIVES:
        bundle = _load_model_bundle_safely(request)
    try:
        result = allocate_campaign(
            problem, bundle=bundle, attach_ml_predictions=False
        )
    except Exception as exc:
        logger.exception("Allocation service failed safely type=%s", type(exc).__name__)
        raise ServiceUnavailableError(
            "The allocation service could not complete this request.",
            code="OPTIMIZATION_SERVICE_UNAVAILABLE",
        ) from exc

    if result.solver_status in _SOLVER_FAILURE_STATUSES:
        raise ServiceUnavailableError(
            "The optimization solver or risk service is unavailable.",
            code="OPTIMIZATION_SOLVER_UNAVAILABLE",
        )
    if not result.feasible:
        raise AppError(
            "No feasible allocation satisfies the submitted campaign constraints.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="OPTIMIZATION_INFEASIBLE",
            details=[
                {
                    "is_synthetic": result.is_synthetic,
                    "data_source": result.data_source,
                    "solver_status": result.solver_status,
                },
                *_warnings_as_details(result),
            ],
        )
    return BudgetOptimizationApiResponse(result=result)


@router.post(
    "/scenarios",
    response_model=AlternativeScenarioApiResponse,
    dependencies=[Depends(compute_rate_limit("opt_scenarios"))],
    summary="Generate alternative creator allocation scenarios",
)
def generate_scenarios(
    payload: BudgetOptimizationRequest,
    request: Request,
    db: Session | None = Depends(get_optional_db),
) -> AlternativeScenarioApiResponse:
    """Generate M4.4 alternatives while loading the shared prediction model once."""
    try:
        bundle = _load_model_bundle_safely(request)
    except ServiceUnavailableError:
        raise
    try:
        result = generate_alternative_scenarios(
            enrich_optimization_problem(db, payload.problem),
            bundle=bundle,
            attach_ml_predictions=False,
        )
    except Exception as exc:
        logger.exception("Scenario service failed safely type=%s", type(exc).__name__)
        raise ServiceUnavailableError(
            "The scenario generation service could not complete this request.",
            code="SCENARIO_SERVICE_UNAVAILABLE",
        ) from exc
    return AlternativeScenarioApiResponse(result=result)


@router.post(
    "/compare",
    response_model=ScenarioComparisonApiResponse,
    dependencies=[Depends(compute_rate_limit("opt_compare"))],
    summary="Compare generated allocation scenarios",
)
def compare_scenarios(
    payload: ScenarioComparisonRequest,
) -> ScenarioComparisonApiResponse:
    """Compare an M4.4 scenario set with the M4.5 service."""
    try:
        result = compare_alternative_scenarios(payload.scenarios)
    except Exception as exc:
        logger.exception("Scenario comparison failed safely type=%s", type(exc).__name__)
        raise ServiceUnavailableError(
            "The scenario comparison service could not complete this request.",
            code="SCENARIO_COMPARISON_UNAVAILABLE",
        ) from exc
    return ScenarioComparisonApiResponse(result=result)
