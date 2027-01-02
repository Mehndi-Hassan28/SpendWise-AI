"""Leakage-aware creator performance regression models (M3.3: Ridge vs XGBoost).

Reuses the M3.1 synthetic dataset and M3.2 feature engineering pipeline.
Compares ``StandardScaler + Ridge`` against ``XGBRegressor`` (when installed)
and a ``DummyRegressor(strategy='mean')`` baseline on the exact same
splits/folds, saves the winning model bundle, and stores validation-set
residual standard error for honest symmetric prediction intervals.

The dataset is very small and synthetic, so outputs are for pipeline validation
only and must not be treated as production-grade predictions.
"""

from __future__ import annotations

import json
import math
import threading
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.dummy import DummyRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import GroupKFold, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.ml.feature_engineering import (
    CREATOR_FEATURE_SCHEMA_VERSION,
    Dataset,
    TabularPreprocessor,
    build_creator_model_features,
    build_creator_prediction_features,
    creator_preprocessor,
    creator_feature_schema_fingerprint,
    creator_feature_schema_manifest,
    expanded_creator_feature_names,
    load_generator_training_dataset,
)

try:
    import xgboost as xgb
    from xgboost import XGBRegressor

    HAS_XGBOOST = True
    _XGBOOST_VERSION: str | None = getattr(xgb, "__version__", None)
except ImportError:  # pragma: no cover - exercised only when optional dependency absent
    xgb = None  # type: ignore[assignment]
    XGBRegressor = None  # type: ignore[assignment,misc]
    HAS_XGBOOST = False
    _XGBOOST_VERSION = None

RIDGE_MODEL_VERSION = "m3.3-creator-ridge-v1"
XGBOOST_MODEL_VERSION = "m3.3-creator-xgboost-v1"
MODEL_VERSION = RIDGE_MODEL_VERSION
MODEL_ARTIFACT_CONTRACT_VERSION = "m8-creator-model-artifact-v1"
TARGET_NAME = "campaign_engagement_rate"
TARGET_DEFINITION = "engagements / impressions from final campaign_results"
RANDOM_STATE = 42
DEFAULT_ALPHA = 1.0
DEFAULT_TEST_SIZE = 0.25
PREDICTION_INTERVAL_Z = 1.96

DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[2] / "models" / "creator_performance_v1.joblib"
DEFAULT_METADATA_PATH = Path(__file__).resolve().parents[2] / "models" / "creator_performance_v1.meta.json"


class ModelArtifactCompatibilityError(ValueError):
    """Raised when model bytes, metadata, or feature schema do not share M8 contract."""


