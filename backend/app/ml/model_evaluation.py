"""Unified evaluation report for M3.3–M3.5 models and risk outputs (M3.6).

Reuses the existing saved M3.3 model bundle and M3.4/M3.5 functions without
training duplicate models or altering existing behavior. Final
``campaign_results`` targets are extracted separately solely for scoring and
are never passed into prediction or risk inputs.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from app.ml.campaign_model import predict_campaigns_from_dataset
from app.ml.creator_model import (
    DEFAULT_MODEL_PATH,
    MODEL_ARTIFACT_CONTRACT_VERSION,
    load_creator_model,
)
from app.ml.feature_engineering import (
    GENERATOR_DATASET_VERSION,
    Dataset,
    CREATOR_FEATURE_SCHEMA_VERSION,
    creator_feature_schema_fingerprint,
    load_dataset,
    load_generator_training_dataset,
)
from app.ml.risk_model import FACTOR_WEIGHTS, assess_campaign_risk

EVALUATION_VERSION = "m8-model-evaluation-v1"
MODEL_STATUS_PRELIMINARY = "PRELIMINARY_NOT_PRODUCTION_READY"


def _finite_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _summary_stats(values: Sequence[float]) -> dict[str, float | None]:
    if not values:
        return {"min": None, "max": None, "mean": None}
    return {
        "min": float(min(values)),
        "max": float(max(values)),
        "mean": float(sum(values) / len(values)),
    }


def compute_regression_metrics(
    y_true: Sequence[Any],
    y_pred: Sequence[Any],
) -> dict[str, int | float | None]:
    """Compute MAE, RMSE, and R² after dropping missing/non-finite pairs."""
    if len(y_true) != len(y_pred):
        raise ValueError(f"y_true and y_pred lengths must match ({len(y_true)} != {len(y_pred)}).")

    pairs: list[tuple[float, float]] = []
    n_skipped = 0
    for raw_true, raw_pred in zip(y_true, y_pred):
        actual = _finite_number(raw_true)
        predicted = _finite_number(raw_pred)
        if actual is None or predicted is None:
            n_skipped += 1
            continue
        pairs.append((actual, predicted))

    n_samples = len(pairs)
    if n_samples == 0:
        return {"n_samples": 0, "n_skipped": n_skipped, "mae": None, "rmse": None, "r2": None}

    abs_errors = [abs(actual - predicted) for actual, predicted in pairs]
    sq_errors = [(actual - predicted) ** 2 for actual, predicted in pairs]
    mae = sum(abs_errors) / n_samples
    rmse = math.sqrt(sum(sq_errors) / n_samples)

    r2: float | None = None
    if n_samples >= 2:
        mean_actual = sum(actual for actual, _ in pairs) / n_samples
        ss_tot = sum((actual - mean_actual) ** 2 for actual, _ in pairs)
        if ss_tot > 0.0:
            r2 = 1.0 - (sum(sq_errors) / ss_tot)

    return {
        "n_samples": n_samples,
        "n_skipped": n_skipped,
        "mae": float(mae),
        "rmse": float(rmse),
        "r2": float(r2) if r2 is not None else None,
    }


def compare_against_baseline(
    model_metrics: Mapping[str, Any],
    baseline_metrics: Mapping[str, Any],
) -> dict[str, float | bool | None]:
    """Compare regression metrics of a trained model against its baseline."""
    m_mae = _finite_number(model_metrics.get("mae"))
    b_mae = _finite_number(baseline_metrics.get("mae"))
    m_rmse = _finite_number(model_metrics.get("rmse"))
    b_rmse = _finite_number(baseline_metrics.get("rmse"))
    m_r2 = _finite_number(model_metrics.get("r2"))
    b_r2 = _finite_number(baseline_metrics.get("r2"))

    mae_delta = (m_mae - b_mae) if m_mae is not None and b_mae is not None else None
    rmse_delta = (m_rmse - b_rmse) if m_rmse is not None and b_rmse is not None else None
    r2_delta = (m_r2 - b_r2) if m_r2 is not None and b_r2 is not None else None

    mae_improvement_pct = (
        ((b_mae - m_mae) / b_mae) * 100.0
        if m_mae is not None and b_mae is not None and b_mae > 0
        else None
    )
    rmse_improvement_pct = (
        ((b_rmse - m_rmse) / b_rmse) * 100.0
        if m_rmse is not None and b_rmse is not None and b_rmse > 0
        else None
    )

    return {
        "mae_delta": mae_delta,
        "rmse_delta": rmse_delta,
        "r2_delta": r2_delta,
        "mae_improvement_pct": mae_improvement_pct,
        "rmse_improvement_pct": rmse_improvement_pct,
        "beats_baseline_mae": (m_mae < b_mae) if m_mae is not None and b_mae is not None else None,
        "beats_baseline_rmse": (m_rmse < b_rmse) if m_rmse is not None and b_rmse is not None else None,
        "beats_baseline_r2": (m_r2 > b_r2) if m_r2 is not None and b_r2 is not None else None,
    }


def evaluate_creator_model(
    bundle: Mapping[str, Any] | None = None,
    *,
    model_path: str | Path = DEFAULT_MODEL_PATH,
) -> dict[str, Any]:
    """Evaluate the saved M3.3 creator prediction model against its mean baseline.

    Does not retrain the model; verifies holdout metrics directly from stored
    test predictions and summarizes the saved campaign-grouped CV results.
    """
    loaded_bundle = load_creator_model(model_path) if bundle is None else bundle
    evaluation = loaded_bundle.get("evaluation", {})
    holdout = evaluation.get("holdout", {})
    test_preds = holdout.get("test_predictions", [])

    y_true = [row.get("actual") for row in test_preds]
    y_model = [
        row.get("selected_predicted") if "selected_predicted" in row else row.get("ridge_predicted")
        for row in test_preds
    ]
    y_baseline = [row.get("baseline_predicted") for row in test_preds]

    holdout_model_metrics = compute_regression_metrics(y_true, y_model)
    holdout_baseline_metrics = compute_regression_metrics(y_true, y_baseline)
    holdout_comparison = compare_against_baseline(holdout_model_metrics, holdout_baseline_metrics)

    group_cv = evaluation.get("campaign_group_cv")
    group_cv_summary: dict[str, Any] | None = None
    selected_key = loaded_bundle.get("selected_model_key", "ridge")
    if isinstance(group_cv, Mapping):
        cv_key = "overall_xgboost" if selected_key == "xgboost" and "overall_xgboost" in group_cv else "overall_ridge"
        cv_model = group_cv.get(cv_key, {})
        cv_baseline = group_cv.get("overall_baseline", {})
        group_cv_summary = {
            "n_splits": group_cv.get("n_splits"),
            "baseline": cv_baseline,
            "model": cv_model,
            "comparison_vs_baseline": compare_against_baseline(cv_model, cv_baseline),
        }
        if "overall_ridge" in group_cv:
            group_cv_summary["ridge"] = group_cv.get("overall_ridge")
        if "overall_xgboost" in group_cv:
            group_cv_summary["xgboost"] = group_cv.get("overall_xgboost")

    is_synthetic = bool(evaluation.get("is_synthetic", False))
    return {
        "model_version": loaded_bundle.get("model_version"),
        "artifact_contract_version": loaded_bundle.get("artifact_contract_version"),
        "feature_schema_version": loaded_bundle.get("feature_schema_version"),
        "feature_schema_fingerprint": loaded_bundle.get("feature_schema_fingerprint"),
        "training_provenance": loaded_bundle.get("training_provenance"),
        "algorithm": loaded_bundle.get("algorithm"),
        "baseline_algorithm": loaded_bundle.get("baseline_algorithm"),
        "target_name": loaded_bundle.get("target_name"),
        "target_definition": loaded_bundle.get("target_definition"),
        "evaluation_data_type": "synthetic" if is_synthetic else "real",
        "is_synthetic": is_synthetic,
        "sample_sizes": {
            "total": evaluation.get("n_total"),
            "train": evaluation.get("n_train"),
            "test": evaluation.get("n_test"),
            "encoded_features": evaluation.get("n_features_encoded"),
        },
        "holdout": {
            "train_metrics": holdout.get("selected_train", holdout.get("ridge_train")),
            "baseline_train_metrics": holdout.get("baseline_train"),
            "test_metrics": holdout_model_metrics,
            "baseline_test_metrics": holdout_baseline_metrics,
            "comparison_vs_baseline": holdout_comparison,
            "test_predictions": test_preds,
        },
        "campaign_group_cv": group_cv_summary,
        "model_comparison": evaluation.get("model_comparison"),
        "uncertainty": loaded_bundle.get("uncertainty") or evaluation.get("uncertainty"),
        "split_strategy": evaluation.get("split_strategy"),
        "residual_diagnostics": evaluation.get("residual_diagnostics"),
        "feature_importance": evaluation.get("feature_importance"),
        "dataset_version": evaluation.get("dataset_version"),
    }


def _extract_campaign_actuals(dataset: Dataset) -> dict[str, dict[str, Any]]:
    """Aggregate final ``campaign_results`` strictly for post-prediction evaluation."""
    part_to_campaign: dict[str, str] = {}
    participations_by_campaign: dict[str, int] = defaultdict(int)
    for participation in dataset.get("campaign_participations", ()):
        campaign_id = str(participation.get("campaign_id"))
        part_to_campaign[str(participation.get("id"))] = campaign_id
        participations_by_campaign[campaign_id] += 1

    impressions_by_campaign: dict[str, list[float]] = defaultdict(list)
    engagements_by_campaign: dict[str, list[float]] = defaultdict(list)
    final_counts: dict[str, int] = defaultdict(int)

    for result in dataset.get("campaign_results", ()):
        if not result.get("is_final"):
            continue
        campaign_id = part_to_campaign.get(str(result.get("participation_id")))
        if campaign_id is None:
            continue
        impressions = _finite_number(result.get("impressions"))
        engagements = _finite_number(result.get("engagements"))
        if impressions is None or engagements is None or impressions < 0 or engagements < 0:
            continue
        final_counts[campaign_id] += 1
        impressions_by_campaign[campaign_id].append(impressions)
        engagements_by_campaign[campaign_id].append(engagements)

    actuals: dict[str, dict[str, Any]] = {}
    for campaign_id in final_counts:
        total_impressions = sum(impressions_by_campaign[campaign_id])
        total_engagements = sum(engagements_by_campaign[campaign_id])
        actual_rate = (total_engagements / total_impressions) if total_impressions > 0 else None
        actuals[campaign_id] = {
            "actual_impressions": float(total_impressions),
            "actual_engagements": float(total_engagements),
            "actual_engagement_rate": float(actual_rate) if actual_rate is not None else None,
            "n_final_results": final_counts[campaign_id],
            "n_participations": participations_by_campaign[campaign_id],
        }
    return actuals


def evaluate_campaign_predictions(
    dataset: Dataset | None = None,
    *,
    bundle: Mapping[str, Any] | None = None,
    model_path: str | Path = DEFAULT_MODEL_PATH,
    predictions: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Score M3.4 pre-outcome campaign predictions against separately loaded actuals."""
    loaded_bundle = load_creator_model(model_path) if bundle is None else bundle
    if dataset is not None:
        loaded_dataset = dataset
    elif loaded_bundle.get("evaluation", {}).get("dataset_version") == GENERATOR_DATASET_VERSION:
        loaded_dataset = load_generator_training_dataset()
    else:
        loaded_dataset = load_dataset()
    campaign_predictions = (
        list(predictions)
        if predictions is not None
        else predict_campaigns_from_dataset(loaded_dataset, bundle=loaded_bundle)
    )
    actuals_by_id = _extract_campaign_actuals(loaded_dataset)

    train_creator_ids = set(
        loaded_bundle.get("evaluation", {}).get("holdout", {}).get("train_creator_ids", ())
    )

    per_campaign: list[dict[str, Any]] = []
    impr_true: list[Any] = []
    impr_pred: list[Any] = []
    eng_true: list[Any] = []
    eng_pred: list[Any] = []
    rate_true: list[Any] = []
    rate_pred: list[Any] = []

    for pred in campaign_predictions:
        campaign_id = str(pred.get("campaign_id"))
        actual = actuals_by_id.get(campaign_id)
        creator_ids = [
            str(item.get("creator_id"))
            for item in pred.get("creator_predictions", ())
            if item.get("creator_id") is not None
        ]
        in_sample_overlap = sum(1 for cid in creator_ids if cid in train_creator_ids)

        if actual is not None:
            impr_true.append(actual["actual_impressions"])
            impr_pred.append(pred.get("expected_impressions"))
            eng_true.append(actual["actual_engagements"])
            eng_pred.append(pred.get("expected_engagements"))
            rate_true.append(actual["actual_engagement_rate"])
            rate_pred.append(pred.get("expected_engagement_rate"))

        per_campaign.append({
            "campaign_id": campaign_id,
            "has_final_targets": actual is not None,
            "in_sample_creator_overlap": in_sample_overlap,
            "creator_count": pred.get("creator_count"),
            "predicted_impressions": pred.get("expected_impressions"),
            "actual_impressions": actual["actual_impressions"] if actual else None,
            "predicted_engagements": pred.get("expected_engagements"),
            "actual_engagements": actual["actual_engagements"] if actual else None,
            "predicted_engagement_rate": pred.get("expected_engagement_rate"),
            "actual_engagement_rate": actual["actual_engagement_rate"] if actual else None,
            "impressions_error": (
                pred["expected_impressions"] - actual["actual_impressions"]
                if actual and _finite_number(pred.get("expected_impressions")) is not None
                else None
            ),
            "engagements_error": (
                pred["expected_engagements"] - actual["actual_engagements"]
                if actual and _finite_number(pred.get("expected_engagements")) is not None
                else None
            ),
            "engagement_rate_error": (
                pred["expected_engagement_rate"] - actual["actual_engagement_rate"]
                if actual
                and actual["actual_engagement_rate"] is not None
                and _finite_number(pred.get("expected_engagement_rate")) is not None
                else None
            ),
        })

    return {
        "campaign_count": len(campaign_predictions),
        "campaigns_with_final_targets": sum(1 for row in per_campaign if row["has_final_targets"]),
        "metrics": {
            "impressions": compute_regression_metrics(impr_true, impr_pred),
            "engagements": compute_regression_metrics(eng_true, eng_pred),
            "engagement_rate": compute_regression_metrics(rate_true, rate_pred),
        },
        "per_campaign": per_campaign,
        "note": (
            "Campaign-level predictions use pre-campaign avg_views * deliverables_count "
            "(without reading final outcomes or synthetic generator multipliers). "
            "Some creators overlap with M3.3 training rows."
        ),
    }


