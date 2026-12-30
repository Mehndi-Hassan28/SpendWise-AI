"""Transparent heuristic campaign risk assessment reusing M3.1–M3.4 (M3.5).

No additional ML model is trained and no final ``campaign_results`` outcomes are
read. Thresholds are explicitly declared preliminary heuristics designed for
pipeline validation on the small synthetic M3.1 fixture.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from app.ml.campaign_model import predict_campaigns_from_dataset
from app.ml.creator_model import DEFAULT_MODEL_PATH
from app.ml.feature_engineering import Dataset, load_dataset

RISK_MODEL_VERSION = "m3.5-campaign-risk-v1"
THRESHOLDS_VERSION = "preliminary-heuristic-v1"

RISK_LEVEL_LOW_MAX = 0.34
RISK_LEVEL_MEDIUM_MAX = 0.67

FACTOR_WEIGHTS = {
    "budget_overrun_risk": 0.30,
    "low_engagement_risk": 0.25,
    "data_sufficiency_risk": 0.25,
    "creator_concentration_risk": 0.20,
}

# Preliminary heuristic thresholds (documented in RISK_ASSESSMENT_REPORT.md).
BUDGET_RATIO_LOW_MAX = 0.80
BUDGET_RATIO_MEDIUM_MAX = 1.00

ENGAGEMENT_RATE_HIGH_RISK_MAX = 0.02
ENGAGEMENT_RATE_MEDIUM_RISK_MAX = 0.04
ENGAGEMENT_RATE_REFERENCE_GOOD = 0.08

CONCENTRATION_LOW_MAX_SHARE = 0.40
CONCENTRATION_LOW_MAX_HHI = 0.30
CONCENTRATION_MEDIUM_MAX_SHARE = 0.60
CONCENTRATION_MEDIUM_MAX_HHI = 0.50

INSUFFICIENT_DATA_SCORE = 0.50


def _finite_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _non_negative_number(value: Any) -> float | None:
    parsed = _finite_number(value)
    return parsed if parsed is not None and parsed >= 0 else None


def _positive_number(value: Any) -> float | None:
    parsed = _finite_number(value)
    return parsed if parsed is not None and parsed > 0 else None


def _score_to_level(score: float) -> str:
    if score < RISK_LEVEL_LOW_MAX:
        return "LOW"
    if score < RISK_LEVEL_MEDIUM_MAX:
        return "MEDIUM"
    return "HIGH"


def _make_factor(
    name: str,
    *,
    score: float,
    status: str,
    metric_name: str,
    metric_value: float | None,
    thresholds: Mapping[str, Any],
    explanation: str,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    bounded = min(1.0, max(0.0, float(score)))
    weight = FACTOR_WEIGHTS[name]
    factor: dict[str, Any] = {
        "score": round(bounded, 6),
        "level": _score_to_level(bounded),
        "status": status,
        "weight": weight,
        "weighted_score": round(bounded * weight, 6),
        "metric_name": metric_name,
        "metric_value": metric_value,
        "thresholds": dict(thresholds),
        "explanation": explanation,
    }
    if extra:
        factor.update(extra)
    return factor


def _assess_budget_overrun(context: Mapping[str, Any], warnings: list[str]) -> dict[str, Any]:
    thresholds = {
        "low_max_ratio": BUDGET_RATIO_LOW_MAX,
        "medium_max_ratio": BUDGET_RATIO_MEDIUM_MAX,
    }
    ratio = _non_negative_number(context.get("fee_to_budget_ratio"))
    if ratio is None:
        budget = _positive_number(context.get("budget_usd"))
        fees = _non_negative_number(context.get("total_estimated_creator_fees_usd"))
        if budget is not None and fees is not None:
            ratio = fees / budget

    if ratio is None:
        warnings.append("Missing or invalid budget/fee data; budget_overrun_risk scored conservatively.")
        return _make_factor(
            "budget_overrun_risk",
            score=INSUFFICIENT_DATA_SCORE,
            status="insufficient_data",
            metric_name="fee_to_budget_ratio",
            metric_value=None,
            thresholds=thresholds,
            explanation="Budget or creator fee totals are missing or invalid; assigned neutral-cautious score.",
        )

    if ratio <= BUDGET_RATIO_LOW_MAX:
        score = 0.25 * (ratio / BUDGET_RATIO_LOW_MAX)
        explanation = f"Estimated creator fees use {ratio:.1%} of budget (within {BUDGET_RATIO_LOW_MAX:.0%} low-risk limit)."
    elif ratio <= BUDGET_RATIO_MEDIUM_MAX:
        span = BUDGET_RATIO_MEDIUM_MAX - BUDGET_RATIO_LOW_MAX
        score = 0.34 + 0.32 * ((ratio - BUDGET_RATIO_LOW_MAX) / span)
        explanation = f"Estimated creator fees use {ratio:.1%} of budget, leaving limited contingency headroom."
    else:
        score = min(1.0, 0.70 + 0.30 * min(1.0, ratio - BUDGET_RATIO_MEDIUM_MAX))
        explanation = f"Estimated creator fees exceed budget ({ratio:.1%} of budget)."

    return _make_factor(
        "budget_overrun_risk",
        score=score,
        status="assessed",
        metric_name="fee_to_budget_ratio",
        metric_value=round(ratio, 6),
        thresholds=thresholds,
        explanation=explanation,
    )


def _assess_low_engagement(prediction: Mapping[str, Any], warnings: list[str]) -> dict[str, Any]:
    thresholds = {
        "high_risk_max_rate": ENGAGEMENT_RATE_HIGH_RISK_MAX,
        "medium_risk_max_rate": ENGAGEMENT_RATE_MEDIUM_RISK_MAX,
        "reference_good_rate": ENGAGEMENT_RATE_REFERENCE_GOOD,
    }
    rate = _non_negative_number(prediction.get("expected_engagement_rate"))
    if rate is None or rate > 1.0:
        if prediction.get("expected_engagement_rate") is not None:
            warnings.append("Invalid expected_engagement_rate; low_engagement_risk scored conservatively.")
        return _make_factor(
            "low_engagement_risk",
            score=INSUFFICIENT_DATA_SCORE,
            status="insufficient_data",
            metric_name="expected_engagement_rate",
            metric_value=None,
            thresholds=thresholds,
            explanation="Expected engagement rate is unavailable or invalid; assigned neutral-cautious score.",
        )

    if rate >= ENGAGEMENT_RATE_MEDIUM_RISK_MAX:
        scaled = min(rate, ENGAGEMENT_RATE_REFERENCE_GOOD) / ENGAGEMENT_RATE_REFERENCE_GOOD
        score = 0.30 * (1.0 - scaled)
        explanation = (
            f"Expected engagement rate is {rate:.2%} "
            f"(>= {ENGAGEMENT_RATE_MEDIUM_RISK_MAX:.2%} preliminary low-risk benchmark)."
        )
    elif rate >= ENGAGEMENT_RATE_HIGH_RISK_MAX:
        span = ENGAGEMENT_RATE_MEDIUM_RISK_MAX - ENGAGEMENT_RATE_HIGH_RISK_MAX
        score = 0.35 + 0.30 * ((ENGAGEMENT_RATE_MEDIUM_RISK_MAX - rate) / span)
        explanation = (
            f"Expected engagement rate is {rate:.2%}, falling in the moderate-risk band "
            f"({ENGAGEMENT_RATE_HIGH_RISK_MAX:.2%}–{ENGAGEMENT_RATE_MEDIUM_RISK_MAX:.2%})."
        )
    else:
        score = 0.70 + 0.30 * ((ENGAGEMENT_RATE_HIGH_RISK_MAX - rate) / ENGAGEMENT_RATE_HIGH_RISK_MAX)
        explanation = (
            f"Expected engagement rate is {rate:.2%} "
            f"(< {ENGAGEMENT_RATE_HIGH_RISK_MAX:.2%} high-risk threshold)."
        )

    return _make_factor(
        "low_engagement_risk",
        score=score,
        status="assessed",
        metric_name="expected_engagement_rate",
        metric_value=round(rate, 6),
        thresholds=thresholds,
        explanation=explanation,
    )


def _assess_data_sufficiency(
    prediction: Mapping[str, Any],
    context: Mapping[str, Any],
    creator_predictions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    thresholds = {
        "min_creators_without_penalty": 2,
        "missing_prediction_penalty": 0.50,
        "missing_impressions_penalty": 0.40,
        "single_creator_penalty": 0.20,
        "missing_trust_penalty": 0.15,
        "missing_relevance_penalty": 0.15,
        "clipped_prediction_penalty": 0.15,
    }
    raw_count = _non_negative_number(prediction.get("creator_count"))
    creator_count = int(raw_count) if raw_count is not None else len(creator_predictions)
    if creator_count <= 0:
        return _make_factor(
            "data_sufficiency_risk",
            score=1.0,
            status="insufficient_data",
            metric_name="creator_count",
            metric_value=0.0,
            thresholds=thresholds,
            explanation="No creators are assigned to the campaign.",
            extra={"reasons": ["no_creators"]},
        )

    raw_pred_count = _non_negative_number(prediction.get("predicted_creator_count"))
    predicted_count = min(creator_count, int(raw_pred_count) if raw_pred_count is not None else len(creator_predictions))
    raw_impr_count = _non_negative_number(prediction.get("impressions_creator_count"))
    impressions_count = (
        min(creator_count, int(raw_impr_count))
        if raw_impr_count is not None
        else sum(1 for item in creator_predictions if _positive_number(item.get("expected_impressions")) is not None)
    )

    penalty = 0.0
    reasons: list[str] = []

    if predicted_count < creator_count:
        missing_ratio = 1.0 - (predicted_count / creator_count)
        penalty += missing_ratio * 0.50
        reasons.append(f"missing_predictions:{creator_count - predicted_count}/{creator_count}")

    if impressions_count < creator_count:
        missing_ratio = 1.0 - (impressions_count / creator_count)
        penalty += missing_ratio * 0.40
        reasons.append(f"missing_impressions:{creator_count - impressions_count}/{creator_count}")

    if creator_count < 2:
        penalty += 0.20
        reasons.append("single_creator_roster")

    if _non_negative_number(context.get("mean_trust_score")) is None:
        penalty += 0.15
        reasons.append("missing_trust_score")

    if _non_negative_number(context.get("audience_relevance_score")) is None:
        penalty += 0.15
        reasons.append("missing_audience_relevance")

    if any(bool(item.get("was_clipped")) for item in creator_predictions):
        penalty += 0.15
        reasons.append("clipped_creator_predictions")

    score = min(1.0, penalty)
    coverage = impressions_count / creator_count
    if reasons:
        explanation = f"Creator data sufficiency issues detected ({', '.join(reasons)})."
    else:
        explanation = f"Complete pre-campaign inputs and impressions coverage for all {creator_count} creators."

    return _make_factor(
        "data_sufficiency_risk",
        score=score,
        status="assessed",
        metric_name="impressions_coverage_ratio",
        metric_value=round(coverage, 6),
        thresholds=thresholds,
        explanation=explanation,
        extra={"reasons": reasons},
    )


def _assess_concentration(
    creator_predictions: Sequence[Mapping[str, Any]],
    warnings: list[str],
) -> dict[str, Any]:
    thresholds = {
        "low_max_share": CONCENTRATION_LOW_MAX_SHARE,
        "low_max_hhi": CONCENTRATION_LOW_MAX_HHI,
        "medium_max_share": CONCENTRATION_MEDIUM_MAX_SHARE,
        "medium_max_hhi": CONCENTRATION_MEDIUM_MAX_HHI,
    }
    impressions = [
        value for value in (_positive_number(item.get("expected_impressions")) for item in creator_predictions)
        if value is not None
    ]
    if impressions:
        values = impressions
        basis = "expected_impressions_share"
    else:
        fees = [
            value for value in (_positive_number(item.get("fee_usd")) for item in creator_predictions)
            if value is not None
        ]
        if fees:
            values = fees
            basis = "fee_share"
        else:
            warnings.append("No positive impressions or fee shares available for concentration analysis.")
            return _make_factor(
                "creator_concentration_risk",
                score=INSUFFICIENT_DATA_SCORE,
                status="insufficient_data",
                metric_name="hhi",
                metric_value=None,
                thresholds=thresholds,
                explanation="Insufficient per-creator impressions or fee data to measure concentration.",
                extra={"basis": "unavailable", "hhi": None, "max_share": None},
            )

    total = sum(values)
    shares = [value / total for value in values]
    hhi = sum(share * share for share in shares)
    max_share = max(shares)

    if max_share <= CONCENTRATION_LOW_MAX_SHARE and hhi <= CONCENTRATION_LOW_MAX_HHI:
        ratio = max(max_share / CONCENTRATION_LOW_MAX_SHARE, hhi / CONCENTRATION_LOW_MAX_HHI)
        score = 0.30 * ratio
        explanation = (
            f"Balanced distribution across {len(values)} creators "
            f"(max share {max_share:.1%}, HHI {hhi:.3f}; basis: {basis})."
        )
    elif max_share <= CONCENTRATION_MEDIUM_MAX_SHARE and hhi <= CONCENTRATION_MEDIUM_MAX_HHI:
        share_prog = (max_share - CONCENTRATION_LOW_MAX_SHARE) / (
            CONCENTRATION_MEDIUM_MAX_SHARE - CONCENTRATION_LOW_MAX_SHARE
        )
        hhi_prog = (hhi - CONCENTRATION_LOW_MAX_HHI) / (
            CONCENTRATION_MEDIUM_MAX_HHI - CONCENTRATION_LOW_MAX_HHI
        )
        prog = min(1.0, max(0.0, max(share_prog, hhi_prog)))
        score = 0.34 + 0.32 * prog
        explanation = (
            f"Moderate creator concentration "
            f"(top creator holds {max_share:.1%}, HHI {hhi:.3f}; basis: {basis})."
        )
    else:
        share_prog = (max_share - CONCENTRATION_MEDIUM_MAX_SHARE) / (1.0 - CONCENTRATION_MEDIUM_MAX_SHARE)
        hhi_prog = (hhi - CONCENTRATION_MEDIUM_MAX_HHI) / (1.0 - CONCENTRATION_MEDIUM_MAX_HHI)
        prog = min(1.0, max(0.0, max(share_prog, hhi_prog)))
        score = 0.70 + 0.30 * prog
        explanation = (
            f"High creator concentration "
            f"(top creator holds {max_share:.1%}, HHI {hhi:.3f}; basis: {basis})."
        )

    return _make_factor(
        "creator_concentration_risk",
        score=score,
        status="assessed",
        metric_name="hhi",
        metric_value=round(hhi, 6),
        thresholds=thresholds,
        explanation=explanation,
        extra={
            "basis": basis,
            "hhi": round(hhi, 6),
            "max_share": round(max_share, 6),
        },
    )


def assess_campaign_risk(
    campaign_prediction: Mapping[str, Any],
    *,
    risk_ceiling: Any = None,
) -> dict[str, Any]:
    """Assess pre-outcome risk for a single structured M3.4 campaign prediction."""
    if not isinstance(campaign_prediction, Mapping):
        raise ValueError("campaign_prediction must be a mapping.")

    warnings: list[str] = []
    context_raw = campaign_prediction.get("campaign_context")
    context: Mapping[str, Any] = context_raw if isinstance(context_raw, Mapping) else {}
    if context_raw is not None and not isinstance(context_raw, Mapping):
        warnings.append("Invalid campaign_context; expected a mapping.")

    raw_creators = campaign_prediction.get("creator_predictions", ())
    if isinstance(raw_creators, Sequence) and not isinstance(raw_creators, (str, bytes)):
        creator_predictions = [item for item in raw_creators if isinstance(item, Mapping)]
        if len(creator_predictions) != len(raw_creators):
            warnings.append("Ignored non-mapping entries in creator_predictions.")
    else:
        creator_predictions = []
        if raw_creators is not None:
            warnings.append("Invalid creator_predictions; expected a sequence of mappings.")

    factors = {
        "budget_overrun_risk": _assess_budget_overrun(context, warnings),
        "low_engagement_risk": _assess_low_engagement(campaign_prediction, warnings),
        "data_sufficiency_risk": _assess_data_sufficiency(campaign_prediction, context, creator_predictions),
        "creator_concentration_risk": _assess_concentration(creator_predictions, warnings),
    }

    overall_score = round(sum(factor["weighted_score"] for factor in factors.values()), 6)
    overall_level = _score_to_level(overall_score)

    raw_count = _non_negative_number(campaign_prediction.get("creator_count"))
    creator_count = int(raw_count) if raw_count is not None else len(creator_predictions)
    if creator_count <= 0:
        overall_level = "HIGH"
        warnings.append("No creators assigned; overall_risk_level escalated to HIGH.")

    ceiling_input = risk_ceiling if risk_ceiling is not None else context.get("risk_ceiling")
    parsed_ceiling = _non_negative_number(ceiling_input)
    if ceiling_input is not None and (parsed_ceiling is None or parsed_ceiling > 1.0):
        warnings.append("Invalid risk_ceiling; ignoring ceiling comparison.")
        parsed_ceiling = None
    exceeds_ceiling = overall_score > parsed_ceiling if parsed_ceiling is not None else None

    highest_factor = max(factors.items(), key=lambda pair: pair[1]["score"])
    summary = (
        f"Overall risk is {overall_level} (score {overall_score:.3f}); "
        f"primary driver is {highest_factor[0]} ({highest_factor[1]['level']}, "
        f"score {highest_factor[1]['score']:.3f})."
    )

    return {
        "campaign_id": (
            str(campaign_prediction["campaign_id"])
            if campaign_prediction.get("campaign_id") is not None
            else None
        ),
        "risk_model_version": RISK_MODEL_VERSION,
        "thresholds_version": THRESHOLDS_VERSION,
        "campaign_model_version": campaign_prediction.get("campaign_model_version"),
        "creator_model_version": campaign_prediction.get("creator_model_version"),
        "is_preliminary": True,
        "is_synthetic": bool(campaign_prediction.get("is_synthetic", False)),
        "overall_risk_score": overall_score,
        "overall_risk_level": overall_level,
        "level_thresholds": {
            "low_max_exclusive": RISK_LEVEL_LOW_MAX,
            "medium_max_exclusive": RISK_LEVEL_MEDIUM_MAX,
        },
        "risk_ceiling": parsed_ceiling,
        "exceeds_risk_ceiling": exceeds_ceiling,
        "risk_factors": factors,
        "summary": summary,
        "warnings": warnings,
    }


def assess_campaigns_from_dataset(
    dataset: Dataset | None = None,
    *,
    bundle: Mapping[str, Any] | None = None,
    model_path: str | Path = DEFAULT_MODEL_PATH,
) -> list[dict[str, Any]]:
    """Run M3.4 predictions and M3.5 risk assessment for all campaigns in a dataset.

    Final ``campaign_results`` outcomes are never used as risk inputs.
    """
    loaded_dataset = load_dataset() if dataset is None else dataset
    predictions = predict_campaigns_from_dataset(loaded_dataset, bundle=bundle, model_path=model_path)
    ceilings_by_id = {
        str(campaign["id"]): campaign.get("risk_ceiling")
        for campaign in loaded_dataset.get("campaigns", ())
    }
    return [
        assess_campaign_risk(prediction, risk_ceiling=ceilings_by_id.get(str(prediction.get("campaign_id"))))
        for prediction in predictions
    ]


def main() -> None:
    print(json.dumps(assess_campaigns_from_dataset(), indent=2))


if __name__ == "__main__":
    main()
