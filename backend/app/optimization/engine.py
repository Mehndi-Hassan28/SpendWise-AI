"""OR-Tools CP-SAT engine for M4.2 campaign budget optimization."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
import time
from typing import Any

from ortools.sat.python import cp_model
from pydantic import BaseModel, ConfigDict

from app.optimization.constraints import validate_optimization_problem
from app.schemas.optimization import (
    ConstraintIssue,
    OptimizationProblemInput,
    OptimizationValidationReport,
)

DEFAULT_SOLVER_TIME_LIMIT_SECONDS = 2.0
DEFAULT_MAX_SOLVES_PER_OPTIMIZATION = 30


@dataclass
class SolveBudget:
    """Shared deterministic solve-count and wall-clock limit across CP-SAT calls."""

    max_solves: int
    total_time_seconds: float
    solves_used: int = 0
    _started_at: float | None = None

    def __post_init__(self) -> None:
        if self._started_at is None:
            self._started_at = time.monotonic()

    def remaining_time_seconds(self) -> float:
        assert self._started_at is not None
        return max(0.0, self.total_time_seconds - (time.monotonic() - self._started_at))

    def can_solve(self) -> bool:
        return self.solves_used < self.max_solves and self.remaining_time_seconds() > 0.0

    def consume(self) -> None:
        self.solves_used += 1


class CreatorAllocation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    creator_id: str
    allocation_usd: float
    predicted_impressions: float | None = None
    predicted_engagements: float | None = None
    predicted_engagement_rate: float | None = None
    was_clipped: bool = False


class OptimizationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_creators: list[CreatorAllocation]
    total_allocated_budget_usd: float
    remaining_budget_usd: float
    predicted_impressions: float | None = None
    predicted_engagements: float | None = None
    predicted_engagement_rate: float | None = None
    solver_status: str
    objective_value: float | None = None
    warnings: list[ConstraintIssue]
    is_synthetic: bool
    data_source: str


def _money(value: float) -> int:
    return int(round(value * 100))


def _solve_cp(
    report: OptimizationValidationReport,
    problem: OptimizationProblemInput,
    objective_coefficients: list[int],
    excluded_rosters: Collection[frozenset[str]] = (),
    *,
    time_limit_seconds: float = DEFAULT_SOLVER_TIME_LIMIT_SECONDS,
    solve_budget: SolveBudget | None = None,
) -> tuple[str, list[int] | None, float | None]:
    """Solve a single deterministic CP-SAT roster/allocation model."""
    effective_limit = max(0.05, float(time_limit_seconds))
    if solve_budget is not None:
        if not solve_budget.can_solve():
            return "SOLVE_BUDGET_EXHAUSTED", None, None
        effective_limit = min(effective_limit, solve_budget.remaining_time_seconds())
        if effective_limit <= 0.0:
            return "SOLVE_BUDGET_EXHAUSTED", None, None
        solve_budget.consume()

    constraints = problem.constraints
    eligible = [item for item in report.creator_evaluations if item.eligible]
    model = cp_model.CpModel()
    selected = [model.new_bool_var(f"selected_{i}") for i in range(len(eligible))]
    allocations = []
    for index, evaluation in enumerate(eligible):
        minimum = max(
            _money(evaluation.effective_min_fee_usd),
            _money(constraints.min_allocation_per_creator_usd or 0.0),
        )
        maximum = min(
            _money(evaluation.effective_max_fee_usd),
            _money(evaluation.effective_max_allocation_usd),
        )
        variable = model.new_int_var(0, max(0, maximum), f"allocation_cents_{index}")
        model.add(variable >= minimum * selected[index])
        model.add(variable <= maximum * selected[index])
        allocations.append(variable)

    model.add(sum(selected) >= constraints.min_creators)
    if constraints.max_creators is not None:
        model.add(sum(selected) <= constraints.max_creators)
    model.add(sum(allocations) <= _money(constraints.total_budget_usd))
    if constraints.max_mega_creators is not None:
        mega_indices = [
            i for i, evaluation in enumerate(eligible)
            if next(c for c in problem.candidates if c.creator_id == evaluation.creator_id).tier == "mega"
        ]
        model.add(sum(selected[i] for i in mega_indices) <= constraints.max_mega_creators)

    eligible_ids = [item.creator_id for item in eligible]
    for excluded in excluded_rosters:
        excluded_indices = {i for i, creator_id in enumerate(eligible_ids) if creator_id in excluded}
        if not excluded_indices:
            continue
        # Exclude exactly this roster, while keeping its proper subsets/supersets available.
        same_roster_literals = [
            selected[i] if i in excluded_indices else 1 - selected[i]
            for i in range(len(eligible))
        ]
        model.add(sum(same_roster_literals) <= len(eligible) - 1)

    model.maximize(sum(objective_coefficients[i] * selected[i] for i in range(len(eligible))))
    # NOTE: Objective depends solely on binary creator selection (selected[i]), not
    # continuous spend allocation (allocations[i]). Without a spend-to-return curve,
    # CP-SAT satisfies fee bounds and leaves surplus budget unallocated.
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.max_time_in_seconds = effective_limit
    try:
        status = solver.solve(model)
    except Exception:
        return "SOLVER_ERROR", None, None
    status_name = solver.status_name(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return status_name, None, None
    result = [solver.value(variable) for variable in allocations]
    return status_name, result, float(solver.objective_value)


def optimize_campaign(
    problem: OptimizationProblemInput,
    *,
    bundle: dict[str, Any] | None = None,
    attach_ml_predictions: bool = True,
    excluded_rosters: Collection[frozenset[str]] = (),
    time_limit_seconds: float = DEFAULT_SOLVER_TIME_LIMIT_SECONDS,
    solve_budget: SolveBudget | None = None,
) -> OptimizationResult:
    """Validate and solve a campaign optimization problem with OR-Tools CP-SAT."""
    active_budget = (
        solve_budget
        if solve_budget is not None
        else SolveBudget(
            max_solves=DEFAULT_MAX_SOLVES_PER_OPTIMIZATION,
            total_time_seconds=max(DEFAULT_SOLVER_TIME_LIMIT_SECONDS, 15.0),
        )
    )
    try:
        report = validate_optimization_problem(
            problem, bundle=bundle, attach_ml_predictions=attach_ml_predictions
        )
    except Exception as exc:
        warning = ConstraintIssue(
            code="VALIDATION_FAILURE", severity="warning", field="problem",
            message=f"Optimization validation failed safely: {type(exc).__name__}.",
        )
        return OptimizationResult(
            selected_creators=[], total_allocated_budget_usd=0.0,
            remaining_budget_usd=problem.constraints.total_budget_usd,
            solver_status="VALIDATION_ERROR", warnings=[warning],
            is_synthetic=problem.is_synthetic, data_source=problem.data_source,
        )
    warnings = [issue for issue in report.issues if issue.severity == "warning"]
    if not report.is_potentially_feasible:
        return OptimizationResult(
            selected_creators=[], total_allocated_budget_usd=0.0,
            remaining_budget_usd=problem.constraints.total_budget_usd,
            solver_status="INFEASIBLE", warnings=report.issues,
            is_synthetic=problem.is_synthetic, data_source=problem.data_source,
        )

    eligible = [item for item in report.creator_evaluations if item.eligible]
    objective = problem.optimization_objective
    required = "expected_impressions" if objective == "maximize_expected_impressions" else "expected_engagements"
    if objective != "maximize_expected_impressions" and any(
        getattr(item, required) is None for item in eligible
    ):
        warnings.append(ConstraintIssue(
            code="PREDICTIONS_MISSING", severity="warning", field="predictions",
            message=f"{objective} requires {required}; no solution was produced without complete predictions.",
        ))
        return OptimizationResult(
            selected_creators=[], total_allocated_budget_usd=0.0,
            remaining_budget_usd=problem.constraints.total_budget_usd,
            solver_status="MISSING_PREDICTIONS", warnings=warnings,
            is_synthetic=problem.is_synthetic, data_source=problem.data_source,
        )
    if objective == "maximize_expected_engagements":
        coeffs = [int(round((item.expected_engagements or 0) * 1000)) for item in eligible]
    elif objective == "maximize_expected_impressions":
        coeffs = [int(round((item.expected_impressions or 0) * 1000)) for item in eligible]
    else:
        # Dinkelbach updates solve max(E - q*I) with CP-SAT; q is scaled to 1e6.
        q = 0
        allocations = None
        status_name = "UNKNOWN"
        last_feasible_status = "UNKNOWN"
        solver_value = None
        last_feasible_value = None
        converged = False
        truncated = False
        for _ in range(30):
            coeffs = [
                int(round((item.expected_engagements or 0) * 1000)) * 1_000_000
                - q * int(round((item.expected_impressions or 0) * 1000))
                for item in eligible
            ]
            status_name, candidate_allocations, candidate_value = _solve_cp(
                report,
                problem,
                coeffs,
                excluded_rosters,
                time_limit_seconds=time_limit_seconds,
                solve_budget=active_budget,
            )
            if candidate_allocations is None:
                if allocations is not None:
                    truncated = True
                    status_name = "FEASIBLE"
                    solver_value = last_feasible_value
                    warnings.append(ConstraintIssue(
                        code="RATIO_SEARCH_TRUNCATED",
                        severity="warning",
                        field="solver_status",
                        message=(
                            "Engagement-rate ratio search stopped early; "
                            "returning the last feasible roster found."
                        ),
                    ))
                break
            allocations = candidate_allocations
            last_feasible_status = status_name
            solver_value = candidate_value
            last_feasible_value = candidate_value
            chosen = [i for i, amount in enumerate(candidate_allocations) if amount > 0]
            impressions = sum(eligible[i].expected_impressions or 0 for i in chosen)
            engagements = sum(eligible[i].expected_engagements or 0 for i in chosen)
            if impressions <= 0:
                break
            new_q = int(round(engagements / impressions * 1_000_000))
            if new_q == q:
                converged = True
                break
            q = new_q
        if allocations is None:
            return _failed_result(problem, warnings, status_name)
        if not converged and not truncated:
            warnings.append(ConstraintIssue(
                code="RATIO_ITERATION_LIMIT", severity="warning", field="solver_status",
                message="Engagement-rate ratio search reached 30 iterations; the returned roster is feasible but ratio optimality was not confirmed.",
            ))
        return _build_result(problem, eligible, allocations, status_name, solver_value, warnings)

    status_name, allocations, solver_value = _solve_cp(
        report,
        problem,
        coeffs,
        excluded_rosters,
        time_limit_seconds=time_limit_seconds,
        solve_budget=active_budget,
    )
    if allocations is None:
        return _failed_result(problem, warnings, status_name)
    return _build_result(problem, eligible, allocations, status_name, solver_value, warnings)


def _failed_result(problem, warnings, status_name):
    warnings.append(ConstraintIssue(
        code="SOLVER_NO_SOLUTION", severity="warning", field="solver_status",
        message=f"OR-Tools CP-SAT returned {status_name}; no allocation was returned.",
    ))
    return OptimizationResult(
        selected_creators=[], total_allocated_budget_usd=0.0,
        remaining_budget_usd=problem.constraints.total_budget_usd,
        solver_status=status_name, warnings=warnings,
        is_synthetic=problem.is_synthetic, data_source=problem.data_source,
    )


def _build_result(problem, eligible, allocations, status_name, solver_value, warnings):
    selected = []
    for item, cents in zip(eligible, allocations):
        if cents <= 0:
            continue
        selected.append(CreatorAllocation(
            creator_id=item.creator_id,
            allocation_usd=round(cents / 100, 2),
            predicted_impressions=item.expected_impressions,
            predicted_engagements=item.expected_engagements,
            predicted_engagement_rate=item.predicted_engagement_rate,
            was_clipped=item.was_clipped,
        ))
    selected.sort(key=lambda item: item.creator_id)
    total = round(sum(item.allocation_usd for item in selected), 2)
    impressions = sum(item.predicted_impressions or 0 for item in selected) if selected and all(
        item.predicted_impressions is not None for item in selected
    ) else None
    engagements = sum(item.predicted_engagements or 0 for item in selected) if selected and all(
        item.predicted_engagements is not None for item in selected
    ) else None
    rate = engagements / impressions if engagements is not None and impressions else None
    return OptimizationResult(
        selected_creators=selected,
        total_allocated_budget_usd=total,
        remaining_budget_usd=round(problem.constraints.total_budget_usd - total, 2),
        predicted_impressions=impressions, predicted_engagements=engagements,
        predicted_engagement_rate=rate, solver_status=status_name,
        objective_value=(rate if problem.optimization_objective == "maximize_engagement_rate" else solver_value),
        warnings=warnings, is_synthetic=problem.is_synthetic, data_source=problem.data_source,
    )