def summarize_risk_assessments(risk_results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Summarize M3.5 risk levels, ceiling flags, and per-factor score distributions."""
    level_distribution = {"LOW": 0, "MEDIUM": 0, "HIGH": 0}
    overall_scores: list[float] = []
    exceeds_ceiling_count = 0
    within_ceiling_count = 0

    factor_names = list(FACTOR_WEIGHTS.keys())
    factor_scores: dict[str, list[float]] = {name: [] for name in factor_names}
    factor_levels: dict[str, dict[str, int]] = {
        name: {"LOW": 0, "MEDIUM": 0, "HIGH": 0} for name in factor_names
    }
    factor_assessed: dict[str, int] = {name: 0 for name in factor_names}
    factor_insufficient: dict[str, int] = {name: 0 for name in factor_names}
    campaign_summaries: list[dict[str, Any]] = []

    for result in risk_results:
        level = result.get("overall_risk_level")
        if level in level_distribution:
            level_distribution[level] += 1
        overall_score = _finite_number(result.get("overall_risk_score"))
        if overall_score is not None:
            overall_scores.append(overall_score)
        if result.get("exceeds_risk_ceiling") is True:
            exceeds_ceiling_count += 1
        elif result.get("exceeds_risk_ceiling") is False:
            within_ceiling_count += 1

        factors = result.get("risk_factors", {})
        compact_factors: dict[str, dict[str, Any]] = {}
        for name in factor_names:
            factor = factors.get(name, {}) if isinstance(factors, Mapping) else {}
            if not isinstance(factor, Mapping):
                continue
            score = _finite_number(factor.get("score"))
            f_level = factor.get("level")
            status = factor.get("status")
            if score is not None:
                factor_scores[name].append(score)
            if f_level in factor_levels[name]:
                factor_levels[name][f_level] += 1
            if status == "assessed":
                factor_assessed[name] += 1
            elif status == "insufficient_data":
                factor_insufficient[name] += 1
            compact_factors[name] = {"score": score, "level": f_level, "status": status}

        campaign_summaries.append({
            "campaign_id": result.get("campaign_id"),
            "overall_risk_score": overall_score,
            "overall_risk_level": level,
            "exceeds_risk_ceiling": result.get("exceeds_risk_ceiling"),
            "factors": compact_factors,
        })

    factor_summaries = {
        name: {
            "weight": FACTOR_WEIGHTS[name],
            "n_assessed": factor_assessed[name],
            "n_insufficient_data": factor_insufficient[name],
            "level_distribution": factor_levels[name],
            "score_stats": _summary_stats(factor_scores[name]),
        }
        for name in factor_names
    }

    return {
        "n_campaigns": len(risk_results),
        "risk_level_distribution": level_distribution,
        "overall_risk_score_stats": _summary_stats(overall_scores),
        "exceeds_risk_ceiling_count": exceeds_ceiling_count,
        "within_risk_ceiling_count": within_ceiling_count,
        "factor_summaries": factor_summaries,
        "campaigns": campaign_summaries,
    }


def generate_evaluation_report(
    dataset: Dataset | None = None,
    *,
    bundle: Mapping[str, Any] | None = None,
    model_path: str | Path = DEFAULT_MODEL_PATH,
) -> dict[str, Any]:
    """Build a structured M3.6 evaluation report covering M3.3, M3.4, and M3.5."""
    loaded_bundle = load_creator_model(model_path) if bundle is None else bundle
    if dataset is not None:
        loaded_dataset = dataset
    elif loaded_bundle.get("evaluation", {}).get("dataset_version") == GENERATOR_DATASET_VERSION:
        loaded_dataset = load_generator_training_dataset()
    else:
        loaded_dataset = load_dataset()

    predictions = predict_campaigns_from_dataset(loaded_dataset, bundle=loaded_bundle)
    ceilings_by_id = {
        str(campaign["id"]): campaign.get("risk_ceiling")
        for campaign in loaded_dataset.get("campaigns", ())
    }
    risk_results = [
        assess_campaign_risk(prediction, risk_ceiling=ceilings_by_id.get(str(prediction.get("campaign_id"))))
        for prediction in predictions
    ]

    creator_eval = evaluate_creator_model(loaded_bundle)
    campaign_eval = evaluate_campaign_predictions(
        loaded_dataset,
        bundle=loaded_bundle,
        predictions=predictions,
    )
    risk_summary = summarize_risk_assessments(risk_results)

    is_synthetic = bool(
        loaded_dataset.get("metadata", {}).get("is_synthetic", False)
        or loaded_bundle.get("evaluation", {}).get("is_synthetic", False)
    )
    return {
        "evaluation_version": EVALUATION_VERSION,
        "artifact_contract_version": MODEL_ARTIFACT_CONTRACT_VERSION,
        "feature_schema_version": CREATOR_FEATURE_SCHEMA_VERSION,
        "feature_schema_fingerprint": creator_feature_schema_fingerprint(),
        "training_provenance": loaded_bundle.get("training_provenance"),
        "dataset_version": loaded_dataset.get("metadata", {}).get("dataset_version"),
        "data_mode": "synthetic" if is_synthetic else "real",
        "is_synthetic": is_synthetic,
        "is_preliminary": True,
        "is_production_ready": False,
        "model_status": MODEL_STATUS_PRELIMINARY,
        "sample_sizes": {
            "creator_total": creator_eval["sample_sizes"]["total"],
            "creator_train": creator_eval["sample_sizes"]["train"],
            "creator_test": creator_eval["sample_sizes"]["test"],
            "campaigns_total": campaign_eval["campaign_count"],
            "campaigns_with_final_targets": campaign_eval["campaigns_with_final_targets"],
        },
        "leakage_controls": {
            "creator_model_preprocessing": "Fit strictly on training split (and per fold in GroupKFold).",
            "campaign_predictions_use_outcomes": False,
            "risk_assessment_uses_outcomes": False,
            "targets_joined_only_for_scoring": True,
        },
        "creator_model_evaluation": creator_eval,
        "campaign_prediction_evaluation": campaign_eval,
        "risk_assessment_summary": risk_summary,
        "limitations": [
            "Synthetic-data evaluation only; metrics do not represent real-world model accuracy.",
            (
                f"Creator holdout uses {creator_eval['sample_sizes']['test']} rows from "
                f"{creator_eval['sample_sizes']['total']} examples and "
                f"{creator_eval['sample_sizes']['encoded_features']} encoded features."
            ),
            "Campaign-level evaluation overlaps with creators seen during M3.3 training.",
            "M3.5 risk thresholds are uncalibrated preliminary heuristics, not learned from historical losses.",
            "Model status is PRELIMINARY_NOT_PRODUCTION_READY until retrained and evaluated on real data.",
        ],
    }


def main() -> None:
    print(json.dumps(generate_evaluation_report(), indent=2))


if __name__ == "__main__":
    main()
