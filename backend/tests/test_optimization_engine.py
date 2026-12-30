"""M4.2 OR-Tools engine behavior and constraint tests."""

from __future__ import annotations

from app.optimization import engine
from app.optimization.constraints import validate_optimization_problem
from app.schemas.optimization import (
    CampaignConstraintConfig,
    CandidateCreatorInput,
    OptimizationProblemInput,
)


def _creator(cid: str, **overrides) -> CandidateCreatorInput:
    fields = {
        "creator_id": cid, "platform": "instagram", "primary_category": "beauty",
        "estimated_fee_usd": 1000, "min_fee_usd": 500, "max_fee_usd": 5000,
        "avg_views": 1000, "engagement_rate": 0.1,
    }
    fields.update(overrides)
    return CandidateCreatorInput(**fields)


def _problem(objective="maximize_expected_engagements", **constraint_overrides):
    constraints = {"total_budget_usd": 3000, "min_creators": 1, "max_creators": 2}
    constraints.update(constraint_overrides)
    return OptimizationProblemInput(
        optimization_objective=objective,
        constraints=CampaignConstraintConfig(**constraints),
        candidates=[
            _creator("a", avg_views=1000, engagement_rate=0.10),
            _creator("b", avg_views=2000, engagement_rate=0.04),
            _creator("c", avg_views=500, engagement_rate=0.20),
        ],
    )


def _run_with_predictions(monkeypatch, problem):
    report = validate_optimization_problem(problem, attach_ml_predictions=False)
    metrics = {"a": (1000, 100, .10), "b": (2000, 80, .04), "c": (500, 100, .20)}
    evaluations = []
    for evaluation in report.creator_evaluations:
        impressions, engagements, rate = metrics[evaluation.creator_id]
        evaluations.append(evaluation.model_copy(update={
            "expected_impressions": impressions,
            "expected_engagements": engagements,
            "predicted_engagement_rate": rate,
        }))
    report = report.model_copy(update={"creator_evaluations": evaluations})
    monkeypatch.setattr(engine, "validate_optimization_problem", lambda *a, **k: report)
    return engine.optimize_campaign(problem, attach_ml_predictions=False)


def test_all_three_objectives_select_expected_rosters(monkeypatch):
    engagement = _run_with_predictions(monkeypatch, _problem())
    assert {x.creator_id for x in engagement.selected_creators} == {"a", "c"}

    impressions = _run_with_predictions(
        monkeypatch, _problem("maximize_expected_impressions")
    )
    assert {x.creator_id for x in impressions.selected_creators} == {"a", "b"}

    rate = _run_with_predictions(monkeypatch, _problem("maximize_engagement_rate"))
    assert {x.creator_id for x in rate.selected_creators} == {"c"}
    assert rate.predicted_engagement_rate == 0.20


def test_budget_and_creator_allocation_caps_are_respected(monkeypatch):
    result = _run_with_predictions(monkeypatch, _problem(
        "maximize_expected_impressions", max_allocation_per_creator_usd=700,
        min_allocation_per_creator_usd=600,
    ))
    assert len(result.selected_creators) == 2
    assert all(x.allocation_usd <= 700 for x in result.selected_creators)
    assert all(x.allocation_usd >= 600 for x in result.selected_creators)
    assert result.total_allocated_budget_usd <= 3000


def test_infeasible_problem_returns_safe_structured_result():
    problem = OptimizationProblemInput(
        constraints=CampaignConstraintConfig(total_budget_usd=500, min_creators=2),
        candidates=[_creator("a", min_fee_usd=1000)],
    )
    result = engine.optimize_campaign(problem, attach_ml_predictions=False)
    assert result.solver_status == "INFEASIBLE"
    assert result.selected_creators == []
    assert result.remaining_budget_usd == 500


def test_missing_predictions_and_empty_candidate_validation(monkeypatch):
    problem = _problem()
    result = engine.optimize_campaign(problem, attach_ml_predictions=False)
    assert result.solver_status == "MISSING_PREDICTIONS"
    assert not result.selected_creators

    # Pydantic prevents an empty candidate list at construction; exercise a bypassed
    # legacy/malformed instance to ensure the solver path handles it via validation.
    empty = problem.model_copy(update={"candidates": []})
    result = engine.optimize_campaign(empty, attach_ml_predictions=False)
    assert result.solver_status == "INFEASIBLE"


def test_results_are_deterministic(monkeypatch):
    problem = _problem("maximize_expected_impressions")
    one = _run_with_predictions(monkeypatch, problem)
    two = _run_with_predictions(monkeypatch, problem)
    assert one.model_dump() == two.model_dump()


def test_exact_roster_exclusion_cut_allows_alternative(monkeypatch):
    problem = _problem("maximize_expected_impressions")
    report = validate_optimization_problem(problem, attach_ml_predictions=False)
    metrics = {"a": (1000, 100, .10), "b": (2000, 80, .04), "c": (500, 100, .20)}
    report = report.model_copy(update={
        "creator_evaluations": [
            item.model_copy(update={
                "expected_impressions": metrics[item.creator_id][0],
                "expected_engagements": metrics[item.creator_id][1],
                "predicted_engagement_rate": metrics[item.creator_id][2],
            })
            for item in report.creator_evaluations
        ]
    })
    monkeypatch.setattr(engine, "validate_optimization_problem", lambda *a, **k: report)
    first = engine.optimize_campaign(problem, attach_ml_predictions=False)
    blocked = frozenset(item.creator_id for item in first.selected_creators)
    second = engine.optimize_campaign(
        problem, attach_ml_predictions=False, excluded_rosters=[blocked]
    )
    assert frozenset(item.creator_id for item in second.selected_creators) != blocked
    assert second.solver_status == "OPTIMAL"
