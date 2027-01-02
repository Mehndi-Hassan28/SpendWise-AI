"""Focused M8 feature schema, point-in-time, and artifact contract tests."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.ml import creator_model
from app.api.v1 import ml as ml_api
from app.api.v1 import ready as ready_api
from app.ml.campaign_model import _build_creator_input
from app.ml.creator_history import snapshot_is_cutoff_safe
from app.ml.feature_engineering import (
    CREATOR_CATEGORICAL_FEATURES,
    CREATOR_NUMERIC_FEATURES,
    TabularPreprocessor,
    build_creator_model_features,
    build_creator_prediction_features,
    creator_feature_schema_fingerprint,
    expanded_creator_feature_names,
)
from app.optimization import constraints as optimization_constraints
from app.schemas.optimization import CampaignConstraintConfig, CandidateCreatorInput


def _raw_creator() -> dict[str, object]:
    return {
        "platform": "instagram",
        "tier": "micro",
        "primary_category": "fashion",
        "niche": "fashion",
        "followers": 12000,
        "avg_views": 4500,
        "engagement_rate": 0.06,
        "estimated_fee_usd": 500,
        "deliverables_count": 2,
        "historical_campaign_count": 1,
        "historical_avg_engagement_rate": 0.05,
    }


def _dataset_with_snapshot(captured_at: str | None) -> dict[str, object]:
    snapshot = {
        "id": "snapshot-1",
        "profile_id": "profile-1",
        "captured_at": captured_at,
        "followers_count": 12000,
        "avg_views": 4500,
        "engagement_rate": 0.06,
        "audience_authenticity_score": 0.9,
    }
    return {
        "creators": [{"id": "creator-1", "primary_category": "fashion", "brand_safety_score": 0.8}],
        "creator_platform_profiles": [{
            "id": "profile-1", "creator_id": "creator-1", "platform": "instagram",
            "niche": "fashion", "tier": "micro", "estimated_fee_usd": 500,
        }],
        "creator_metric_snapshots": [snapshot],
        "campaigns": [{
            "id": "campaign-1", "start_date": "2026-03-01", "end_date": "2026-03-30",
            "objective": "awareness", "target_category": "fashion", "target_region": "us",
        }],
        "campaign_participations": [{
            "id": "participation-1", "campaign_id": "campaign-1", "creator_id": "creator-1",
            "profile_id": "profile-1", "baseline_snapshot_id": "snapshot-1", "deliverables_count": 2,
        }],
        "campaign_results": [],
    }


def test_feature_schema_fingerprint_and_expansion_are_deterministic() -> None:
    preprocessor = TabularPreprocessor(CREATOR_NUMERIC_FEATURES, CREATOR_CATEGORICAL_FEATURES)
    transformed = preprocessor.fit_transform([_raw_creator()])
    state = preprocessor.state_dict()

    assert creator_feature_schema_fingerprint() == creator_feature_schema_fingerprint()
    assert len(creator_feature_schema_fingerprint()) == 64
    assert expanded_creator_feature_names(state) == list(transformed[0])


def test_offline_feature_builder_rejects_future_or_missing_baseline_snapshot() -> None:
    future = build_creator_prediction_features(_dataset_with_snapshot("2026-03-01T00:00:01Z"))
    exact_cutoff = build_creator_prediction_features(_dataset_with_snapshot("2026-03-01T00:00:00Z"))
    missing_timestamp = build_creator_prediction_features(_dataset_with_snapshot(None))

    assert len(future) == len(exact_cutoff) == len(missing_timestamp) == 1
    assert future[0]["features"]["followers"] is None
    assert missing_timestamp[0]["features"]["followers"] is None
    assert exact_cutoff[0]["features"]["followers"] == 12000.0
    assert snapshot_is_cutoff_safe("2026-03-01T00:00:00Z", "2026-03-01")


def test_offline_campaign_and_optimizer_inputs_share_canonical_creator_features(monkeypatch) -> None:
    raw = _raw_creator()
    campaign = {"objective": "awareness", "target_category": "fashion", "target_region": "us"}
    offline = build_creator_model_features(raw, campaign)
    campaign_serving = _build_creator_input(raw, campaign)
    optimizer_creator = CandidateCreatorInput(
        creator_id="creator-1", is_active=True, platform="instagram", tier="micro",
        primary_category="fashion", niche="fashion", estimated_fee_usd=500,
        deliverables_count=2, followers=12000, avg_views=4500, engagement_rate=0.06,
        historical_campaign_count=1, historical_avg_engagement_rate=0.05,
    )
    captured: list[dict[str, object]] = []

    def capture(features, **_kwargs):
        captured.append(dict(features))
        return 0.05, {}

    monkeypatch.setattr(optimization_constraints, "predict_creator_performance_raw", capture)
    optimization_constraints.evaluate_creator_eligibility(
        optimizer_creator,
        CampaignConstraintConfig(total_budget_usd=2000, required_categories=["beauty", "fashion"]),
        campaign_objective="awareness",
        target_region="us",
        bundle={},
    )

    assert campaign_serving == offline
    assert captured[0] == build_creator_model_features(
        optimizer_creator.model_dump(mode="python"), campaign,
        target_categories=["beauty", "fashion"],
    )
    assert captured[0]["audience_relevance_score"] == 1.0


def _valid_contract_bundle() -> dict[str, object]:
    preprocessor = TabularPreprocessor(CREATOR_NUMERIC_FEATURES, CREATOR_CATEGORICAL_FEATURES)
    rows = preprocessor.fit_transform([_raw_creator()])
    state = preprocessor.state_dict()
    provenance = creator_model.training_provenance({
        "dataset_name": "unit fixture", "dataset_version": "fixture-v1",
        "data_mode": "synthetic", "is_synthetic": True, "random_seed": 17,
        "seed_version": "test", "dataset_as_of": "2026-01-01T00:00:00+00:00",
    })
    return {
        "model": object(),
        "preprocessor_state": state,
        "feature_names": list(rows[0]),
        "target_name": creator_model.TARGET_NAME,
        "target_definition": creator_model.TARGET_DEFINITION,
        "model_version": creator_model.MODEL_VERSION,
        "artifact_contract_version": creator_model.MODEL_ARTIFACT_CONTRACT_VERSION,
        "feature_schema_version": creator_model.CREATOR_FEATURE_SCHEMA_VERSION,
        "feature_schema": creator_model.creator_feature_schema_manifest(),
        "feature_schema_fingerprint": creator_model.creator_feature_schema_fingerprint(),
        "training_provenance": provenance,
    }


def test_bundle_contract_rejects_stale_schema_and_sidecar_mismatch(tmp_path, monkeypatch) -> None:
    bundle = _valid_contract_bundle()
    creator_model.validate_creator_model_bundle(bundle)

    stale = {**bundle, "feature_schema_fingerprint": "0" * 64}
    with pytest.raises(creator_model.ModelArtifactCompatibilityError, match="fingerprint"):
        creator_model.validate_creator_model_bundle(stale)

    sidecar = {key: value for key, value in bundle.items() if key not in {"model", "baseline_model"}}
    model_path = tmp_path / "fixture.joblib"
    metadata_path = tmp_path / "fixture.meta.json"
    metadata_path.write_text(json.dumps(sidecar), encoding="utf-8")
    monkeypatch.setattr(creator_model.joblib, "load", lambda _path: bundle)

    assert creator_model.load_creator_model(model_path, metadata_path) is bundle

    sidecar["feature_schema_version"] = "stale"
    metadata_path.write_text(json.dumps(sidecar), encoding="utf-8")
    with pytest.raises(creator_model.ModelArtifactCompatibilityError, match="sidecar"):
        creator_model.load_creator_model(model_path, metadata_path)


def test_artifact_cache_key_tracks_sidecar_replacement(tmp_path) -> None:
    model_path = tmp_path / "fixture.joblib"
    metadata_path = tmp_path / "fixture.meta.json"
    model_path.write_bytes(b"placeholder")
    metadata_path.write_text("{}", encoding="utf-8")
    first = creator_model.model_artifact_cache_key(model_path)
    metadata_path.write_text("{\"updated\": true}", encoding="utf-8")
    second = creator_model.model_artifact_cache_key(model_path)

    assert first != second


def test_evaluation_reports_contract_and_provenance() -> None:
    bundle = _valid_contract_bundle()
    bundle["evaluation"] = {"dataset_version": "fixture-v1", "is_synthetic": True}

    summary = __import__("app.ml.model_evaluation", fromlist=["evaluate_creator_model"]).evaluate_creator_model(
        bundle=bundle
    )

    assert summary["artifact_contract_version"] == creator_model.MODEL_ARTIFACT_CONTRACT_VERSION
    assert summary["feature_schema_version"] == creator_model.CREATOR_FEATURE_SCHEMA_VERSION
    assert summary["feature_schema_fingerprint"] == creator_model.creator_feature_schema_fingerprint()
    assert summary["training_provenance"]["dataset_version"] == "fixture-v1"


def test_serving_and_readiness_distinguish_incompatible_artifact(tmp_path, monkeypatch) -> None:
    model_path = tmp_path / "incompatible.joblib"
    model_path.write_bytes(b"placeholder")
    app_state = SimpleNamespace(ml_model_path=model_path, _ml_bundle_cache=None)
    request = SimpleNamespace(app=SimpleNamespace(state=app_state))
    def raise_incompatible(*_args):
        raise creator_model.ModelArtifactCompatibilityError("stale")

    monkeypatch.setattr(ml_api, "load_creator_model", raise_incompatible)
    monkeypatch.setattr(ready_api, "load_creator_model", raise_incompatible)

    with pytest.raises(Exception) as error:
        ml_api._load_model_bundle_safely(request)
    assert getattr(error.value, "code", None) == "MODEL_ARTIFACT_INCOMPATIBLE"
    assert ready_api.check_ml_artifact_readiness(request) == (False, "incompatible")


def test_ensure_script_rebuilds_incompatible_artifact_without_training_in_test(
    tmp_path, monkeypatch
) -> None:
    from scripts import ensure_model_artifact

    model_path = tmp_path / "existing.joblib"
    metadata_path = tmp_path / "existing.meta.json"
    model_path.write_bytes(b"placeholder")
    calls: list[str] = []
    monkeypatch.setattr(ensure_model_artifact, "DEFAULT_MODEL_PATH", model_path)
    monkeypatch.setattr(ensure_model_artifact, "DEFAULT_METADATA_PATH", metadata_path)
    monkeypatch.setattr(
        ensure_model_artifact,
        "load_creator_model",
        lambda *_args: (_ for _ in ()).throw(creator_model.ModelArtifactCompatibilityError("stale")),
    )
    monkeypatch.setattr(ensure_model_artifact, "train_creator_model", lambda: calls.append("train") or {})
    monkeypatch.setattr(
        ensure_model_artifact,
        "save_creator_model",
        lambda *_args, **_kwargs: calls.append("save") or (model_path, metadata_path),
    )

    ensure_model_artifact.main()

    assert calls == ["train", "save"]
