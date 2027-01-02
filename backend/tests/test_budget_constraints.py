"""Unit tests for M4.1 campaign budget and business constraint definitions."""

from __future__ import annotations

import math
from datetime import date

import pytest
from pydantic import ValidationError

from app.ml.creator_model import load_creator_model
from app.ml.feature_engineering import load_dataset
from app.optimization.constraints import (
    OBJECTIVE_DEFINITIONS,
    UNSUPPORTED_CONSTRAINTS,
    build_optimization_problem_from_dataset,
    effective_max_allocation_per_creator,
    evaluate_creator_eligibility,
    validate_optimization_problem,
)
from app.schemas.optimization import (
    CampaignConstraintConfig,
    CandidateCreatorInput,
    OptimizationProblemInput,
)


def _creator(creator_id: str = "c1", **overrides) -> CandidateCreatorInput:
    base = {
        "creator_id": creator_id,
        "platform": "instagram",
        "primary_category": "beauty",
        "niche": "beauty",
        "tier": "micro",
        "country_code": "US",
        "primary_language": "en",
        "is_active": True,
        "suspicious_spike_flag": False,
        "estimated_fee_usd": 1000.0,
        "deliverables_count": 2,
        "followers": 50000.0,
        "avg_views": 20000.0,
        "engagement_rate": 0.05,
        "trust_score": 0.90,
        "brand_safety_score": 0.90,
        "audience_authenticity_score": 0.90,
    }
    base.update(overrides)
    return CandidateCreatorInput(**base)


def test_build_and_validate_problem_from_m31_dataset_with_ml_estimates() -> None:
    dataset = load_dataset()
    bundle = load_creator_model()
    problem = build_optimization_problem_from_dataset(
        dataset=dataset,
        min_creators=2,
        max_creators=4,
        max_budget_share_per_creator=0.50,
    )
    assert problem.is_synthetic is True
    assert problem.data_source == "synthetic"
    assert len(problem.candidates) == 8
    assert problem.constraints.total_budget_usd == 12000.0
    assert problem.constraints.campaign_duration_days == 31

    report = validate_optimization_problem(problem, bundle=bundle, attach_ml_predictions=True)
    assert report.is_valid is True
    assert report.is_potentially_feasible is True
    assert report.is_synthetic is True
    assert report.eligible_creator_count == 2  # creators 1 & 2 match instagram + beauty in M3.1
    assert report.ineligible_creator_count == 6
    assert report.effective_max_allocation_per_creator_usd == 6000.0
    assert report.min_possible_budget_usd is not None
    assert report.max_possible_budget_usd is not None
    assert report.unsupported_constraints == list(UNSUPPORTED_CONSTRAINTS)

    for ev in report.creator_evaluations:
        if ev.eligible:
            assert ev.predicted_engagement_rate is not None
            assert ev.expected_impressions is not None
            assert ev.expected_engagements is not None


def test_invalid_budgets_currency_and_nan_are_rejected() -> None:
    with pytest.raises(ValidationError):
        CampaignConstraintConfig(total_budget_usd=0.0)
    with pytest.raises(ValidationError):
        CampaignConstraintConfig(total_budget_usd=-500.0)
    with pytest.raises(ValidationError):
        CampaignConstraintConfig(total_budget_usd=math.nan)
    with pytest.raises(ValidationError):
        CampaignConstraintConfig(total_budget_usd=1000.0, currency="INR")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        CampaignConstraintConfig(total_budget_usd=1000.0, max_risk_score=1.5)


