"""M4.3 detailed allocation service tests."""

from __future__ import annotations

from app.optimization import allocation_service
from app.optimization.engine import CreatorAllocation, OptimizationResult
from app.schemas.optimization import (
    CampaignConstraintConfig,
    CandidateCreatorInput,
    OptimizationProblemInput,
)


def _problem(**constraint_overrides):
    constraints = {"total_budget_usd": 5000, "min_creators": 1, "max_creators": 2}
    constraints.update(constraint_overrides)
    creators = [
        CandidateCreatorInput(
            creator_id="c1", platform="instagram", primary_category="beauty",
            niche="beauty", tier="micro", estimated_fee_usd=1000,
            min_fee_usd=800, max_fee_usd=2500, avg_views=10000,
            trust_score=.9, brand_safety_score=.95,
            audience_authenticity_score=.9, suspicious_spike_flag=False,
        ),
        CandidateCreatorInput(
            creator_id="c2", platform="youtube", primary_category="beauty",
            tier="mid", estimated_fee_usd=1200, min_fee_usd=1000,
            max_fee_usd=3000, avg_views=15000, trust_score=.8,
            brand_safety_score=.85, suspicious_spike_flag=False,
        ),
    ]
    return OptimizationProblemInput(
        campaign_id="camp-1", constraints=CampaignConstraintConfig(**constraints),
        candidates=creators, is_synthetic=True, data_source="synthetic",
    )


def _success_result():
    return OptimizationResult(
        selected_creators=[
            CreatorAllocation(
                creator_id="c1", allocation_usd=800,
                predicted_impressions=10000, predicted_engagements=1000,
                predicted_engagement_rate=.1,
            ),
            CreatorAllocation(
                creator_id="c2", allocation_usd=1000,
                predicted_impressions=15000, predicted_engagements=1500,
                predicted_engagement_rate=.1,
            ),
        ],
        total_allocated_budget_usd=1800, remaining_budget_usd=3200,
        predicted_impressions=25000, predicted_engagements=2500,
        predicted_engagement_rate=.1, solver_status="OPTIMAL", objective_value=2500,
        warnings=[], is_synthetic=True, data_source="synthetic",
    )


def test_allocation_details_percentages_summary_and_provenance(monkeypatch):
    monkeypatch.setattr(allocation_service, "optimize_campaign", lambda *a, **k: _success_result())
    plan = allocation_service.allocate_campaign(_problem(), attach_ml_predictions=False)
    assert plan.feasible is True
    assert plan.solver_status == "OPTIMAL"
    assert [x.creator_id for x in plan.allocation_breakdown] == ["c1", "c2"]
    assert plan.allocation_breakdown[0].budget_allocation_percentage == 16.0
    assert plan.allocation_breakdown[0].profile["platform"] == "instagram"
    assert plan.allocation_breakdown[0].risk_indicators["trust_score"] == .9
    assert plan.summary.total_spending_usd == 1800
    assert plan.summary.remaining_budget_usd == 3200
    assert plan.summary.expected_engagements == 2500
    assert plan.is_synthetic is True


def test_campaign_risk_ceiling_rejects_recommendation(monkeypatch):
    def fake_optimize(problem, **kwargs):
        if kwargs.get("excluded_rosters"):
            return OptimizationResult(
                selected_creators=[], total_allocated_budget_usd=0,
                remaining_budget_usd=5000, solver_status="INFEASIBLE", warnings=[],
                is_synthetic=True, data_source="synthetic",
            )
        return _success_result()

    monkeypatch.setattr(allocation_service, "optimize_campaign", fake_optimize)
    plan = allocation_service.allocate_campaign(
        _problem(max_risk_score=.01), attach_ml_predictions=False
    )
    assert plan.feasible is False
    assert plan.solver_status == "RISK_REJECTED"
    assert plan.allocation_breakdown == []
    assert plan.summary.total_spending_usd == 0
    assert plan.campaign_risk_assessment["exceeds_risk_ceiling"] is True
    assert any(issue.code == "ROSTER_REJECTED_RISK" for issue in plan.warnings)
    assert any(issue.code == "RISK_INFEASIBLE_ROSTERS_EXHAUSTED" for issue in plan.warnings)


def test_infeasible_result_explains_roster_and_returns_zero_spend(monkeypatch):
    monkeypatch.setattr(allocation_service, "optimize_campaign", lambda *a, **k: OptimizationResult(
        selected_creators=[], total_allocated_budget_usd=0,
        remaining_budget_usd=5000, solver_status="INFEASIBLE", warnings=[],
        is_synthetic=True, data_source="synthetic",
    ))
    plan = allocation_service.allocate_campaign(_problem(), attach_ml_predictions=False)
    assert plan.feasible is False
    assert plan.allocation_breakdown == []
    assert plan.summary.remaining_budget_usd == 5000
    assert any(issue.code == "INSUFFICIENT_ELIGIBLE_CREATORS" for issue in plan.warnings)


def test_creator_risk_restrictions_are_retained_for_m41_engine(monkeypatch):
    captured = {}

    def fake_optimize(problem, **kwargs):
        captured["problem"] = problem
        return OptimizationResult(
            selected_creators=[], total_allocated_budget_usd=0,
            remaining_budget_usd=5000, solver_status="INFEASIBLE", warnings=[],
            is_synthetic=True, data_source="synthetic",
        )

    monkeypatch.setattr(allocation_service, "optimize_campaign", fake_optimize)
    problem = _problem(exclude_suspicious_spike=True, min_trust_score=.75)
    allocation_service.allocate_campaign(problem, attach_ml_predictions=False)
    assert captured["problem"].constraints.exclude_suspicious_spike is True
    assert captured["problem"].constraints.min_trust_score == .75