def training_provenance(
    dataset_metadata: Mapping[str, Any],
    *,
    training_config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Select reproducible, non-secret provenance values from dataset metadata."""
    return {
        "dataset_name": dataset_metadata.get("dataset_name"),
        "dataset_version": dataset_metadata.get("dataset_version"),
        "data_mode": dataset_metadata.get("data_mode"),
        "is_synthetic": bool(dataset_metadata.get("is_synthetic", False)),
        "random_seed": dataset_metadata.get("random_seed"),
        "seed_version": dataset_metadata.get("seed_version"),
        "dataset_as_of": dataset_metadata.get("dataset_as_of"),
        "dataset_generation": {
            "generator": (
                "app.db.seed.generator.generate_synthetic_dataset"
                if dataset_metadata.get("dataset_version") == "m2.1-generator-synthetic-v1"
                else None
            ),
            "random_seed": dataset_metadata.get("random_seed"),
            "seed_version": dataset_metadata.get("seed_version"),
            "dataset_as_of": dataset_metadata.get("dataset_as_of"),
        },
        "training_config": dict(training_config or {}),
    }


def _normalize_json_value(value: Any) -> Any:
    return json.loads(json.dumps(value, sort_keys=True, default=str))


def validate_creator_model_bundle(bundle: Mapping[str, Any]) -> None:
    """Reject bundles that do not implement the current M8 feature contract."""
    required_keys = {
        "model", "preprocessor_state", "feature_names", "target_name", "model_version",
        "artifact_contract_version", "feature_schema_version", "feature_schema",
        "feature_schema_fingerprint",
        "training_provenance",
    }
    missing = required_keys - set(bundle)
    if missing:
        raise ModelArtifactCompatibilityError(
            f"Model bundle is missing M8 contract keys: {sorted(missing)}"
        )
    if bundle.get("artifact_contract_version") != MODEL_ARTIFACT_CONTRACT_VERSION:
        raise ModelArtifactCompatibilityError("Model artifact contract version is unsupported.")
    if bundle.get("feature_schema_version") != CREATOR_FEATURE_SCHEMA_VERSION:
        raise ModelArtifactCompatibilityError("Model feature schema version is unsupported.")
    if _normalize_json_value(bundle.get("feature_schema")) != _normalize_json_value(
        creator_feature_schema_manifest()
    ):
        raise ModelArtifactCompatibilityError("Model feature schema manifest does not match current code.")
    if bundle.get("feature_schema_fingerprint") != creator_feature_schema_fingerprint():
        raise ModelArtifactCompatibilityError("Model feature schema fingerprint does not match current code.")

    state = bundle.get("preprocessor_state")
    if not isinstance(state, Mapping):
        raise ModelArtifactCompatibilityError("Model preprocessor state is invalid.")
    from app.ml.feature_engineering import CREATOR_CATEGORICAL_FEATURES, CREATOR_NUMERIC_FEATURES

    if list(state.get("numeric_columns", ())) != list(CREATOR_NUMERIC_FEATURES):
        raise ModelArtifactCompatibilityError("Model numeric feature columns do not match current code.")
    if list(state.get("categorical_columns", ())) != list(CREATOR_CATEGORICAL_FEATURES):
        raise ModelArtifactCompatibilityError("Model categorical feature columns do not match current code.")
    feature_names = list(bundle.get("feature_names", ()))
    if feature_names != expanded_creator_feature_names(state):
        raise ModelArtifactCompatibilityError("Model encoded feature order does not match its preprocessor state.")
    if not isinstance(bundle.get("training_provenance"), Mapping):
        raise ModelArtifactCompatibilityError("Model training provenance is missing or invalid.")


def _metadata_path_for(model_path: str | Path) -> Path:
    return Path(model_path).with_suffix(".meta.json")


def model_artifact_cache_key(model_path: str | Path | None = None) -> tuple[Any, ...]:
    """Fingerprint artifact and sidecar stats so either replacement invalidates caches."""
    path = resolve_active_model_path(model_path)
    model_stat = path.stat()
    try:
        metadata_stat = _metadata_path_for(path).stat()
        metadata_fingerprint: tuple[int, int, int] | None = _model_fingerprint(metadata_stat)
    except FileNotFoundError:
        metadata_fingerprint = None
    return (str(path.resolve()), _model_fingerprint(model_stat), metadata_fingerprint)


def _to_finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if np.isfinite(parsed) else None


def build_creator_training_examples(dataset: Dataset) -> list[dict[str, Any]]:
    """Pair M3.2 pre-campaign creator features with existing final outcome targets.

    Target: ``engagements / impressions`` from each participation's final
    ``campaign_results`` record. No synthetic or invented target values are added.
    """
    participation_lookup: dict[tuple[str, str], str] = {}
    for participation in dataset.get("campaign_participations", ()):
        key = (str(participation.get("creator_id")), str(participation.get("campaign_id")))
        participation_lookup[key] = str(participation.get("id"))

    final_results_by_participation: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for result in dataset.get("campaign_results", ()):
        if result.get("is_final"):
            final_results_by_participation[str(result.get("participation_id"))].append(result)

    campaigns_by_id = {
        str(campaign.get("id")): campaign
        for campaign in dataset.get("campaigns", ())
    }
    raw_splits = dataset.get("metadata", {}).get("campaign_splits")
    campaign_splits = raw_splits if isinstance(raw_splits, Mapping) else {}

    examples: list[dict[str, Any]] = []
    for row in build_creator_prediction_features(dataset):
        creator_id = str(row["creator_id"])
        campaign_id = str(row["campaign_id"])
        participation_id = participation_lookup.get((creator_id, campaign_id))
        if participation_id is None:
            continue
        results = final_results_by_participation.get(participation_id, [])
        if not results:
            continue
        result = results[-1]
        engagements = _to_finite_float(result.get("engagements"))
        impressions = _to_finite_float(result.get("impressions"))
        if engagements is None or impressions is None or impressions <= 0:
            continue
        campaign = campaigns_by_id.get(campaign_id, {})
        examples.append({
            "creator_id": creator_id,
            "campaign_id": campaign_id,
            "campaign_start_date": str(campaign.get("start_date") or "")[:10] or None,
            "campaign_end_date": str(campaign.get("end_date") or "")[:10] or None,
            "campaign_split": str(campaign_splits.get(campaign_id)) if campaign_id in campaign_splits else None,
            "features": row["features"],
            "target": engagements / impressions,
        })
    return examples


def _dicts_to_matrix(rows: Sequence[Mapping[str, float]], feature_names: Sequence[str]) -> np.ndarray:
    return np.array(
        [[float(row.get(name, 0.0)) for name in feature_names] for row in rows],
        dtype=np.float64,
    )


def _regression_metrics(y_true: Sequence[float], y_pred: Sequence[float]) -> dict[str, float | None]:
    true_arr = np.asarray(y_true, dtype=np.float64)
    pred_arr = np.asarray(y_pred, dtype=np.float64)
    r2: float | None = None
    if len(true_arr) >= 2 and float(np.std(true_arr)) > 0.0:
        r2 = float(r2_score(true_arr, pred_arr))
    return {
        "mae": float(mean_absolute_error(true_arr, pred_arr)),
        "rmse": float(root_mean_squared_error(true_arr, pred_arr)),
        "r2": r2,
    }


def _make_ridge_pipeline(alpha: float, random_state: int) -> Pipeline:
    return Pipeline([
        ("scaler", StandardScaler()),
        ("regressor", Ridge(alpha=alpha, random_state=random_state)),
    ])


def _make_xgboost_regressor(random_state: int) -> Any:
    if not HAS_XGBOOST or XGBRegressor is None:
        raise RuntimeError("xgboost is not installed.")
    return XGBRegressor(
        n_estimators=50,
        max_depth=2,
        learning_rate=0.05,
        subsample=1.0,
        colsample_bytree=0.8,
        reg_lambda=1.0,
        random_state=random_state,
        n_jobs=1,
        objective="reg:squarederror",
        verbosity=0,
    )


def _compute_residual_std_error(
    y_true: Sequence[float],
    y_pred: Sequence[float],
    *,
    method: str,
) -> dict[str, Any]:
    """Compute unbiased-like residual standard error from validation residuals."""
    true_arr = np.asarray(y_true, dtype=np.float64)
    pred_arr = np.asarray(y_pred, dtype=np.float64)
    n = int(len(true_arr))
    if n == 0:
        return {
            "method": "unavailable",
            "residual_std_error": None,
            "z_score": PREDICTION_INTERVAL_Z,
            "n_residuals": 0,
            "note": "No validation residuals were available to estimate uncertainty bounds.",
        }
    residuals = true_arr - pred_arr
    denom = max(n - 1, 1)
    rse = float(math.sqrt(float(np.sum(residuals ** 2)) / denom))
    sample_context = (
        "from calibrated synthetic data (preliminary demonstration estimate)."
        if n >= 30
        else "approximate and preliminary due to small synthetic sample size."
    )
    return {
        "method": method,
        "residual_std_error": rse,
        "z_score": PREDICTION_INTERVAL_Z,
        "n_residuals": n,
        "note": (
            f"Symmetric +/- {PREDICTION_INTERVAL_Z} * residual_std_error interval clipped to [0, 1]. "
            f"Computed from validation residuals ({method}); {sample_context}"
        ),
    }


def _evaluate_group_kfold(
    examples: Sequence[Mapping[str, Any]],
    *,
    alpha: float,
    random_state: int,
) -> dict[str, Any] | None:
    """Evaluate unseen-campaign generalization by refitting preprocessing per fold."""
    groups = np.array([str(example["campaign_id"]) for example in examples])
    unique_groups = sorted(set(groups.tolist()))
    if len(unique_groups) < 2:
        return None

    n_splits = min(len(unique_groups), 5)
    splitter = GroupKFold(n_splits=n_splits)
    y_all = np.array([float(example["target"]) for example in examples], dtype=np.float64)
    indices = np.arange(len(examples))

    all_true: list[float] = []
    all_ridge_pred: list[float] = []
    all_xgb_pred: list[float] = []
    all_baseline_pred: list[float] = []
    folds: list[dict[str, Any]] = []
    cv_campaign_overlap_count = 0

    for fold_idx, (train_idx, test_idx) in enumerate(splitter.split(indices, y_all, groups), start=1):
        train_campaigns = set(groups[train_idx].tolist())
        test_campaigns = set(groups[test_idx].tolist())
        cv_campaign_overlap_count += len(train_campaigns & test_campaigns)
        train_features = [examples[i]["features"] for i in train_idx]
        test_features = [examples[i]["features"] for i in test_idx]
        y_train = y_all[train_idx]
        y_test = y_all[test_idx]

        fold_prep = creator_preprocessor()
        X_train_dicts = fold_prep.fit_transform(train_features)
        X_test_dicts = fold_prep.transform(test_features)
        feature_names = list(X_train_dicts[0].keys())
        X_train = _dicts_to_matrix(X_train_dicts, feature_names)
        X_test = _dicts_to_matrix(X_test_dicts, feature_names)

        baseline = DummyRegressor(strategy="mean").fit(X_train, y_train)
        ridge_model = _make_ridge_pipeline(alpha=alpha, random_state=random_state).fit(X_train, y_train)

        base_pred = baseline.predict(X_test)
        ridge_pred = ridge_model.predict(X_test)

        all_true.extend(y_test.tolist())
        all_baseline_pred.extend(base_pred.tolist())
        all_ridge_pred.extend(ridge_pred.tolist())

        fold_entry: dict[str, Any] = {
            "fold": fold_idx,
            "held_out_campaign_count": len(test_campaigns),
            "held_out_campaigns": sorted(test_campaigns),
            "campaign_overlap_count": len(train_campaigns & test_campaigns),
            "n_train": int(len(train_idx)),
            "n_test": int(len(test_idx)),
            "baseline": _regression_metrics(y_test, base_pred),
            "ridge": _regression_metrics(y_test, ridge_pred),
        }
        if HAS_XGBOOST:
            xgb_model = _make_xgboost_regressor(random_state=random_state).fit(X_train, y_train)
            xgb_pred = xgb_model.predict(X_test)
            all_xgb_pred.extend(xgb_pred.tolist())
            fold_entry["xgboost"] = _regression_metrics(y_test, xgb_pred)
        folds.append(fold_entry)

    result: dict[str, Any] = {
        "n_splits": n_splits,
        "campaign_overlap_count": cv_campaign_overlap_count,
        "folds": folds,
        "overall_baseline": _regression_metrics(all_true, all_baseline_pred),
        "overall_ridge": _regression_metrics(all_true, all_ridge_pred),
        "_oof_true": all_true,
        "_oof_ridge_pred": all_ridge_pred,
    }
    if HAS_XGBOOST and len(all_xgb_pred) == len(all_true):
        result["overall_xgboost"] = _regression_metrics(all_true, all_xgb_pred)
        result["_oof_xgboost_pred"] = all_xgb_pred
    return result


def _compute_residual_diagnostics(
    y_true: Sequence[float],
    y_pred: Sequence[float],
    *,
    residual_std_error: float | None,
    z_score: float = PREDICTION_INTERVAL_Z,
) -> dict[str, Any] | None:
    true_arr = np.asarray(y_true, dtype=np.float64)
    pred_arr = np.asarray(y_pred, dtype=np.float64)
    n = int(len(true_arr))
    if n == 0:
        return None
    residuals = true_arr - pred_arr
    within_pct: float | None = None
    if residual_std_error is not None and residual_std_error >= 0.0:
        margin = z_score * residual_std_error
        within_pct = float(np.mean(np.abs(residuals) <= margin) * 100.0)
    return {
        "n_residuals": n,
        "mean": float(np.mean(residuals)),
        "std": float(np.std(residuals)),
        "mae": float(np.mean(np.abs(residuals))),
        "rmse": float(np.sqrt(np.mean(residuals ** 2))),
        "min": float(np.min(residuals)),
        "p05": float(np.percentile(residuals, 5)),
        "median": float(np.median(residuals)),
        "p95": float(np.percentile(residuals, 95)),
        "max": float(np.max(residuals)),
        "within_interval_pct": within_pct,
    }


def _extract_feature_importance(
    model_key: str,
    model: Any,
    feature_names: Sequence[str],
    *,
    top_k: int = 15,
) -> list[dict[str, Any]]:
    """Return top-k feature importances (XGBoost gain/weight or Ridge std. |coef|)."""
    if model_key == "xgboost" and hasattr(model, "feature_importances_"):
        raw_scores = [float(val) for val in model.feature_importances_]
        ranked = sorted(
            zip(feature_names, raw_scores),
            key=lambda pair: abs(pair[1]),
            reverse=True,
        )
        return [
            {
                "feature": name,
                "importance": round(score, 6),
                "direction": "positive" if score >= 0 else "negative",
                "metric": "xgb_gain_importance",
            }
            for name, score in ranked[:top_k]
            if abs(score) > 0.0
        ]
    if model_key == "ridge" and hasattr(model, "named_steps") and "regressor" in model.named_steps:
        coefs = [float(val) for val in model.named_steps["regressor"].coef_]
        ranked = sorted(
            zip(feature_names, coefs),
            key=lambda pair: abs(pair[1]),
            reverse=True,
        )
        return [
            {
                "feature": name,
                "importance": round(abs(coef), 6),
                "coefficient": round(coef, 6),
                "direction": "positive" if coef >= 0 else "negative",
                "metric": "ridge_abs_standardized_coef",
            }
            for name, coef in ranked[:top_k]
            if abs(coef) > 0.0
        ]
    return []


def _split_examples(
    examples: Sequence[Mapping[str, Any]],
    *,
    test_size: float,
    random_state: int,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Split strictly by temporal campaign split when available; otherwise row split."""
    train_val_idx = np.array(
        [i for i, ex in enumerate(examples) if ex.get("campaign_split") in {"train", "validation"}],
        dtype=np.int64,
    )
    test_split_idx = np.array(
        [i for i, ex in enumerate(examples) if ex.get("campaign_split") == "test"],
        dtype=np.int64,
    )
    if len(train_val_idx) >= 4 and len(test_split_idx) >= 1:
        train_campaigns = {str(examples[i]["campaign_id"]) for i in train_val_idx}
        test_campaigns = {str(examples[i]["campaign_id"]) for i in test_split_idx}
        train_creators = {str(examples[i]["creator_id"]) for i in train_val_idx}
        test_creators = {str(examples[i]["creator_id"]) for i in test_split_idx}
        train_starts = sorted(
            str(examples[i]["campaign_start_date"])
            for i in train_val_idx
            if examples[i].get("campaign_start_date")
        )
        train_ends = sorted(
            str(examples[i]["campaign_end_date"])
            for i in train_val_idx
            if examples[i].get("campaign_end_date")
        )
        test_starts = sorted(
            str(examples[i]["campaign_start_date"])
            for i in test_split_idx
            if examples[i].get("campaign_start_date")
        )
        test_ends = sorted(
            str(examples[i]["campaign_end_date"])
            for i in test_split_idx
            if examples[i].get("campaign_end_date")
        )
        overlap_count = len(train_campaigns & test_campaigns)
        strict_temporal = bool(
            train_ends and test_starts and max(train_ends) <= min(test_starts)
        )
        split_meta = {
            "strategy": "temporal_campaign_holdout",
            "train_campaign_count": len(train_campaigns),
            "test_campaign_count": len(test_campaigns),
            "campaign_overlap_count": overlap_count,
            "creator_overlap_count": len(train_creators & test_creators),
            "strictly_chronological": strict_temporal,
            "train_start_range": [train_starts[0], train_starts[-1]] if train_starts else None,
            "train_end_range": [train_ends[0], train_ends[-1]] if train_ends else None,
            "test_start_range": [test_starts[0], test_starts[-1]] if test_starts else None,
            "test_end_range": [test_ends[0], test_ends[-1]] if test_ends else None,
            "note": (
                "CV and model selection run exclusively on train+validation campaigns "
                "using GroupKFold by campaign_id; test campaigns are held out untouched."
            ),
        }
        return train_val_idx, test_split_idx, split_meta

    indices = np.arange(len(examples))
    train_idx, test_idx = train_test_split(indices, test_size=test_size, random_state=random_state)
    train_idx = np.sort(train_idx)
    test_idx = np.sort(test_idx)
    train_campaigns = {str(examples[i]["campaign_id"]) for i in train_idx}
    test_campaigns = {str(examples[i]["campaign_id"]) for i in test_idx}
    train_creators = {str(examples[i]["creator_id"]) for i in train_idx}
    test_creators = {str(examples[i]["creator_id"]) for i in test_idx}
    split_meta = {
        "strategy": "random_row_holdout_fallback",
        "train_campaign_count": len(train_campaigns),
        "test_campaign_count": len(test_campaigns),
        "campaign_overlap_count": len(train_campaigns & test_campaigns),
        "creator_overlap_count": len(train_creators & test_creators),
        "strictly_chronological": False,
        "train_start_range": None,
        "train_end_range": None,
        "test_start_range": None,
        "test_end_range": None,
        "note": (
            "Dataset lacked metadata.campaign_splits; fell back to deterministic "
            "random row holdout (pipeline-validation fixture mode)."
        ),
    }
    return train_idx, test_idx, split_meta


def _select_winner(
    *,
    ridge_holdout: Mapping[str, float | None],
    xgb_holdout: Mapping[str, float | None] | None,
    group_cv: Mapping[str, Any] | None,
) -> tuple[str, str]:
    """Select Ridge vs XGBoost by lowest validation RMSE (GroupKFold preferred)."""
    if xgb_holdout is None:
        return "ridge", "xgboost_unavailable"

    if group_cv is not None and isinstance(group_cv.get("overall_xgboost"), Mapping):
        ridge_rmse = group_cv["overall_ridge"].get("rmse")
        xgb_rmse = group_cv["overall_xgboost"].get("rmse")
        criterion = "lowest_campaign_group_cv_rmse"
    else:
        ridge_rmse = ridge_holdout.get("rmse")
        xgb_rmse = xgb_holdout.get("rmse")
        criterion = "lowest_holdout_rmse"

    if xgb_rmse is not None and ridge_rmse is not None and xgb_rmse < ridge_rmse:
        return "xgboost", criterion
    return "ridge", criterion


def train_creator_model(
    dataset: Dataset | None = None,
    *,
    test_size: float = DEFAULT_TEST_SIZE,
    random_state: int = RANDOM_STATE,
    alpha: float = DEFAULT_ALPHA,
) -> dict[str, Any]:
    """Train and compare Ridge and XGBoost against a mean baseline.

    Preprocessing is fit strictly on the training split to avoid data leakage.
    Persists the winning model based on validation RMSE along with residual
    standard error for symmetric prediction intervals.
    """
    loaded_dataset = load_generator_training_dataset() if dataset is None else dataset
    examples = build_creator_training_examples(loaded_dataset)
    if len(examples) < 4:
        raise ValueError(f"Need at least 4 labeled creator examples to split and train; got {len(examples)}.")

    y_all = np.array([float(example["target"]) for example in examples], dtype=np.float64)
    train_idx, test_idx, split_meta = _split_examples(
        examples, test_size=test_size, random_state=random_state
    )

    train_examples = [examples[i] for i in train_idx]
    train_features = [examples[i]["features"] for i in train_idx]
    test_features = [examples[i]["features"] for i in test_idx]
    y_train = y_all[train_idx]
    y_test = y_all[test_idx]

    preprocessor = creator_preprocessor()
    X_train_dicts = preprocessor.fit_transform(train_features)
    X_test_dicts = preprocessor.transform(test_features)
    feature_names = list(X_train_dicts[0].keys())
    X_train = _dicts_to_matrix(X_train_dicts, feature_names)
    X_test = _dicts_to_matrix(X_test_dicts, feature_names)

    baseline = DummyRegressor(strategy="mean").fit(X_train, y_train)
    ridge_model = _make_ridge_pipeline(alpha=alpha, random_state=random_state).fit(X_train, y_train)

    train_pred_ridge = ridge_model.predict(X_train)
    test_pred_ridge = ridge_model.predict(X_test)
    train_pred_baseline = baseline.predict(X_train)
    test_pred_baseline = baseline.predict(X_test)

    ridge_train_metrics = _regression_metrics(y_train, train_pred_ridge)
    ridge_test_metrics = _regression_metrics(y_test, test_pred_ridge)

    xgb_model: Any | None = None
    train_pred_xgb: np.ndarray | None = None
    test_pred_xgb: np.ndarray | None = None
    xgb_train_metrics: dict[str, float | None] | None = None
    xgb_test_metrics: dict[str, float | None] | None = None
    if HAS_XGBOOST:
        xgb_model = _make_xgboost_regressor(random_state=random_state).fit(X_train, y_train)
        train_pred_xgb = xgb_model.predict(X_train)
        test_pred_xgb = xgb_model.predict(X_test)
        xgb_train_metrics = _regression_metrics(y_train, train_pred_xgb)
        xgb_test_metrics = _regression_metrics(y_test, test_pred_xgb)

    # Run campaign-grouped CV strictly inside train_examples (never touches temporal holdout!).
    group_cv_raw = _evaluate_group_kfold(train_examples, alpha=alpha, random_state=random_state)
    winner, selection_criterion = _select_winner(
        ridge_holdout=ridge_test_metrics,
        xgb_holdout=xgb_test_metrics,
        group_cv=group_cv_raw,
    )

    if winner == "xgboost" and xgb_model is not None and test_pred_xgb is not None:
        selected_model = xgb_model
        selected_algorithm = "XGBRegressor(n_estimators=50, max_depth=2, learning_rate=0.05)"
        selected_version = XGBOOST_MODEL_VERSION
        selected_train_metrics = xgb_train_metrics
        selected_test_metrics = xgb_test_metrics
        selected_test_preds = test_pred_xgb
        oof_winner_pred = group_cv_raw.get("_oof_xgboost_pred") if group_cv_raw else None
    else:
        winner = "ridge"
        selected_model = ridge_model
        selected_algorithm = "StandardScaler + Ridge"
        selected_version = RIDGE_MODEL_VERSION
        selected_train_metrics = ridge_train_metrics
        selected_test_metrics = ridge_test_metrics
        selected_test_preds = test_pred_ridge
        oof_winner_pred = group_cv_raw.get("_oof_ridge_pred") if group_cv_raw else None

    if group_cv_raw is not None and oof_winner_pred is not None:
        oof_true = group_cv_raw["_oof_true"]
        uncertainty = _compute_residual_std_error(
            oof_true,
            oof_winner_pred,
            method="out_of_fold_residual_std_error",
        )
        oof_residuals = _compute_residual_diagnostics(
            oof_true,
            oof_winner_pred,
            residual_std_error=uncertainty.get("residual_std_error"),
        )
    else:
        uncertainty = _compute_residual_std_error(
            y_test,
            selected_test_preds,
            method="holdout_residual_std_error",
        )
        oof_residuals = None

    holdout_residuals = _compute_residual_diagnostics(
        y_test,
        selected_test_preds,
        residual_std_error=uncertainty.get("residual_std_error"),
    )
    feature_importance = {
        "winner_model": winner,
        "top_features": _extract_feature_importance(winner, selected_model, feature_names),
        "ridge_top_features": _extract_feature_importance("ridge", ridge_model, feature_names),
        **(
            {"xgboost_top_features": _extract_feature_importance("xgboost", xgb_model, feature_names)}
            if xgb_model is not None
            else {}
        ),
    }

    group_cv: dict[str, Any] | None = None
    if group_cv_raw is not None:
        group_cv = {
            k: v for k, v in group_cv_raw.items() if not k.startswith("_")
        }

    test_predictions: list[dict[str, Any]] = []
    for pos, i in enumerate(test_idx):
        row_pred: dict[str, Any] = {
            "creator_id": examples[i]["creator_id"],
            "campaign_id": examples[i]["campaign_id"],
            "actual": float(y_test[pos]),
            "baseline_predicted": float(test_pred_baseline[pos]),
            "ridge_predicted": float(test_pred_ridge[pos]),
            "selected_predicted": float(selected_test_preds[pos]),
        }
        if test_pred_xgb is not None:
            row_pred["xgboost_predicted"] = float(test_pred_xgb[pos])
        test_predictions.append(row_pred)

    holdout_payload: dict[str, Any] = {
        "train_creator_ids": sorted({examples[i]["creator_id"] for i in train_idx}),
        "test_creator_ids": sorted({examples[i]["creator_id"] for i in test_idx}),
        "train_campaign_ids": sorted({examples[i]["campaign_id"] for i in train_idx}),
        "test_campaign_ids": sorted({examples[i]["campaign_id"] for i in test_idx}),
        "baseline_train": _regression_metrics(y_train, train_pred_baseline),
        "baseline_test": _regression_metrics(y_test, test_pred_baseline),
        "ridge_train": ridge_train_metrics,
        "ridge_test": ridge_test_metrics,
        "selected_model": winner,
        "selected_train": selected_train_metrics,
        "selected_test": selected_test_metrics,
        "test_predictions": test_predictions,
    }
    if xgb_train_metrics is not None and xgb_test_metrics is not None:
        holdout_payload["xgboost_train"] = xgb_train_metrics
        holdout_payload["xgboost_test"] = xgb_test_metrics

    candidates_comparison: dict[str, Any] = {
        "baseline_mean": {
            "algorithm": "DummyRegressor(strategy='mean')",
            "holdout_test": holdout_payload["baseline_test"],
            "campaign_group_cv": group_cv["overall_baseline"] if group_cv else None,
        },
        "ridge": {
            "algorithm": "StandardScaler + Ridge",
            "holdout_test": ridge_test_metrics,
            "campaign_group_cv": group_cv["overall_ridge"] if group_cv else None,
        },
    }
    if xgb_test_metrics is not None:
        candidates_comparison["xgboost"] = {
            "algorithm": "XGBRegressor(n_estimators=50, max_depth=2, learning_rate=0.05)",
            "holdout_test": xgb_test_metrics,
            "campaign_group_cv": group_cv.get("overall_xgboost") if group_cv else None,
        }

    reliable_cv = bool(len(train_idx) >= 30 and len(feature_names) <= len(train_idx))
    metadata = loaded_dataset.get("metadata", {})
    provenance = training_provenance(
        metadata,
        training_config={
            "random_state": int(random_state),
            "ridge_alpha": float(alpha),
            "requested_test_size": float(test_size),
            "actual_test_size": round(float(len(test_idx)) / float(len(examples)), 6),
            "split_strategy": split_meta.get("strategy"),
            "selected_model": winner,
        },
    )
    evaluation = {
        "dataset_version": metadata.get("dataset_version"),
        "is_synthetic": bool(metadata.get("is_synthetic", False)),
        "n_total": int(len(examples)),
        "n_train": int(len(train_idx)),
        "n_test": int(len(test_idx)),
        "n_features_encoded": int(len(feature_names)),
        "test_size": round(float(len(test_idx)) / float(len(examples)), 6),
        "random_state": int(random_state),
        "split_strategy": split_meta,
        "target_stats": {
            "min": float(np.min(y_all)),
            "max": float(np.max(y_all)),
            "mean": float(np.mean(y_all)),
            "std": float(np.std(y_all)),
        },
        "holdout": holdout_payload,
        "campaign_group_cv": group_cv,
        "model_comparison": {
            "winner": winner,
            "selection_criterion": selection_criterion,
            "xgboost_available": bool(HAS_XGBOOST),
            "xgboost_version": _XGBOOST_VERSION,
            "reliable_cv": reliable_cv,
            "sample_size_warning": (
                f"Dataset is too small/sparse for reliable CV ({len(examples)} rows, "
                f"{len(train_idx)} train, {len(feature_names)} encoded features); "
                "metrics are pipeline-validation checks only."
                if not reliable_cv
                else None
            ),
            "candidates": candidates_comparison,
        },
        "uncertainty": uncertainty,
        "residual_diagnostics": {
            "oof_validation": oof_residuals,
            "temporal_holdout": holdout_residuals,
        },
        "feature_importance": feature_importance,
        "limitations": [
            "Demonstration model trained exclusively on calibrated synthetic data (not real-world social metrics).",
            "Real-world predictive accuracy has NOT been established; outputs are preliminary decision-support estimates only.",
            "Symmetric +/- 1.96 * residual_std_error intervals assume homoscedastic residuals and are approximate.",
            "Campaign impressions use a deterministic pre-campaign heuristic (avg_views * deliverables_count * 2); the synthetic generator uses 1.35 * match_bonus * lognormal noise.",
            "Conversions, attributed revenue, EMV, and ROI are NOT predicted by ML.",
        ],
    }

    return {
        "artifact_contract_version": MODEL_ARTIFACT_CONTRACT_VERSION,
        "feature_schema_version": CREATOR_FEATURE_SCHEMA_VERSION,
        "feature_schema": creator_feature_schema_manifest(),
        "feature_schema_fingerprint": creator_feature_schema_fingerprint(),
        "training_provenance": provenance,
        "model_version": selected_version,
        "target_name": TARGET_NAME,
        "target_definition": TARGET_DEFINITION,
        "algorithm": selected_algorithm,
        "selected_model_key": winner,
        "baseline_algorithm": "DummyRegressor(strategy='mean')",
        "random_state": int(random_state),
        "alpha": float(alpha),
        "feature_names": feature_names,
        "preprocessor_state": preprocessor.state_dict(),
        "uncertainty": uncertainty,
        "model": selected_model,
        "baseline_model": baseline,
        "evaluation": evaluation,
    }


def save_creator_model(
    bundle: Mapping[str, Any],
    model_path: str | Path = DEFAULT_MODEL_PATH,
    metadata_path: str | Path | None = None,
) -> tuple[Path, Path]:
    """Persist the trained model bundle (.joblib) and JSON config/evaluation sidecar."""
    target_model_path = Path(model_path)
    target_metadata_path = (
        Path(metadata_path) if metadata_path is not None else target_model_path.with_suffix(".meta.json")
    )
    validate_creator_model_bundle(bundle)
    target_model_path.parent.mkdir(parents=True, exist_ok=True)
    target_metadata_path.parent.mkdir(parents=True, exist_ok=True)

    joblib.dump(dict(bundle), target_model_path)
    sidecar = {
        key: value
        for key, value in bundle.items()
        if key not in {"model", "baseline_model"}
    }
    target_metadata_path.write_text(json.dumps(sidecar, indent=2) + "\n", encoding="utf-8")
    return target_model_path, target_metadata_path


_MODEL_CACHE_LOCK = threading.Lock()
_MODEL_CACHE_GENERATION = 0
_MODEL_CACHE: dict[str, tuple[tuple[Any, ...], int, dict[str, Any]]] = {}
_ACTIVE_MODEL_PATH: ContextVar[Path | None] = ContextVar("_ACTIVE_MODEL_PATH", default=None)


def resolve_active_model_path(model_path: str | Path | None = None) -> Path:
    """Resolve explicit path, request-scoped context override, or DEFAULT_MODEL_PATH."""
    if model_path is not None:
        return Path(model_path)
    override = _ACTIVE_MODEL_PATH.get()
    return override if override is not None else DEFAULT_MODEL_PATH


@contextmanager
def use_model_path(model_path: str | Path | None) -> Iterator[None]:
    """Scope a request-local ML model artifact override without changing nested signatures."""
    token = _ACTIVE_MODEL_PATH.set(Path(model_path) if model_path is not None else None)
    try:
        yield
    finally:
        _ACTIVE_MODEL_PATH.reset(token)


def _model_fingerprint(stat_result: Any) -> tuple[int, int, int]:
    return (int(stat_result.st_mtime_ns), int(stat_result.st_size), int(stat_result.st_ino))


def _validate_sidecar_matches_bundle(bundle: Mapping[str, Any], sidecar: Mapping[str, Any]) -> None:
    identity_keys = (
        "artifact_contract_version",
        "feature_schema_version",
        "feature_schema",
        "feature_schema_fingerprint",
        "model_version",
        "target_name",
        "target_definition",
        "feature_names",
        "preprocessor_state",
        "training_provenance",
    )
    for key in identity_keys:
        if key not in sidecar or _normalize_json_value(sidecar.get(key)) != _normalize_json_value(bundle.get(key)):
            raise ModelArtifactCompatibilityError(
                f"Model metadata sidecar does not match artifact field '{key}'."
            )
    expected_sidecar = {
        key: value for key, value in bundle.items() if key not in {"model", "baseline_model"}
    }
    if _normalize_json_value(sidecar) != _normalize_json_value(expected_sidecar):
        raise ModelArtifactCompatibilityError("Model metadata sidecar content does not match artifact bundle.")


def load_creator_model(
    model_path: str | Path | None = None,
    metadata_path: str | Path | None = None,
) -> dict[str, Any]:
    """Load and contract-check a creator model bundle and its JSON sidecar."""
    resolved_path = resolve_active_model_path(model_path)
    bundle = joblib.load(resolved_path)
    if not isinstance(bundle, Mapping):
        raise ModelArtifactCompatibilityError("Loaded model artifact is not a mapping.")
    required_keys = {"model", "preprocessor_state", "feature_names", "target_name", "model_version"}
    missing = required_keys - set(bundle.keys())
    if missing:
        raise ModelArtifactCompatibilityError(f"Loaded model bundle is missing required keys: {sorted(missing)}")
    validate_creator_model_bundle(bundle)
    sidecar_path = Path(metadata_path) if metadata_path is not None else _metadata_path_for(resolved_path)
    try:
        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ModelArtifactCompatibilityError("Model metadata sidecar is missing or invalid.") from exc
    if not isinstance(sidecar, Mapping):
        raise ModelArtifactCompatibilityError("Model metadata sidecar is not an object.")
    _validate_sidecar_matches_bundle(bundle, sidecar)
    return bundle


def load_creator_model_cached(model_path: str | Path | None = None) -> dict[str, Any]:
    """Load and cache the creator model bundle keyed by path and (mtime_ns, size, ino).

    Uses a generation guard so an older concurrent load cannot overwrite a newer cache entry.
    """
    global _MODEL_CACHE_GENERATION
    path = resolve_active_model_path(model_path)
    fingerprint = model_artifact_cache_key(path)
    resolved = str(path.resolve())
    with _MODEL_CACHE_LOCK:
        cached = _MODEL_CACHE.get(resolved)
        if cached is not None and cached[0] == fingerprint:
            return cached[2]
        observed_gen = cached[1] if cached is not None else -1
    bundle = load_creator_model(path)
    with _MODEL_CACHE_LOCK:
        current = _MODEL_CACHE.get(resolved)
        if current is not None:
            if current[0] == fingerprint:
                return current[2]
            if fingerprint[0] < current[0][0]:
                return current[2]
            if current[1] > observed_gen and fingerprint[0] == current[0][0]:
                return current[2]
        _MODEL_CACHE_GENERATION += 1
        _MODEL_CACHE[resolved] = (fingerprint, _MODEL_CACHE_GENERATION, bundle)
    return bundle


def clear_creator_model_cache() -> None:
    """Clear the process-level creator model cache (used by tests)."""
    global _MODEL_CACHE_GENERATION
    with _MODEL_CACHE_LOCK:
        _MODEL_CACHE.clear()
        _MODEL_CACHE_GENERATION = 0


def predict_creator_performance_raw(
    creator_features: Mapping[str, Any],
    *,
    bundle: Mapping[str, Any] | None = None,
    model_path: str | Path = DEFAULT_MODEL_PATH,
) -> tuple[float, dict[str, Any]]:
    """Return the unclipped raw Ridge prediction and loaded bundle metadata."""
    loaded_bundle = load_creator_model(model_path) if bundle is None else bundle
    preprocessor = TabularPreprocessor.from_state_dict(loaded_bundle["preprocessor_state"])
    canonical_features = build_creator_model_features(creator_features)
    transformed = preprocessor.transform([canonical_features])
    X = _dicts_to_matrix(transformed, loaded_bundle["feature_names"])
    raw_prediction = float(loaded_bundle["model"].predict(X)[0])
    return raw_prediction, dict(loaded_bundle)


def predict_creator_performance(
    creator_features: Mapping[str, Any],
    *,
    bundle: Mapping[str, Any] | None = None,
    model_path: str | Path = DEFAULT_MODEL_PATH,
) -> dict[str, Any]:
    """Predict ``campaign_engagement_rate`` clipped to ``[0.0, 1.0]`` with honest RSE bounds."""
    raw_prediction, loaded_bundle = predict_creator_performance_raw(
        creator_features, bundle=bundle, model_path=model_path
    )
    prediction = min(1.0, max(0.0, raw_prediction)) if math.isfinite(raw_prediction) else raw_prediction
    is_synthetic = bool(loaded_bundle.get("evaluation", {}).get("is_synthetic", False))

    uncertainty = loaded_bundle.get("uncertainty") or loaded_bundle.get("evaluation", {}).get("uncertainty")
    interval_low: float | None = None
    interval_high: float | None = None
    residual_std_error: float | None = None
    uncertainty_method: str | None = None
    if isinstance(uncertainty, Mapping) and math.isfinite(prediction):
        raw_rse = _to_finite_float(uncertainty.get("residual_std_error"))
        raw_z = _to_finite_float(uncertainty.get("z_score"))
        z_score = raw_z if raw_z is not None and raw_z > 0 else PREDICTION_INTERVAL_Z
        if raw_rse is not None and raw_rse >= 0:
            residual_std_error = raw_rse
            uncertainty_method = str(uncertainty.get("method") or "residual_std_error")
            margin = z_score * raw_rse
            interval_low = min(1.0, max(0.0, prediction - margin))
            interval_high = min(1.0, max(0.0, prediction + margin))

    return {
        "target": str(loaded_bundle["target_name"]),
        "predicted_value": prediction,
        "model_version": str(loaded_bundle["model_version"]),
        "algorithm": str(loaded_bundle.get("algorithm") or "unknown"),
        "is_synthetic_baseline": is_synthetic,
        "prediction_interval_low": interval_low,
        "prediction_interval_high": interval_high,
        "residual_std_error": residual_std_error,
        "uncertainty_method": uncertainty_method,
    }


def main() -> None:
    bundle = train_creator_model()
    model_path, metadata_path = save_creator_model(bundle)
    evaluation = bundle["evaluation"]
    print(f"Saved model: {model_path} ({bundle['algorithm']}, version={bundle['model_version']})")
    print(f"Saved metadata: {metadata_path}")
    print("Model comparison:")
    print(json.dumps(evaluation["model_comparison"], indent=2))
    print("Uncertainty:")
    print(json.dumps(evaluation["uncertainty"], indent=2))
    print(json.dumps(evaluation["holdout"], indent=2))
    if evaluation["campaign_group_cv"] is not None:
        summary: dict[str, Any] = {
            "baseline": evaluation["campaign_group_cv"]["overall_baseline"],
            "ridge": evaluation["campaign_group_cv"]["overall_ridge"],
        }
        if "overall_xgboost" in evaluation["campaign_group_cv"]:
            summary["xgboost"] = evaluation["campaign_group_cv"]["overall_xgboost"]
        print("Campaign GroupKFold overall:")
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