def test_effective_allocation_limits_and_contradictory_constraints() -> None:
    constraints = CampaignConstraintConfig(
        total_budget_usd=10000.0,
        max_allocation_per_creator_usd=4000.0,
        max_budget_share_per_creator=0.35,
    )
    assert effective_max_allocation_per_creator(constraints) == 3500.0

    # min_creators > max_creators
    with pytest.raises(ValidationError, match="min_creators"):
        CampaignConstraintConfig(total_budget_usd=10000.0, min_creators=5, max_creators=2)

    # min_allocation > max_allocation
    with pytest.raises(ValidationError, match="min_allocation_per_creator_usd"):
        CampaignConstraintConfig(
            total_budget_usd=10000.0,
            min_allocation_per_creator_usd=3000.0,
            max_allocation_per_creator_usd=2000.0,
        )

    # min_allocation exceeds share cap
    with pytest.raises(ValidationError, match="effective per-creator allocation cap"):
        CampaignConstraintConfig(
            total_budget_usd=10000.0,
            min_allocation_per_creator_usd=4000.0,
            max_budget_share_per_creator=0.35,
        )

    # min_creators * min_allocation > total_budget
    with pytest.raises(ValidationError, match="exceeds total_budget_usd"):
        CampaignConstraintConfig(
            total_budget_usd=5000.0,
            min_creators=3,
            min_allocation_per_creator_usd=2000.0,
        )

    # Invalid deliverables & date ranges
    with pytest.raises(ValidationError, match="deliverables"):
        CampaignConstraintConfig(
            total_budget_usd=5000.0,
            min_deliverables_per_creator=4,
            max_deliverables_per_creator=2,
        )
    with pytest.raises(ValidationError, match="together"):
        CampaignConstraintConfig(total_budget_usd=5000.0, start_date=date(2026, 7, 1))
    with pytest.raises(ValidationError, match="precede"):
        CampaignConstraintConfig(
            total_budget_usd=5000.0,
            start_date=date(2026, 7, 10),
            end_date=date(2026, 7, 1),
        )
    with pytest.raises(ValidationError, match="conflicts"):
        CampaignConstraintConfig(
            total_budget_usd=5000.0,
            start_date=date(2026, 7, 1),
            end_date=date(2026, 7, 10),
            campaign_duration_days=5,
        )


def test_creator_eligibility_rules_and_reasons() -> None:
    constraints = CampaignConstraintConfig(
        total_budget_usd=10000.0,
        max_allocation_per_creator_usd=2000.0,
        min_allocation_per_creator_usd=500.0,
        allowed_platforms=["instagram"],
        required_categories=["beauty"],
        allowed_countries=["US"],
        required_language="en",
        min_trust_score=0.80,
        exclude_suspicious_spike=True,
        min_deliverables_per_creator=1,
        max_deliverables_per_creator=3,
    )

    ok_creator = _creator("ok")
    assert evaluate_creator_eligibility(ok_creator, constraints).eligible is True

    bad_creator = _creator(
        "bad",
        is_active=False,
        platform="youtube",
        primary_category="gaming",
        niche="gaming",
        country_code="DE",
        primary_language="de",
        suspicious_spike_flag=True,
        trust_score=0.50,
        deliverables_count=5,
        estimated_fee_usd=3000.0,
        min_fee_usd=2500.0,
        max_fee_usd=3500.0,
    )
    ev = evaluate_creator_eligibility(bad_creator, constraints)
    assert ev.eligible is False
    for expected in (
        "inactive_creator",
        "platform_not_allowed:youtube",
        "category_mismatch:gaming",
        "country_not_allowed:DE",
        "language_mismatch:de",
        "suspicious_spike_flagged",
        "trust_score_below_min:0.5000",
        "deliverables_above_max:5",
        "min_fee_exceeds_allocation_cap:2500.00>2000.00",
    ):
        assert expected in ev.exclusion_reasons

    # max_fee below min_allocation
    cheap = _creator("cheap", estimated_fee_usd=200.0, min_fee_usd=150.0, max_fee_usd=300.0)
    assert "max_fee_below_min_allocation:300.00<500.00" in evaluate_creator_eligibility(
        cheap, constraints
    ).exclusion_reasons


