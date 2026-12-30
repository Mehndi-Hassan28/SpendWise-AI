"""Outcome and constraint comparisons for M4.4 allocation scenarios."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.optimization.scenario_service import AlternativeScenarioSet, AllocationScenario

ComparisonObjective = Literal[
    "maximize_expected_engagements",
    "maximize_expected_impressions",
    "maximize_engagement_rate",
]


class ScenarioRank(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rank: int
    scenario_name: str
    value: float


class ObjectiveScenarioRanking(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objective: ComparisonObjective
    metric: str
    ranked_scenarios: list[ScenarioRank]
    strongest_scenario_names: list[str]


class ScenarioMetricComparison(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_name: str
    status: str
    is_recommendation_eligible: bool
    constraint_valid: bool
    constraint_explanation: str | None = None
    expected_impressions: float | None = None
    expected_impressions_difference_from_baseline: float | None = None
    expected_engagements: float | None = None
    expected_engagements_difference_from_baseline: float | None = None
    expected_engagement_rate: float | None = None
    expected_engagement_rate_difference_from_baseline: float | None = None
    total_allocated_budget_usd: float
    allocated_budget_difference_from_baseline_usd: float | None = None
    remaining_budget_usd: float
    remaining_budget_difference_from_baseline_usd: float | None = None
    selected_creator_count: int
    selected_creator_count_difference_from_baseline: int | None = None
    budget_utilization_percentage: float
    expected_impressions_per_allocated_usd: float | None = None
    expected_engagements_per_allocated_usd: float | None = None
    campaign_risk_score: float | None = None
    campaign_risk_score_difference_from_baseline: float | None = None
    campaign_risk_level: str | None = None
    risk_information_available: bool
    constraint_validation: dict[str, Any]


class ComparisonWarning(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    scenario_name: str | None = None
    message: str


class ScenarioComparisonResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_id: str | None = None
    baseline_scenario_name: str | None = None
    total_campaign_budget_usd: float
    objective_rankings: list[ObjectiveScenarioRanking]
    metric_comparisons: list[ScenarioMetricComparison]
    risk_trade_offs: list[dict[str, Any]]
    warnings: list[ComparisonWarning]
    is_synthetic: bool
    data_source: str
    prediction_label: Literal["predicted_pre_campaign_estimates"] = "predicted_pre_campaign_estimates"


_RANK_METRICS: tuple[tuple[ComparisonObjective, str], ...] = (
    ("maximize_expected_engagements", "expected_engagements"),
    ("maximize_expected_impressions", "expected_impressions"),
    ("maximize_engagement_rate", "expected_engagement_rate"),
)


def _risk(scenario: AllocationScenario) -> tuple[float | None, str | None]:
    data = scenario.risk_information
    if not isinstance(data, dict):
        return None, None
    score = data.get("overall_risk_score")
    level = data.get("overall_risk_level")
    return (score if isinstance(score, (int, float)) else None,
            level if isinstance(level, str) else None)


def _metric(scenario: AllocationScenario, name: str) -> float | None:
    summary = scenario.summary
    if name == "expected_impressions":
        return summary.expected_impressions
    if name == "expected_engagements":
        return summary.expected_engagements
    if name == "expected_engagement_rate":
        return summary.expected_engagement_rate
    return None


def _delta(value: float | int | None, baseline: float | int | None):
    if value is None or baseline is None:
        return None
    return value - baseline


def compare_alternative_scenarios(
    scenario_set: AlternativeScenarioSet,
) -> ScenarioComparisonResult:
    """Compare predicted outcomes, budget efficiency, risk, and validation."""
    successful = [
        scenario for scenario in scenario_set.scenarios
        if scenario.status in {"AVAILABLE", "DUPLICATE"}
        and scenario.constraint_validation.get("valid") is True
    ]
    baseline = successful[0] if successful else None
    warnings: list[ComparisonWarning] = []
    if baseline is None:
        warnings.append(ComparisonWarning(
            code="NO_SUCCESSFUL_SCENARIO", message="No feasible scenario is available for outcome comparisons or rankings."
        ))
    baseline_risk_score, _ = _risk(baseline) if baseline else (None, None)

    rankings: list[ObjectiveScenarioRanking] = []
    for objective, metric in _RANK_METRICS:
        observed = [
            (scenario, _metric(scenario, metric)) for scenario in successful
        ]
        observed = [(scenario, value) for scenario, value in observed if value is not None]
        observed.sort(key=lambda item: (-float(item[1]), item[0].scenario_name.casefold()))
        ranked: list[ScenarioRank] = []
        current_rank = 0
        previous_value: float | None = None
        for index, (scenario, value) in enumerate(observed, start=1):
            numeric = float(value)
            if previous_value is None or abs(numeric - previous_value) > 1e-12:
                current_rank = index
            ranked.append(ScenarioRank(rank=current_rank, scenario_name=scenario.scenario_name, value=numeric))
            previous_value = numeric
        strongest = [item.scenario_name for item in ranked if item.rank == 1]
        rankings.append(ObjectiveScenarioRanking(
            objective=objective,
            metric=metric,
            ranked_scenarios=ranked,
            strongest_scenario_names=strongest,
        ))
        if successful and not observed:
            warnings.append(ComparisonWarning(
                code="OBJECTIVE_METRIC_MISSING",
                message=f"No successful scenario includes {metric}; no ranking was produced for {objective}.",
            ))

    comparisons: list[ScenarioMetricComparison] = []
    risk_trade_offs: list[dict[str, Any]] = []
    for scenario in scenario_set.scenarios:
        summary = scenario.summary
        risk_score, risk_level = _risk(scenario)
        eligible = scenario in successful
        reason = scenario.explanation
        if not scenario.constraint_validation.get("valid", False) and reason is None:
            issues = scenario.constraint_validation.get("issues", [])
            if issues:
                reason = str(issues[0].get("message", "Scenario constraints are invalid."))
            else:
                reason = "Scenario did not pass constraint validation."

        allocated = summary.total_spending_usd
        utilization = (allocated / scenario_set.total_campaign_budget_usd * 100
                       if scenario_set.total_campaign_budget_usd > 0 else 0.0)
        comparisons.append(ScenarioMetricComparison(
            scenario_name=scenario.scenario_name,
            status=scenario.status,
            is_recommendation_eligible=eligible,
            constraint_valid=bool(scenario.constraint_validation.get("valid", False)),
            constraint_explanation=reason,
            expected_impressions=summary.expected_impressions,
            expected_impressions_difference_from_baseline=(
                _delta(summary.expected_impressions, baseline.summary.expected_impressions) if baseline else None
            ),
            expected_engagements=summary.expected_engagements,
            expected_engagements_difference_from_baseline=(
                _delta(summary.expected_engagements, baseline.summary.expected_engagements) if baseline else None
            ),
            expected_engagement_rate=summary.expected_engagement_rate,
            expected_engagement_rate_difference_from_baseline=(
                _delta(summary.expected_engagement_rate, baseline.summary.expected_engagement_rate) if baseline else None
            ),
            total_allocated_budget_usd=allocated,
            allocated_budget_difference_from_baseline_usd=(
                _delta(allocated, baseline.summary.total_spending_usd) if baseline else None
            ),
            remaining_budget_usd=summary.remaining_budget_usd,
            remaining_budget_difference_from_baseline_usd=(
                _delta(summary.remaining_budget_usd, baseline.summary.remaining_budget_usd) if baseline else None
            ),
            selected_creator_count=summary.selected_creator_count,
            selected_creator_count_difference_from_baseline=(
                _delta(summary.selected_creator_count, baseline.summary.selected_creator_count) if baseline else None
            ),
            budget_utilization_percentage=round(utilization, 4),
            expected_impressions_per_allocated_usd=(
                summary.expected_impressions / allocated
                if summary.expected_impressions is not None and allocated > 0 else None
            ),
            expected_engagements_per_allocated_usd=(
                summary.expected_engagements / allocated
                if summary.expected_engagements is not None and allocated > 0 else None
            ),
            campaign_risk_score=risk_score,
            campaign_risk_score_difference_from_baseline=(
                _delta(risk_score, baseline_risk_score) if baseline else None
            ),
            campaign_risk_level=risk_level,
            risk_information_available=risk_score is not None or risk_level is not None,
            constraint_validation=scenario.constraint_validation,
        ))
        if not eligible:
            warnings.append(ComparisonWarning(
                code="SCENARIO_NOT_RANKED",
                scenario_name=scenario.scenario_name,
                message=(reason or f"Scenario status {scenario.status} is not eligible for recommendation rankings."),
            ))
        risk_trade_offs.append({
            "scenario_name": scenario.scenario_name,
            "status": scenario.status,
            "recommendation_eligible": eligible,
            "risk_score": risk_score,
            "risk_score_difference_from_baseline": _delta(risk_score, baseline_risk_score) if baseline else None,
            "risk_level": risk_level,
            "expected_engagements": summary.expected_engagements,
            "expected_impressions": summary.expected_impressions,
        })

        for field_name, value in (
            ("expected_impressions", summary.expected_impressions),
            ("expected_engagements", summary.expected_engagements),
            ("expected_engagement_rate", summary.expected_engagement_rate),
        ):
            if eligible and value is None:
                warnings.append(ComparisonWarning(
                    code="METRIC_UNAVAILABLE",
                    scenario_name=scenario.scenario_name,
                    message=f"{field_name} is not available; it was not inferred.",
                ))
        if eligible and risk_score is None and risk_level is None:
            warnings.append(ComparisonWarning(
                code="RISK_INFORMATION_UNAVAILABLE",
                scenario_name=scenario.scenario_name,
                message="M3.5 campaign risk information is unavailable for this scenario.",
            ))

    return ScenarioComparisonResult(
        campaign_id=scenario_set.campaign_id,
        baseline_scenario_name=baseline.scenario_name if baseline else None,
        total_campaign_budget_usd=scenario_set.total_campaign_budget_usd,
        objective_rankings=rankings,
        metric_comparisons=comparisons,
        risk_trade_offs=risk_trade_offs,
        warnings=warnings,
        is_synthetic=scenario_set.is_synthetic,
        data_source=scenario_set.data_source,
    )
