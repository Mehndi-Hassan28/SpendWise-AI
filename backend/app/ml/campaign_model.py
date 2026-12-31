"""Campaign-level performance prediction reusing M3.1, M3.2, and M3.3 (M3.4).

Combines pre-campaign creator engagement-rate predictions (with validation-set
residual standard error intervals) from the saved M3.3 winning model with
pre-campaign reach heuristics from M3.2. Expected impressions are calculated
deterministically (``avg_views * deliverables_count * 2``); conversions, EMV,
and ROI are **not** predicted by ML. No final ``campaign_results`` outcomes are
read and no duplicate models are trained. Because the available dataset is small
and synthetic, all predictions are preliminary and for pipeline validation only.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from app.ml.creator_model import (
    DEFAULT_MODEL_PATH,
    load_creator_model_cached,
    predict_creator_performance_raw,
)
from app.ml.feature_engineering import (
    Dataset,
    build_campaign_prediction_features,
    build_creator_prediction_features,
    load_dataset,
)

CAMPAIGN_MODEL_VERSION = "m3.4-campaign-aggregation-v1"
IMPRESSIONS_PER_VIEW_MULTIPLIER = 2.0
IMPRESSIONS_FORMULA = (
    "avg_views * deliverables_count * 2 "
    "(pre-campaign baseline aligned with synthetic impressions; no outcome data used)"
)


def _finite_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _positive_number(value: Any) -> float | None:
    parsed = _finite_number(value)
    return parsed if parsed is not None and parsed > 0 else None


def _non_negative_number(value: Any) -> float | None:
    parsed = _finite_number(value)
    return parsed if parsed is not None and parsed >= 0 else None


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _parse_duration_days(campaign: Mapping[str, Any], warnings: list[str]) -> float | None:
    existing = _positive_number(campaign.get("duration_days"))
    if existing is not None:
        return existing
    if campaign.get("duration_days") is not None:
        warnings.append("Invalid duration_days value; ignoring.")

    start_raw = campaign.get("start_date")
    end_raw = campaign.get("end_date")
    if start_raw is None and end_raw is None:
        return None
    if not start_raw or not end_raw:
        warnings.append("Incomplete campaign date range; duration_days unavailable.")
        return None
    try:
        start = date.fromisoformat(str(start_raw)[:10])
        end = date.fromisoformat(str(end_raw)[:10])
    except ValueError:
        warnings.append("Unparseable campaign start_date or end_date; duration_days unavailable.")
        return None
    if end < start:
        warnings.append("Campaign end_date precedes start_date; duration_days unavailable.")
        return None
    return float((end - start).days + 1)


def _relevance_score(niche: Any, target_category: Any) -> float | None:
    if not isinstance(niche, str) or not isinstance(target_category, str):
        return None
    if not niche.strip() or not target_category.strip():
        return None
    return float(niche.strip().casefold() == target_category.strip().casefold())


def _unpack_creator_entry(entry: Any, index: int) -> tuple[str | None, dict[str, Any]]:
    if not isinstance(entry, Mapping):
        raise ValueError(f"Creator entry at index {index} must be a mapping.")
    nested = entry.get("features")
    if isinstance(nested, Mapping):
        creator_id = str(entry["creator_id"]) if entry.get("creator_id") is not None else None
        return creator_id, dict(nested)
    creator_id = str(entry["creator_id"]) if entry.get("creator_id") is not None else None
    return creator_id, dict(entry)


def _build_creator_input(features: dict[str, Any], campaign: Mapping[str, Any]) -> dict[str, Any]:
    """Attach missing campaign context fields without mutating caller inputs."""
    combined = dict(features)
    if combined.get("campaign_objective") is None and campaign.get("objective") is not None:
        combined["campaign_objective"] = campaign.get("objective")
    if combined.get("campaign_target_category") is None and campaign.get("target_category") is not None:
        combined["campaign_target_category"] = campaign.get("target_category")
    if combined.get("campaign_target_region") is None and campaign.get("target_region") is not None:
        combined["campaign_target_region"] = campaign.get("target_region")
    if combined.get("audience_relevance_score") is None:
        relevance = _relevance_score(combined.get("niche"), combined.get("campaign_target_category"))
        if relevance is not None:
            combined["audience_relevance_score"] = relevance
    return combined


def predict_campaign_performance(
    campaign: Mapping[str, Any],
    creator_features_list: Sequence[Mapping[str, Any]],
    *,
    bundle: Mapping[str, Any] | None = None,
    model_path: str | Path | None = None,
    is_synthetic: bool | None = None,
) -> dict[str, Any]:
    """Predict campaign-level impressions, engagements, and engagement rate.

    Uses the existing M3.3 creator prediction model for each creator and
    aggregates pre-campaign baseline reach estimates (``avg_views * deliverables_count``).
    """
    if not isinstance(campaign, Mapping):
        raise ValueError("campaign must be a mapping.")
    if not isinstance(creator_features_list, Sequence) or isinstance(creator_features_list, (str, bytes)):
        raise ValueError("creator_features_list must be a sequence of creator feature mappings.")

    loaded_bundle = load_creator_model_cached(model_path) if bundle is None else bundle
    warnings: list[str] = []

    campaign_id = str(campaign["campaign_id"]) if campaign.get("campaign_id") is not None else (
        str(campaign["id"]) if campaign.get("id") is not None else None
    )
    if campaign_id is None:
        warnings.append("Missing campaign_id.")

    budget_usd = _positive_number(campaign.get("budget_usd"))
    if campaign.get("budget_usd") is not None and budget_usd is None:
        warnings.append("Invalid or non-positive budget_usd; ignoring budget metrics.")
    duration_days = _parse_duration_days(campaign, warnings)

    uncertainty = loaded_bundle.get("uncertainty") or loaded_bundle.get("evaluation", {}).get("uncertainty")
    residual_std_error: float | None = None
    uncertainty_method: str | None = None
    interval_z = 1.96
    if isinstance(uncertainty, Mapping):
        raw_rse = _non_negative_number(uncertainty.get("residual_std_error"))
        raw_z = _positive_number(uncertainty.get("z_score"))
        if raw_rse is not None:
            residual_std_error = raw_rse
            uncertainty_method = str(uncertainty.get("method") or "residual_std_error")
            if raw_z is not None:
                interval_z = raw_z
    rate_margin = (interval_z * residual_std_error) if residual_std_error is not None else None

    total_fees_input = _non_negative_number(campaign.get("total_estimated_creator_fees_usd"))
    creator_predictions: list[dict[str, Any]] = []
    expected_impressions_values: list[float] = []
    expected_engagements_values: list[float] = []
    expected_engagements_low_values: list[float] = []
    expected_engagements_high_values: list[float] = []
    predicted_rates_all: list[float] = []
    predicted_rates_low_all: list[float] = []
    predicted_rates_high_all: list[float] = []
    summed_creator_fees = 0.0
    creator_fee_count = 0
    followers_values: list[float] = []
    trust_values: list[float] = []
    relevance_values: list[float] = []

    for idx, entry in enumerate(creator_features_list):
        creator_id, raw_features = _unpack_creator_entry(entry, idx)
        combined = _build_creator_input(raw_features, campaign)

        raw_value, _bundle = predict_creator_performance_raw(combined, bundle=loaded_bundle)
        raw_rate = _finite_number(raw_value)
        if raw_rate is None:
            warnings.append(f"Non-finite creator prediction for entry {idx}; skipped.")
            continue

        clipped_rate = min(1.0, max(0.0, raw_rate))
        was_clipped = clipped_rate != raw_rate
        if was_clipped:
            warnings.append(
                f"Predicted engagement rate for creator {creator_id or idx} was clipped "
                f"from {raw_rate:.4f} to {clipped_rate:.4f}."
            )
        predicted_rates_all.append(clipped_rate)
        rate_low: float | None = None
        rate_high: float | None = None
        if rate_margin is not None:
            rate_low = min(1.0, max(0.0, clipped_rate - rate_margin))
            rate_high = min(1.0, max(0.0, clipped_rate + rate_margin))
            predicted_rates_low_all.append(rate_low)
            predicted_rates_high_all.append(rate_high)

        avg_views = _positive_number(combined.get("avg_views"))
        deliverables = _positive_number(combined.get("deliverables_count"))
        expected_impressions: float | None = None
        expected_engagements: float | None = None
        if avg_views is not None and deliverables is not None:
            expected_impressions = avg_views * deliverables * IMPRESSIONS_PER_VIEW_MULTIPLIER
            expected_engagements = expected_impressions * clipped_rate
            expected_impressions_values.append(expected_impressions)
            expected_engagements_values.append(expected_engagements)
            if rate_low is not None and rate_high is not None:
                expected_engagements_low_values.append(expected_impressions * rate_low)
                expected_engagements_high_values.append(expected_impressions * rate_high)
        else:
            warnings.append(
                f"Creator {creator_id or idx} missing valid avg_views or deliverables_count; "
                "excluded from impressions/engagements totals."
            )

        fee = _non_negative_number(combined.get("agreed_fee_usd"))
        if fee is None:
            fee = _non_negative_number(combined.get("estimated_fee_usd"))
        if fee is not None:
            summed_creator_fees += fee
            creator_fee_count += 1

        followers = _positive_number(combined.get("followers"))
        if followers is not None:
            followers_values.append(followers)
        trust = _non_negative_number(combined.get("trust_score"))
        if trust is not None:
            trust_values.append(trust)
        relevance = _non_negative_number(combined.get("audience_relevance_score"))
        if relevance is not None:
            relevance_values.append(relevance)

        creator_predictions.append({
            "creator_id": creator_id,
            "raw_predicted_engagement_rate": raw_rate,
            "predicted_engagement_rate": clipped_rate,
            "prediction_interval_low": rate_low,
            "prediction_interval_high": rate_high,
            "was_clipped": was_clipped,
            "avg_views": avg_views,
            "deliverables_count": deliverables,
            "expected_impressions": expected_impressions,
            "expected_engagements": expected_engagements,
            "fee_usd": fee,
        })

    if not creator_features_list:
        warnings.append("No creators provided for campaign prediction.")

    total_expected_impressions = sum(expected_impressions_values) if expected_impressions_values else None
    total_expected_engagements = sum(expected_engagements_values) if expected_engagements_values else None
    total_expected_engagements_low = (
        sum(expected_engagements_low_values) if expected_engagements_low_values else None
    )
    total_expected_engagements_high = (
        sum(expected_engagements_high_values) if expected_engagements_high_values else None
    )

    expected_engagement_rate_low: float | None = None
    expected_engagement_rate_high: float | None = None
    if total_expected_impressions is not None and total_expected_impressions > 0 and total_expected_engagements is not None:
        expected_engagement_rate: float | None = total_expected_engagements / total_expected_impressions
        rate_basis = "impressions_weighted"
        if total_expected_engagements_low is not None and total_expected_engagements_high is not None:
            expected_engagement_rate_low = total_expected_engagements_low / total_expected_impressions
            expected_engagement_rate_high = total_expected_engagements_high / total_expected_impressions
    elif predicted_rates_all:
        expected_engagement_rate = _mean(predicted_rates_all)
        rate_basis = "unweighted_creator_mean"
        if predicted_rates_low_all and predicted_rates_high_all:
            expected_engagement_rate_low = _mean(predicted_rates_low_all)
            expected_engagement_rate_high = _mean(predicted_rates_high_all)
    else:
        expected_engagement_rate = None
        rate_basis = "unavailable"

    uncertainty_note: str | None = None
    if residual_std_error is not None:
        uncertainty_note = (
            f"Engagement rate and engagements intervals use +/- {interval_z} * residual_std_error "
            f"({residual_std_error:.6f}, method={uncertainty_method}) clipped to [0, 1] per creator. "
            "Impressions are a deterministic heuristic (avg_views * deliverables_count * 2), "
            "not an ML prediction interval; conversions, EMV, and ROI are not predicted by ML."
        )

    total_fees_usd = total_fees_input if total_fees_input is not None else (
        summed_creator_fees if creator_fee_count else None
    )
    fee_to_budget_ratio = (
        total_fees_usd / budget_usd if total_fees_usd is not None and budget_usd is not None else None
    )
    if fee_to_budget_ratio is not None and fee_to_budget_ratio > 1.0:
        warnings.append("Estimated creator fees exceed campaign budget_usd.")

    expected_cpm_usd = (
        (total_fees_usd / total_expected_impressions) * 1000.0
        if total_fees_usd is not None and total_expected_impressions is not None and total_expected_impressions > 0
        else None
    )
    expected_cost_per_engagement_usd = (
        total_fees_usd / total_expected_engagements
        if total_fees_usd is not None and total_expected_engagements is not None and total_expected_engagements > 0
        else None
    )

    bundle_eval = loaded_bundle.get("evaluation", {})
    synthetic_flag = (
        bool(bundle_eval.get("is_synthetic", False)) if is_synthetic is None else bool(is_synthetic)
    )

    return {
        "campaign_id": campaign_id,
        "campaign_model_version": CAMPAIGN_MODEL_VERSION,
        "creator_model_version": str(loaded_bundle.get("model_version")),
        "is_preliminary": True,
        "is_synthetic": synthetic_flag,
        "impressions_formula": IMPRESSIONS_FORMULA,
        "rate_basis": rate_basis,
        "creator_count": len(creator_features_list),
        "predicted_creator_count": len(predicted_rates_all),
        "impressions_creator_count": len(expected_impressions_values),
        "expected_impressions": total_expected_impressions,
        "expected_engagements": total_expected_engagements,
        "expected_engagements_low": total_expected_engagements_low,
        "expected_engagements_high": total_expected_engagements_high,
        "expected_engagement_rate": expected_engagement_rate,
        "expected_engagement_rate_low": expected_engagement_rate_low,
        "expected_engagement_rate_high": expected_engagement_rate_high,
        "residual_std_error": residual_std_error,
        "uncertainty_method": uncertainty_method,
        "uncertainty_note": uncertainty_note,
        "expected_cpm_usd": expected_cpm_usd,
        "expected_cost_per_engagement_usd": expected_cost_per_engagement_usd,
        "campaign_context": {
            "budget_usd": budget_usd,
            "duration_days": duration_days,
            "objective": campaign.get("objective"),
            "target_category": campaign.get("target_category"),
            "target_region": campaign.get("target_region"),
            "target_platform": campaign.get("target_platform"),
            "total_estimated_creator_fees_usd": total_fees_usd,
            "fee_to_budget_ratio": fee_to_budget_ratio,
            "mean_followers": _mean(followers_values),
            "mean_trust_score": _mean(trust_values),
            "audience_relevance_score": _mean(relevance_values),
        },
        "creator_predictions": creator_predictions,
        "warnings": warnings,
    }


def predict_campaigns_from_dataset(
    dataset: Dataset | None = None,
    *,
    bundle: Mapping[str, Any] | None = None,
    model_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Predict pre-outcome performance for every campaign in a dataset bundle.

    Reuses M3.2 feature builders and the saved M3.3 model. ``campaign_results``
    are never accessed.
    """
    loaded_dataset = load_dataset() if dataset is None else dataset
    loaded_bundle = load_creator_model_cached(model_path) if bundle is None else bundle
    is_synthetic = bool(loaded_dataset.get("metadata", {}).get("is_synthetic", False))

    campaign_features_by_id = {
        str(row["campaign_id"]): row["features"]
        for row in build_campaign_prediction_features(loaded_dataset)
    }
    raw_campaigns_by_id = {
        str(row["id"]): row for row in loaded_dataset.get("campaigns", ())
    }
    creators_by_campaign: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in build_creator_prediction_features(loaded_dataset):
        creators_by_campaign[str(row["campaign_id"])].append(row)

    results: list[dict[str, Any]] = []
    for campaign_id, raw_campaign in raw_campaigns_by_id.items():
        campaign_info = dict(campaign_features_by_id.get(campaign_id, {}))
        campaign_info.update({
            "campaign_id": campaign_id,
            "start_date": raw_campaign.get("start_date"),
            "end_date": raw_campaign.get("end_date"),
        })
        results.append(
            predict_campaign_performance(
                campaign_info,
                creators_by_campaign.get(campaign_id, []),
                bundle=loaded_bundle,
                is_synthetic=is_synthetic,
            )
        )
    return results


def main() -> None:
    predictions = predict_campaigns_from_dataset()
    print(json.dumps(predictions, indent=2))


if __name__ == "__main__":
    main()
