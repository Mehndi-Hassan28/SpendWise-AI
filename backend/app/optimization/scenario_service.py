"""Alternative allocation scenarios composed from the M4.3 service."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.optimization.allocation_service import (
    AllocationSummary,
    CreatorAllocationBreakdown,
    allocate_campaign,
)
from app.optimization.engine import DEFAULT_SOLVER_TIME_LIMIT_SECONDS, SolveBudget
from app.schemas.optimization import ConstraintIssue, OptimizationObjective, OptimizationProblemInput

DEFAULT_MAX_SOLVES_PER_SCENARIO_SET = 120
DEFAULT_SCENARIO_TIME_BUDGET_SECONDS = 20.0

ScenarioStatus = Literal["AVAILABLE", "DUPLICATE", "INFEASIBLE", "UNAVAILABLE", "ERROR"]


class AllocationScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_name: str
    objective: str
    status: ScenarioStatus
    explanation: str | None = None
    selected_creators: list[CreatorAllocationBreakdown]
    summary: AllocationSummary
    risk_information: dict[str, Any] | None = None
    constraint_validation: dict[str, Any]
    solver_status: str
    objective_value: float | None = None
    warnings: list[ConstraintIssue]


class AlternativeScenarioSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_id: str | None = None
    total_campaign_budget_usd: float
    campaign_constraints: dict[str, Any]
    scenarios: list[AllocationScenario]
    is_synthetic: bool
    data_source: str


_OBJECTIVES: tuple[tuple[str, OptimizationObjective], ...] = (
    ("Maximum expected engagement", "maximize_expected_engagements"),
    ("Maximum expected impressions", "maximize_expected_impressions"),
    ("Maximum engagement rate", "maximize_engagement_rate"),
)


def _empty_summary(problem: OptimizationProblemInput) -> AllocationSummary:
    return AllocationSummary(
        selected_creator_count=0,
        total_spending_usd=0.0,
        remaining_budget_usd=problem.constraints.total_budget_usd,
    )


def _unavailable_scenario(problem, name, objective, explanation, *, status="UNAVAILABLE", warning_code="SCENARIO_UNAVAILABLE"):
    warning = ConstraintIssue(
        code=warning_code,
        severity="warning" if status == "UNAVAILABLE" else "error",
        field="scenario",
        message=explanation,
    )
    return AllocationScenario(
        scenario_name=name,
        objective=objective,
        status=status,
        explanation=explanation,
        selected_creators=[],
        summary=_empty_summary(problem),
        risk_information=None,
        constraint_validation={
            "valid": False,
            "budget_usd": problem.constraints.total_budget_usd,
            "issues": [warning.model_dump()],
        },
        solver_status=status,
        warnings=[warning],
    )


def generate_alternative_scenarios(
    problem: OptimizationProblemInput,
    *,
    bundle: Mapping[str, Any] | None = None,
    attach_ml_predictions: bool = True,
) -> AlternativeScenarioSet:
    """Generate objective and stricter-roster alternatives through M4.3."""
    scenarios: list[AllocationScenario] = []
    seen: dict[tuple[tuple[str, float], ...], str] = {}

    variants: list[tuple[str, OptimizationObjective, OptimizationProblemInput, dict[str, Any]]] = []
    unavailable_diversity = None
    for name, objective in _OBJECTIVES:
        variant = problem.model_copy(update={"optimization_objective": objective})
        variants.append((name, objective, variant, {}))

    constraints = problem.constraints
    diversity_name = "More diversified creator mix"
    if len(problem.candidates) <= constraints.min_creators:
        unavailable_diversity = _unavailable_scenario(
            problem, diversity_name, "stricter_minimum_creator_count",
            "A higher minimum creator count cannot be formed from the supplied candidate list.",
        )
    elif constraints.max_creators is not None and constraints.min_creators >= constraints.max_creators:
        unavailable_diversity = _unavailable_scenario(
            problem, diversity_name, "stricter_minimum_creator_count",
            "The existing max_creators constraint leaves no room to increase the minimum roster size.",
        )
    else:
        diversified_constraints = constraints.model_copy(
            update={"min_creators": constraints.min_creators + 1}
        )
        diversified_problem = problem.model_copy(update={"constraints": diversified_constraints})
        variants.append((
            diversity_name,
            problem.optimization_objective,
            diversified_problem,
            {"min_creators": diversified_constraints.min_creators},
        ))

    shared_budget = SolveBudget(
        max_solves=DEFAULT_MAX_SOLVES_PER_SCENARIO_SET,
        total_time_seconds=DEFAULT_SCENARIO_TIME_BUDGET_SECONDS,
    )
    for name, objective, variant, overrides in variants:
        try:
            plan = allocate_campaign(
                variant,
                bundle=bundle,
                attach_ml_predictions=attach_ml_predictions,
                time_limit_seconds=DEFAULT_SOLVER_TIME_LIMIT_SECONDS,
                solve_budget=shared_budget,
            )
        except Exception as exc:
            scenario = _unavailable_scenario(
                variant, name, objective,
                f"Scenario generation failed safely ({type(exc).__name__}).",
                status="ERROR", warning_code="SCENARIO_GENERATION_ERROR",
            )
            scenario.constraint_validation["scenario_overrides"] = overrides
            scenarios.append(scenario)
            continue

        status: ScenarioStatus = "AVAILABLE" if plan.feasible else (
            "UNAVAILABLE" if plan.solver_status in {"MISSING_PREDICTIONS", "VALIDATION_ERROR", "RISK_ASSESSMENT_ERROR"}
            else "INFEASIBLE"
        )
        explanation = None
        if not plan.feasible:
            explanation = next((issue.message for issue in plan.warnings if issue.severity == "error"), None)
            if explanation is None:
                explanation = f"Allocation service returned {plan.solver_status}."

        signature = tuple(sorted(
            (creator.creator_id, creator.allocated_budget_usd)
            for creator in plan.allocation_breakdown
        ))
        if status == "AVAILABLE" and signature in seen:
            status = "DUPLICATE"
            explanation = f"This scenario produced the same creator roster and allocations as '{seen[signature]}'."
        elif status == "AVAILABLE":
            seen[signature] = name

        validation_issues = [issue.model_dump() for issue in plan.warnings]
        validation = {
            "valid": plan.feasible,
            "budget_usd": variant.constraints.total_budget_usd,
            "min_creators": variant.constraints.min_creators,
            "max_creators": variant.constraints.max_creators,
            "max_allocation_per_creator_usd": variant.constraints.max_allocation_per_creator_usd,
            "max_budget_share_per_creator": variant.constraints.max_budget_share_per_creator,
            "scenario_overrides": overrides,
            "issues": validation_issues,
        }
        scenarios.append(AllocationScenario(
            scenario_name=name,
            objective=objective,
            status=status,
            explanation=explanation,
            selected_creators=plan.allocation_breakdown,
            summary=plan.summary,
            risk_information=plan.campaign_risk_assessment,
            constraint_validation=validation,
            solver_status=plan.solver_status,
            objective_value=plan.objective_value,
            warnings=plan.warnings,
        ))

    if unavailable_diversity is not None:
        scenarios.append(unavailable_diversity)

    return AlternativeScenarioSet(
        campaign_id=problem.campaign_id,
        total_campaign_budget_usd=problem.constraints.total_budget_usd,
        campaign_constraints=problem.constraints.model_dump(mode="json"),
        scenarios=scenarios,
        is_synthetic=problem.is_synthetic,
        data_source=problem.data_source,
    )