def test_infeasible_roster_budget_and_mega_limits_are_flagged() -> None:
    # Fewer eligible creators than min_creators
    p1 = OptimizationProblemInput(
        constraints=CampaignConstraintConfig(total_budget_usd=5000.0, min_creators=2),
        candidates=[_creator("c1", estimated_fee_usd=1000.0)],
    )
    r1 = validate_optimization_problem(p1)
    assert r1.is_potentially_feasible is False
    assert any(issue.code == "INSUFFICIENT_ELIGIBLE_CREATORS" for issue in r1.issues)

    # Cheapest min_creators exceed total_budget_usd
    p2 = OptimizationProblemInput(
        constraints=CampaignConstraintConfig(total_budget_usd=1500.0, min_creators=2),
        candidates=[
            _creator("c1", estimated_fee_usd=1000.0),
            _creator("c2", estimated_fee_usd=900.0),
        ],
    )
    r2 = validate_optimization_problem(p2)
    assert r2.is_potentially_feasible is False
    assert r2.min_possible_budget_usd == 1900.0
    assert any(issue.code == "MIN_COST_EXCEEDS_BUDGET" for issue in r2.issues)

    # Mega creator cap violated by every valid subset
    p3 = OptimizationProblemInput(
        constraints=CampaignConstraintConfig(
            total_budget_usd=10000.0,
            min_creators=2,
            max_mega_creators=0,
        ),
        candidates=[
            _creator("m1", tier="mega", estimated_fee_usd=2000.0),
            _creator("m2", tier="mega", estimated_fee_usd=2000.0),
        ],
    )
    r3 = validate_optimization_problem(p3)
    assert r3.is_potentially_feasible is False
    assert any(issue.code == "MEGA_CREATOR_LIMIT_INFEASIBLE" for issue in r3.issues)


def test_warnings_and_duplicate_or_unsupported_values() -> None:
    # Duplicate creator IDs rejected
    with pytest.raises(ValidationError, match="unique"):
        OptimizationProblemInput(
            constraints=CampaignConstraintConfig(total_budget_usd=5000.0),
            candidates=[_creator("dup"), _creator("dup")],
        )

    # Unsupported platform / tier / country / objective
    with pytest.raises(ValidationError):
        CampaignConstraintConfig(total_budget_usd=5000.0, allowed_platforms=["myspace"])
    with pytest.raises(ValidationError):
        CandidateCreatorInput(
            creator_id="c1",
            platform="instagram",
            primary_category="beauty",
            tier="celebrity",
            estimated_fee_usd=1000.0,
        )
    with pytest.raises(ValidationError):
        CampaignConstraintConfig(total_budget_usd=5000.0, allowed_countries=["USA"])
    with pytest.raises(ValidationError):
        OptimizationProblemInput(
            campaign_objective="virality",
            constraints=CampaignConstraintConfig(total_budget_usd=5000.0),
            candidates=[_creator("c1")],
        )

    # Warnings for partial utilization cap, stricter risk level, and missing ML bundle
    problem = OptimizationProblemInput(
        optimization_objective="maximize_expected_engagements",
        constraints=CampaignConstraintConfig(
            total_budget_usd=10000.0,
            min_creators=1,
            max_creators=2,
            max_budget_share_per_creator=0.35,
            max_risk_score=0.50,
            max_risk_level="LOW",
        ),
        candidates=[_creator("c1", estimated_fee_usd=1000.0)],
    )
    report = validate_optimization_problem(problem, attach_ml_predictions=False)
    codes = {issue.code for issue in report.issues}
    assert "ML_ESTIMATES_NOT_ATTACHED" in codes
    assert "RISK_CEILING_STRICTER_BY_LEVEL" in codes
    assert "PARTIAL_BUDGET_UTILIZATION_CAP" in codes
    assert set(OBJECTIVE_DEFINITIONS.keys()) == {
        "maximize_expected_engagements",
        "maximize_expected_impressions",
        "maximize_engagement_rate",
    }


def test_historical_features_multi_category_and_binary_selection_note():
    from app.ml.creator_model import load_creator_model

    bundle = load_creator_model()
    creator_with_hist = _creator(
        "c-hist",
        niche="fashion",
        primary_category="fashion",
        historical_campaign_count=4,
        historical_avg_engagement_rate=0.055,
        historical_avg_ctr=0.03,
        historical_avg_conversion_rate=0.07,
        historical_avg_roas=5.2,
    )
    problem = OptimizationProblemInput(
        optimization_objective="maximize_expected_engagements",
        constraints=CampaignConstraintConfig(
            total_budget_usd=10000.0,
            required_categories=["beauty", "fashion"],
        ),
        candidates=[creator_with_hist],
    )
    report = validate_optimization_problem(problem, bundle=bundle, attach_ml_predictions=True)
    assert report.eligible_creator_count == 1
    ev = report.creator_evaluations[0]
    assert ev.predicted_engagement_rate is not None
    assert any("binary creator selection" in note.lower() for note in report.unsupported_constraints)
