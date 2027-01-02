"""ML prediction, risk assessment, and evaluation summary endpoints (M3.7)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.v1.auth_deps import compute_rate_limit, get_current_principal
from app.core.errors import BadRequestError, ServiceUnavailableError
from app.ml.creator_history import (
    get_optional_db,
    resolve_campaign_start,
    safe_enrich_creator_inputs,
)
from app.ml.campaign_model import predict_campaign_performance
from app.ml.creator_model import (
    DEFAULT_MODEL_PATH,
    ModelArtifactCompatibilityError,
    load_creator_model,
    model_artifact_cache_key,
    predict_creator_performance,
)
from app.ml.model_evaluation import generate_evaluation_report
from app.ml.risk_model import assess_campaign_risk
from app.schemas.ml import (
    CampaignPredictionRequest,
    CampaignPredictionResponse,
    CampaignRiskResponse,
    CreatorPredictionRequest,
    CreatorPredictionResponse,
    ModelEvaluationSummaryResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/ml",
    tags=["ml"],
    dependencies=[Depends(get_current_principal)],
)


def _resolve_model_path(request: Request) -> Path:
    configured = getattr(request.app.state, "ml_model_path", None)
    return Path(configured) if configured is not None else DEFAULT_MODEL_PATH


def _load_model_bundle_safely(request: Request) -> dict[str, Any]:
    """Load and cache the saved M3.3 model bundle without leaking file paths."""
    model_path = _resolve_model_path(request)
    try:
        stat = model_path.stat()
    except FileNotFoundError as exc:
        logger.warning("ML model artifact missing.")
        raise ServiceUnavailableError(
            "Creator prediction model artifact is not available.",
            code="MODEL_ARTIFACT_MISSING",
        ) from exc
    except OSError as exc:
        logger.warning("ML model artifact inaccessible type=%s", type(exc).__name__)
        raise ServiceUnavailableError(
            "Creator prediction model artifact could not be accessed.",
            code="MODEL_ARTIFACT_UNAVAILABLE",
        ) from exc

    try:
        cache_key = model_artifact_cache_key(model_path)
    except OSError as exc:
        logger.warning("ML model metadata inaccessible type=%s", type(exc).__name__)
        raise ServiceUnavailableError(
            "Creator prediction model metadata could not be accessed.",
            code="MODEL_ARTIFACT_UNAVAILABLE",
        ) from exc
    cached = getattr(request.app.state, "_ml_bundle_cache", None)
    if cached is not None and cached[0] == cache_key:
        return cached[1]

    try:
        bundle = load_creator_model(model_path)
    except FileNotFoundError as exc:
        logger.warning("ML model artifact missing during load.")
        raise ServiceUnavailableError(
            "Creator prediction model artifact is not available.",
            code="MODEL_ARTIFACT_MISSING",
        ) from exc
    except ModelArtifactCompatibilityError as exc:
        logger.error("ML model artifact is incompatible type=%s", type(exc).__name__)
        raise ServiceUnavailableError(
            "Creator prediction model artifact is incompatible with the current feature contract.",
            code="MODEL_ARTIFACT_INCOMPATIBLE",
        ) from exc
    except Exception as exc:
        logger.error("Failed to load ML model artifact type=%s", type(exc).__name__)
        raise ServiceUnavailableError(
            "Creator prediction model artifact could not be loaded.",
            code="MODEL_ARTIFACT_INVALID",
        ) from exc

    request.app.state._ml_bundle_cache = (cache_key, bundle)
    return bundle


def _enrich_campaign_creators(
    db: Session | None,
    payload: CampaignPredictionRequest,
) -> list[dict[str, Any]]:
    """Apply the same point-in-time history and snapshot enrichment to M3.4 consumers."""
    target_start = resolve_campaign_start(
        db,
        explicit_start=payload.campaign.start_date,
        campaign_id=payload.campaign.campaign_id,
    )
    return safe_enrich_creator_inputs(
        db,
        [creator.model_dump(mode="python", exclude_none=True) for creator in payload.creators],
        target_start=target_start,
        target_campaign_id=payload.campaign.campaign_id,
    )


def _sanitize_evaluation_report(report: dict[str, Any]) -> dict[str, Any]:
    """Remove raw entity IDs and internal details before exposing via HTTP."""
    creator_eval = report.get("creator_model_evaluation", {})
    holdout = creator_eval.get("holdout", {})
    group_cv = creator_eval.get("campaign_group_cv")
    campaign_eval = report.get("campaign_prediction_evaluation", {})
    risk_summary = report.get("risk_assessment_summary", {})

    sanitized_creator_model: dict[str, Any] = {
        "model_version": creator_eval.get("model_version"),
        "artifact_contract_version": creator_eval.get("artifact_contract_version"),
        "feature_schema_version": creator_eval.get("feature_schema_version"),
        "feature_schema_fingerprint": creator_eval.get("feature_schema_fingerprint"),
        "training_provenance": creator_eval.get("training_provenance"),
        "algorithm": creator_eval.get("algorithm"),
        "baseline_algorithm": creator_eval.get("baseline_algorithm"),
        "target_name": creator_eval.get("target_name"),
        "evaluation_data_type": creator_eval.get("evaluation_data_type"),
        "sample_sizes": creator_eval.get("sample_sizes"),
        "holdout": {
            "test_metrics": holdout.get("test_metrics"),
            "baseline_test_metrics": holdout.get("baseline_test_metrics"),
            "comparison_vs_baseline": holdout.get("comparison_vs_baseline"),
        },
        "campaign_group_cv": group_cv,
        "model_comparison": creator_eval.get("model_comparison"),
        "uncertainty": creator_eval.get("uncertainty"),
        "split_strategy": creator_eval.get("split_strategy"),
        "residual_diagnostics": creator_eval.get("residual_diagnostics"),
        "feature_importance": creator_eval.get("feature_importance"),
        "dataset_version": creator_eval.get("dataset_version"),
    }
    sanitized_campaign_eval: dict[str, Any] = {
        "campaign_count": campaign_eval.get("campaign_count"),
        "campaigns_with_final_targets": campaign_eval.get("campaigns_with_final_targets"),
        "metrics": campaign_eval.get("metrics"),
        "note": campaign_eval.get("note"),
    }
    sanitized_risk_summary: dict[str, Any] = {
        "n_campaigns": risk_summary.get("n_campaigns"),
        "risk_level_distribution": risk_summary.get("risk_level_distribution"),
        "overall_risk_score_stats": risk_summary.get("overall_risk_score_stats"),
        "exceeds_risk_ceiling_count": risk_summary.get("exceeds_risk_ceiling_count"),
        "within_risk_ceiling_count": risk_summary.get("within_risk_ceiling_count"),
        "factor_summaries": risk_summary.get("factor_summaries"),
    }

    return {
        "evaluation_version": report["evaluation_version"],
        "data_mode": report["data_mode"],
        "is_synthetic": report["is_synthetic"],
        "is_preliminary": report["is_preliminary"],
        "is_production_ready": report["is_production_ready"],
        "model_status": report["model_status"],
        "sample_sizes": report["sample_sizes"],
        "leakage_controls": report["leakage_controls"],
        "creator_model": sanitized_creator_model,
        "campaign_prediction": sanitized_campaign_eval,
        "risk_summary": sanitized_risk_summary,
        "limitations": report["limitations"],
    }


@router.post(
    "/predict/creator",
    response_model=CreatorPredictionResponse,
    dependencies=[Depends(compute_rate_limit("ml_predict_creator"))],
    summary="Predict creator campaign engagement rate (preliminary)",
    description=(
        "Uses the saved M3.3 winning regression model (Ridge vs XGBoost comparison) "
        "on pre-campaign creator features, with validation-set residual standard error "
        "prediction intervals. Predictions from the synthetic baseline model are preliminary."
    ),
)
def predict_creator(
    payload: CreatorPredictionRequest,
    request: Request,
    db: Session | None = Depends(get_optional_db),
) -> CreatorPredictionResponse:
    """Predict ``campaign_engagement_rate`` for a single creator feature payload."""
    bundle = _load_model_bundle_safely(request)
    target_start = resolve_campaign_start(
        db,
        explicit_start=payload.as_of_date,
        campaign_id=payload.campaign_id,
    )
    features = safe_enrich_creator_inputs(
        db,
        [payload.model_dump(mode="python", exclude_none=True)],
        target_start=target_start,
        target_campaign_id=payload.campaign_id,
    )[0]
    try:
        result = predict_creator_performance(features, bundle=bundle)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc

    is_synthetic = bool(bundle.get("evaluation", {}).get("is_synthetic", False))
    return CreatorPredictionResponse(
        target=result["target"],
        predicted_value=result["predicted_value"],
        model_version=result["model_version"],
        algorithm=result.get("algorithm"),
        is_preliminary=True,
        is_synthetic=is_synthetic,
        prediction_interval_low=result.get("prediction_interval_low"),
        prediction_interval_high=result.get("prediction_interval_high"),
        residual_std_error=result.get("residual_std_error"),
        uncertainty_method=result.get("uncertainty_method"),
    )


@router.post(
    "/predict/campaign",
    response_model=CampaignPredictionResponse,
    dependencies=[Depends(compute_rate_limit("ml_predict_campaign"))],
    summary="Predict campaign engagement and impressions (preliminary)",
    description=(
        "Combines M3.3 creator predictions with pre-campaign metadata via M3.4. "
        "Final campaign outcomes are not accepted."
    ),
)
def predict_campaign(
    payload: CampaignPredictionRequest,
    request: Request,
    db: Session | None = Depends(get_optional_db),
) -> CampaignPredictionResponse:
    """Predict campaign-level expected impressions, engagements, and engagement rate."""
    bundle = _load_model_bundle_safely(request)
    campaign_dict = payload.campaign.model_dump(mode="json", exclude_none=True)
    creator_dicts = _enrich_campaign_creators(db, payload)
    try:
        result = predict_campaign_performance(campaign_dict, creator_dicts, bundle=bundle)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc

    return CampaignPredictionResponse(**result)


@router.post(
    "/assess/risk",
    response_model=CampaignRiskResponse,
    dependencies=[Depends(compute_rate_limit("ml_assess_risk"))],
    summary="Assess campaign risk (preliminary heuristic)",
    description=(
        "Runs M3.4 campaign prediction followed by M3.5 heuristic risk assessment. "
        "Returns overall risk level, score, factor breakdown, and explanations."
    ),
)
def assess_risk(
    payload: CampaignPredictionRequest,
    request: Request,
    db: Session | None = Depends(get_optional_db),
) -> CampaignRiskResponse:
    """Assess pre-outcome campaign risk across budget, engagement, sufficiency, and concentration."""
    bundle = _load_model_bundle_safely(request)
    campaign_dict = payload.campaign.model_dump(mode="json", exclude_none=True)
    creator_dicts = _enrich_campaign_creators(db, payload)
    try:
        prediction = predict_campaign_performance(campaign_dict, creator_dicts, bundle=bundle)
        risk = assess_campaign_risk(prediction, risk_ceiling=payload.campaign.risk_ceiling)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc

    return CampaignRiskResponse(**risk)


@router.get(
    "/evaluation/summary",
    response_model=ModelEvaluationSummaryResponse,
    summary="Get sanitized ML evaluation summary",
    description=(
        "Returns preliminary M3.6 evaluation metrics, baseline comparisons, risk summary, "
        "sample sizes, and limitations without exposing internal IDs or file paths."
    ),
)
def get_evaluation_summary(request: Request) -> ModelEvaluationSummaryResponse:
    """Return a safe summary of M3.3–M3.5 evaluation results."""
    bundle = _load_model_bundle_safely(request)
    try:
        report = generate_evaluation_report(bundle=bundle)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc

    return ModelEvaluationSummaryResponse(**_sanitize_evaluation_report(report))
