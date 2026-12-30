"""M4.4 alternative allocation scenario tests."""

from __future__ import annotations

from app.optimization import scenario_service
from app.optimization.allocation_service import (
    AllocationSummary,
    CreatorAllocationBreakdown,
    CreatorAllocationPlan,
)
from app.schemas.optimization import CampaignConstraintConfig, CandidateCreatorInput, OptimizationProblemInput


def _problem(**constraints):
    config = {"total_budget_usd": 4000, "min_creators": 1, "max_creators": 3}
    config.update(constraints)
    return OptimizationProblemInput(
        campaign_id="scenario-campaign",
        constraints=CampaignConstraintConfig(**config),
        candidates=[
            CandidateCreatorInput(
                creator_id=cid, platform="instagram", primary_category="beauty",
                estimated_fee_usd=500, avg_views=1000,
            )
            for cid in ("c1", "c2", "c3")
        ],
        is_synthetic=True,
        data_source="synthetic",
    )


def _plan(problem, creator_ids, *, status="OPTIMAL"):
    rows = [CreatorAllocationBreakdown(
        creator_id=cid,
        profile={"platform": "instagram", "primary_category": "beauty"},
        allocated_budget_usd=500,
        budget_allocation_percentage=12.5,
        predicted_impressions=1000,
        predicted_engagements=100,
        predicted_engagement_rate=.1,
        risk_indicators={"trust_score": None},
    ) for cid in creator_ids]
    spend = len(rows) * 500
    return CreatorAllocationPlan(
        campaign_id=problem.campaign_id,
        optimization_objective=problem.optimization_objective,
        feasible=status == "OPTIMAL",
        allocation_breakdown=rows,
        summary=AllocationSummary(
            selected_creator_count=len(rows), total_spending_usd=spend,
            remaining_budget_usd=problem.constraints.total_budget_usd - spend,
            expected_impressions=len(rows) * 1000,
            expected_engagements=len(rows) * 100,
            expected_engagement_rate=.1 if rows else None,
        ),
        solver_status=status,
        objective_value=100 * len(rows) if rows else None,
        campaign_risk_assessment={"overall_risk_score": .2, "overall_risk_level": "LOW"},
        warnings=[], is_synthetic=problem.is_synthetic, data_source=problem.data_source,
    )


def test_generates_objective_variants_and_diversification_with_same_budget(monkeypatch):
    selected_by_objective = {
        "maximize_expected_engagements": ["c1"],
        "maximize_expected_impressions": ["c2"],
        "maximize_engagement_rate": ["c3"],
    }

    def fake_allocate(problem, **kwargs):
        ids = selected_by_objective[problem.optimization_objective]
        if problem.constraints.min_creators > 1:
            ids = ["c1", "c2"]
        return _plan(problem, ids)

    monkeypatch.setattr(scenario_service, "allocate_campaign", fake_allocate)
    result = scenario_service.generate_alternative_scenarios(_problem(), attach_ml_predictions=False)
    assert len(result.scenarios) == 4
    assert [scenario.objective for scenario in result.scenarios[:3]] == [
        "maximize_expected_engagements",
        "maximize_expected_impressions",
        "maximize_engagement_rate",
    ]
    diversity = result.scenarios[3]
    assert diversity.scenario_name == "More diversified creator mix"
    assert diversity.constraint_validation["scenario_overrides"]["min_creators"] == 2
    assert all(scenario.status == "AVAILABLE" for scenario in result.scenarios)
    assert all(scenario.constraint_validation["budget_usd"] == 4000 for scenario in result.scenarios)
    assert result.is_synthetic is True


def test_identical_scenarios_are_marked_duplicate(monkeypatch):
    monkeypatch.setattr(
        scenario_service, "allocate_campaign",
        lambda problem, **kwargs: _plan(problem, ["c1"]),
    )
    result = scenario_service.generate_alternative_scenarios(_problem(), attach_ml_predictions=False)
    assert result.scenarios[0].status == "AVAILABLE"
    assert all(scenario.status == "DUPLICATE" for scenario in result.scenarios[1:])
    assert "same creator roster" in result.scenarios[1].explanation


def test_infeasible_and_unavailable_scenarios_explain_why(monkeypatch):
    def fake_allocate(problem, **kwargs):
        if problem.optimization_objective == "maximize_expected_impressions":
            return _plan(problem, [], status="INFEASIBLE")
        return _plan(problem, ["c1"])

    monkeypatch.setattr(scenario_service, "allocate_campaign", fake_allocate)
    result = scenario_service.generate_alternative_scenarios(
        _problem(max_creators=1), attach_ml_predictions=False
    )
    impressions = result.scenarios[1]
    diversity = result.scenarios[3]
    assert impressions.status == "INFEASIBLE"
    assert impressions.explanation
    assert diversity.status == "UNAVAILABLE"
    assert "max_creators" in diversity.explanation

