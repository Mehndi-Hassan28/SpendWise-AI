"""M4.5 scenario comparison tests."""

from __future__ import annotations

from app.optimization.comparison_service import compare_alternative_scenarios
from app.optimization.scenario_service import AllocationScenario, AlternativeScenarioSet
from app.optimization.allocation_service import AllocationSummary
from app.schemas.optimization import ConstraintIssue


def _scenario(
    name, status, *, impressions=None, engagements=None, rate=None,
    spend=0, creators=0, risk_score=None, risk_level=None, valid=True,
):
    risk = None if risk_score is None and risk_level is None else {
        "overall_risk_score": risk_score,
        "overall_risk_level": risk_level,
    }
    explanation = None if valid else f"{name} failed creator or budget constraints."
    return AllocationScenario(
        scenario_name=name,
        objective="maximize_expected_engagements",
        status=status,
        explanation=explanation,
        selected_creators=[],
        summary=AllocationSummary(
            selected_creator_count=creators,
            total_spending_usd=spend,
            remaining_budget_usd=4000 - spend,
            expected_impressions=impressions,
            expected_engagements=engagements,
            expected_engagement_rate=rate,
        ),
        risk_information=risk,
        constraint_validation={
            "valid": valid,
            "issues": [] if valid else [{"message": explanation}],
        },
        solver_status="OPTIMAL" if valid else status,
        objective_value=None,
        warnings=[] if valid else [ConstraintIssue(
            code="INFEASIBLE", severity="error", field="constraints", message=explanation
        )],
    )


def _scenario_set():
    return AlternativeScenarioSet(
        campaign_id="cmp-1",
        total_campaign_budget_usd=4000,
        campaign_constraints={"total_budget_usd": 4000},
        scenarios=[
            _scenario("Engagements", "AVAILABLE", impressions=1000, engagements=100,
                      rate=.10, spend=500, creators=1, risk_score=.20, risk_level="LOW"),
            _scenario("Impressions", "AVAILABLE", impressions=2000, engagements=80,
                      rate=.04, spend=1000, creators=2, risk_score=.10, risk_level="LOW"),
            _scenario("Same as Engagements", "DUPLICATE", impressions=1000, engagements=100,
                      rate=.10, spend=500, creators=1, risk_score=.20, risk_level="LOW"),
            _scenario("Too costly", "INFEASIBLE", impressions=9000, engagements=900,
                      rate=.10, spend=0, creators=0, valid=False),
            _scenario("Missing predictions", "AVAILABLE", impressions=None, engagements=None,
                      rate=None, spend=0, creators=1, risk_score=None, risk_level=None),
        ],
        is_synthetic=True,
        data_source="synthetic",
    )


def test_metrics_budget_efficiency_and_differences():
    result = compare_alternative_scenarios(_scenario_set())
    assert result.baseline_scenario_name == "Engagements"
    impressions = next(row for row in result.metric_comparisons if row.scenario_name == "Impressions")
    assert impressions.expected_impressions_difference_from_baseline == 1000
    assert impressions.expected_engagements_difference_from_baseline == -20
    assert impressions.total_allocated_budget_usd == 1000
    assert impressions.remaining_budget_usd == 3000
    assert impressions.budget_utilization_percentage == 25
    assert impressions.expected_engagements_per_allocated_usd == .08
    assert impressions.campaign_risk_score_difference_from_baseline == -.1
    assert result.is_synthetic is True
    assert result.prediction_label == "predicted_pre_campaign_estimates"


def test_objective_rankings_keep_objectives_separate_and_preserve_ties():
    result = compare_alternative_scenarios(_scenario_set())
    engagement = next(x for x in result.objective_rankings if x.objective == "maximize_expected_engagements")
    impressions = next(x for x in result.objective_rankings if x.objective == "maximize_expected_impressions")
    rate = next(x for x in result.objective_rankings if x.objective == "maximize_engagement_rate")
    assert engagement.strongest_scenario_names == ["Engagements", "Same as Engagements"]
    assert engagement.ranked_scenarios[0].rank == engagement.ranked_scenarios[1].rank == 1
    assert engagement.ranked_scenarios[0].model_dump() == {
        "rank": 1,
        "scenario_name": "Engagements",
        "value": 100.0,
    }
    assert impressions.strongest_scenario_names == ["Impressions"]
    assert rate.strongest_scenario_names == ["Engagements", "Same as Engagements"]
    assert all(row.scenario_name != "Too costly" for row in engagement.ranked_scenarios)


def test_missing_values_stay_null_and_warn_and_infeasible_has_explanation():
    result = compare_alternative_scenarios(_scenario_set())
    missing = next(row for row in result.metric_comparisons if row.scenario_name == "Missing predictions")
    infeasible = next(row for row in result.metric_comparisons if row.scenario_name == "Too costly")
    assert missing.expected_impressions is None
    assert missing.expected_engagements_per_allocated_usd is None
    assert missing.campaign_risk_score is None
    assert infeasible.is_recommendation_eligible is False
    assert infeasible.constraint_explanation == "Too costly failed creator or budget constraints."
    assert any(warning.scenario_name == "Missing predictions" for warning in result.warnings)
