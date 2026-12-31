"""Detailed allocation service composed from M4.1, M4.2, and M3.5."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.ml.risk_model import RISK_LEVEL_LOW_MAX, RISK_LEVEL_MEDIUM_MAX, assess_campaign_risk
from app.optimization.engine import (
    DEFAULT_SOLVER_TIME_LIMIT_SECONDS,
    OptimizationResult,
    SolveBudget,
    optimize_campaign,
)
from app.schemas.optimization import ConstraintIssue, OptimizationProblemInput

DEFAULT_MAX_SOLVES_PER_ALLOCATION = 100
DEFAULT_TOTAL_TIME_BUDGET_SECONDS = 15.0


class CreatorAllocationBreakdown(BaseModel):
    model_config = ConfigDict(extra="forbid")

    creator_id: str
    profile: dict[str, Any]
    allocated_budget_usd: float
    budget_allocation_percentage: float
    predicted_impressions: float | None = None
    predicted_engagements: float | None = None
    predicted_engagement_rate: float | None = None
    risk_indicators: dict[str, Any]


class AllocationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_creator_count: int
    total_spending_usd: float
    remaining_budget_usd: float
    expected_impressions: float | None = None
    expected_engagements: float | None = None
    expected_engagement_rate: float | None = None


class CreatorAllocationPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_id: str | None = None
    optimization_objective: str
    feasible: bool
    allocation_breakdown: list[CreatorAllocationBreakdown]
    summary: AllocationSummary
    solver_status: str
    objective_value: float | None = None
    campaign_risk_assessment: dict[str, Any] | None = None
    warnings: list[ConstraintIssue]
    is_synthetic: bool
    data_source: str


def _risk_score_ceiling(problem: OptimizationProblemInput) -> float | None:
    limits: list[float] = []
    if problem.constraints.max_risk_score is not None:
        limits.append(problem.constraints.max_risk_score)
    if problem.constraints.max_risk_level == "LOW":
        limits.append(RISK_LEVEL_LOW_MAX)
    elif problem.constraints.max_risk_level == "MEDIUM":
        limits.append(RISK_LEVEL_MEDIUM_MAX)
    return min(limits) if limits else None


def _campaign_risk_input(problem, result: OptimizationResult, creators_by_id):
    creator_predictions = []
    trust_values = []
    relevance_values = []
    for allocation in result.selected_creators:
        creator = creators_by_id[allocation.creator_id]
        if creator.trust_score is not None:
            trust_values.append(creator.trust_score)
        target = problem.constraints.required_categories
        if target:
            category = creator.niche or creator.primary_category
            relevance_values.append(float(category.casefold() in target))
        creator_predictions.append({
            "creator_id": creator.creator_id,
            "expected_impressions": allocation.predicted_impressions,
            "expected_engagements": allocation.predicted_engagements,
            "predicted_engagement_rate": allocation.predicted_engagement_rate,
            "fee_usd": allocation.allocation_usd,
            "was_clipped": bool(allocation.was_clipped),
        })
    count = len(result.selected_creators)
    context = {
        "budget_usd": problem.constraints.total_budget_usd,
        "total_estimated_creator_fees_usd": result.total_allocated_budget_usd,
        "fee_to_budget_ratio": result.total_allocated_budget_usd / problem.constraints.total_budget_usd,
        "mean_trust_score": sum(trust_values) / len(trust_values) if trust_values else None,
        "audience_relevance_score": sum(relevance_values) / len(relevance_values) if relevance_values else None,
    }
    return {
        "campaign_id": problem.campaign_id,
        "is_synthetic": problem.is_synthetic,
        "creator_count": count,
        "predicted_creator_count": sum(x.predicted_engagement_rate is not None for x in result.selected_creators),
        "impressions_creator_count": sum(x.predicted_impressions is not None for x in result.selected_creators),
        "expected_impressions": result.predicted_impressions,
        "expected_engagements": result.predicted_engagements,
        "expected_engagement_rate": result.predicted_engagement_rate,
        "campaign_context": context,
        "creator_predictions": creator_predictions,
    }


def allocate_campaign(
    problem: OptimizationProblemInput,
    *,
    bundle: Mapping[str, Any] | None = None,
    attach_ml_predictions: bool = True,
    time_limit_seconds: float = DEFAULT_SOLVER_TIME_LIMIT_SECONDS,
    solve_budget: SolveBudget | None = None,
) -> CreatorAllocationPlan:
    """Return a detailed, risk-gated allocation plan using the M4.2 engine."""
    creators_by_id = {creator.creator_id: creator for creator in problem.candidates}
    active_budget = (
        solve_budget
        if solve_budget is not None
        else SolveBudget(
            max_solves=DEFAULT_MAX_SOLVES_PER_ALLOCATION,
            total_time_seconds=DEFAULT_TOTAL_TIME_BUDGET_SECONDS,
        )
    )
    risk_assessment = None
    excluded_rosters: list[frozenset[str]] = []
    risk_rejected = False
    warnings: list[ConstraintIssue] = []
    result = None
    for _ in range(100):
        if not active_budget.can_solve():
            if result is not None:
                result = result.model_copy(update={"solver_status": "SOLVE_BUDGET_EXHAUSTED"})
            else:
                result = OptimizationResult(
                    selected_creators=[],
                    total_allocated_budget_usd=0.0,
                    remaining_budget_usd=problem.constraints.total_budget_usd,
                    solver_status="SOLVE_BUDGET_EXHAUSTED",
                    warnings=[],
                    is_synthetic=problem.is_synthetic,
                    data_source=problem.data_source,
                )
            break
        result = optimize_campaign(
            problem,
            bundle=bundle,
            attach_ml_predictions=attach_ml_predictions,
            excluded_rosters=excluded_rosters,
            time_limit_seconds=time_limit_seconds,
            solve_budget=active_budget,
        )
        if result.solver_status not in {"OPTIMAL", "FEASIBLE"}:
            break
        try:
            risk_assessment = assess_campaign_risk(
                _campaign_risk_input(problem, result, creators_by_id),
                risk_ceiling=_risk_score_ceiling(problem),
            )
            if risk_assessment.get("exceeds_risk_ceiling") is True:
                warnings.append(ConstraintIssue(
                    code="ROSTER_REJECTED_RISK", severity="warning",
                    field="constraints.max_risk_score",
                    message=(
                        f"M3.5 campaign risk score {risk_assessment['overall_risk_score']:.3f} "
                        f"exceeds the configured ceiling {risk_assessment['risk_ceiling']:.3f}."
                    ),
                ))
                risk_rejected = True
                excluded_rosters.append(frozenset(
                    creator.creator_id for creator in result.selected_creators
                ))
                continue
        except Exception as exc:
            failure = ConstraintIssue(
                code="CAMPAIGN_RISK_ASSESSMENT_FAILED", severity="warning",
                field="campaign_risk_assessment",
                message=f"M3.5 campaign risk assessment failed safely: {type(exc).__name__}.",
            )
            if _risk_score_ceiling(problem) is not None:
                warnings = list(result.warnings) + [failure]
                result = result.model_copy(update={"solver_status": "RISK_ASSESSMENT_ERROR"})
                break
            warnings = list(result.warnings) + [failure]
        break
    else:
        result = result.model_copy(update={"solver_status": "RISK_REJECTED"})

    if result is None:
        raise RuntimeError("M4.2 optimization engine did not return a result.")
    warnings = list(result.warnings) + warnings
    feasible = result.solver_status in {"OPTIMAL", "FEASIBLE"}
    if result.solver_status == "SOLVE_BUDGET_EXHAUSTED":
        warnings.append(ConstraintIssue(
            code="SOLVE_BUDGET_EXHAUSTED", severity="error",
            field="solver_status",
            message="Optimization solve budget or time limit was reached before completing the search.",
        ))
    elif risk_rejected and not feasible:
        warnings.append(ConstraintIssue(
            code="RISK_INFEASIBLE_ROSTERS_EXHAUSTED", severity="error",
            field="constraints.max_risk_score",
            message="No risk-compliant roster was found among the feasible M4.2 roster combinations.",
        ))

    breakdown = []
    if feasible:
        for allocation in result.selected_creators:
            creator = creators_by_id[allocation.creator_id]
            breakdown.append(CreatorAllocationBreakdown(
                creator_id=creator.creator_id,
                profile={
                    "platform": creator.platform,
                    "primary_category": creator.primary_category,
                    "niche": creator.niche,
                    "tier": creator.tier,
                    "country_code": creator.country_code,
                    "primary_language": creator.primary_language,
                    "deliverables_count": creator.deliverables_count,
                },
                allocated_budget_usd=allocation.allocation_usd,
                budget_allocation_percentage=round(
                    allocation.allocation_usd / problem.constraints.total_budget_usd * 100, 4
                ),
                predicted_impressions=allocation.predicted_impressions,
                predicted_engagements=allocation.predicted_engagements,
                predicted_engagement_rate=allocation.predicted_engagement_rate,
                risk_indicators={
                    "trust_score": creator.trust_score,
                    "brand_safety_score": creator.brand_safety_score,
                    "audience_authenticity_score": creator.audience_authenticity_score,
                    "engagement_volatility": creator.engagement_volatility,
                    "suspicious_spike_flag": creator.suspicious_spike_flag,
                },
            ))

    spend = result.total_allocated_budget_usd if feasible else 0.0
    summary = AllocationSummary(
        selected_creator_count=len(breakdown),
        total_spending_usd=spend,
        remaining_budget_usd=round(problem.constraints.total_budget_usd - spend, 2),
        expected_impressions=result.predicted_impressions if feasible else None,
        expected_engagements=result.predicted_engagements if feasible else None,
        expected_engagement_rate=result.predicted_engagement_rate if feasible else None,
    )
    if not feasible and result.solver_status == "INFEASIBLE" and not risk_rejected:
        warnings.append(ConstraintIssue(
            code="INSUFFICIENT_ELIGIBLE_CREATORS", severity="error", field="candidates",
            message="No feasible roster meets creator eligibility, roster, and budget requirements. Review M4.1 validation warnings and constraints.",
        ))
    return CreatorAllocationPlan(
        campaign_id=problem.campaign_id,
        optimization_objective=problem.optimization_objective,
        feasible=feasible,
        allocation_breakdown=breakdown,
        summary=summary,
        solver_status=("RISK_REJECTED" if risk_rejected and not feasible else result.solver_status),
        objective_value=result.objective_value if feasible else None,
        campaign_risk_assessment=risk_assessment,
        warnings=warnings,
        is_synthetic=problem.is_synthetic,
        data_source=problem.data_source,
    )
