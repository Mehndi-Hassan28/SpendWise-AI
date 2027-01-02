"""API integration tests for M3.7 FastAPI ML endpoints."""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ml.creator_model import (
    DEFAULT_MODEL_PATH,
    RIDGE_MODEL_VERSION,
    TARGET_NAME,
    XGBOOST_MODEL_VERSION,
    load_creator_model,
)

SAMPLE_CREATOR_PAYLOAD = {
    "followers": 42000,
    "follower_growth_rate_30d": 0.052,
    "avg_views": 18000,
    "avg_likes": 2258,
    "avg_comments": 296,
    "avg_shares": 134,
    "engagement_rate": 0.064,
    "posts_last_30d": 8,
    "engagement_volatility": 0.12,
    "audience_authenticity_score": 0.93,
    "brand_safety_score": 0.93,
    "trust_score": 0.93,
    "audience_relevance_score": 1.0,
    "estimated_fee_usd": 295.0,
    "deliverables_count": 2,
    "historical_campaign_count": 0,
    "platform": "instagram",
    "tier": "micro",
    "primary_category": "beauty",
    "niche": "beauty",
    "country_code": "US",
    "primary_language": "en",
    "campaign_objective": "awareness",
    "campaign_target_category": "beauty",
    "campaign_target_region": "US",
}

SAMPLE_CAMPAIGN_PAYLOAD = {
    "campaign": {
        "campaign_id": "api-test-campaign-001",
        "budget_usd": 12000.0,
        "risk_ceiling": 0.35,
        "start_date": "2026-07-01",
        "end_date": "2026-07-31",
        "objective": "awareness",
        "target_category": "beauty",
        "target_region": "US",
        "target_platform": "instagram",
        "currency": "USD",
    },
    "creators": [
        {
            "creator_id": "creator-a",
            "snapshot_captured_at": "2026-06-30T12:00:00Z",
            "followers": 42000,
            "avg_views": 18000,
            "engagement_rate": 0.064,
            "trust_score": 0.93,
            "deliverables_count": 2,
            "estimated_fee_usd": 295.0,
            "platform": "instagram",
            "niche": "beauty",
        },
        {
            "creator_id": "creator-b",
            "snapshot_captured_at": "2026-06-30T12:00:00Z",
            "followers": 186000,
            "avg_views": 74000,
            "engagement_rate": 0.047,
            "trust_score": 0.89,
            "deliverables_count": 3,
            "estimated_fee_usd": 410.0,
            "platform": "instagram",
            "niche": "beauty",
        },
    ],
}


def test_predict_creator_returns_200_and_safe_structure(client: TestClient) -> None:
    response = client.post("/api/v1/ml/predict/creator", json=SAMPLE_CREATOR_PAYLOAD)
    assert response.status_code == 200

    body = response.json()
    assert set(body.keys()) == {
        "target",
        "predicted_value",
        "model_version",
        "algorithm",
        "is_preliminary",
        "is_synthetic",
        "prediction_interval_low",
        "prediction_interval_high",
        "residual_std_error",
        "uncertainty_method",
    }
    assert body["target"] == TARGET_NAME
    assert body["model_version"] in {RIDGE_MODEL_VERSION, XGBOOST_MODEL_VERSION}
    assert body["is_preliminary"] is True
    assert body["is_synthetic"] is True
    assert math.isfinite(body["predicted_value"])
    assert 0.0 <= body["prediction_interval_low"] <= body["predicted_value"] <= body["prediction_interval_high"] <= 1.0
    assert body["uncertainty_method"] == "out_of_fold_residual_std_error"
    assert str(DEFAULT_MODEL_PATH.parent) not in response.text


def test_predict_campaign_returns_200_with_consistent_metrics(client: TestClient) -> None:
    response = client.post("/api/v1/ml/predict/campaign", json=SAMPLE_CAMPAIGN_PAYLOAD)
    assert response.status_code == 200

    body = response.json()
    assert body["campaign_id"] == "api-test-campaign-001"
    assert body["is_preliminary"] is True
    assert body["is_synthetic"] is True
    assert body["creator_count"] == 2
    assert body["predicted_creator_count"] == 2
    assert body["impressions_creator_count"] == 2
    assert body["rate_basis"] == "impressions_weighted"
    assert body["expected_impressions"] == 516000.0
    assert body["expected_engagements"] is not None
    assert math.isclose(
        body["expected_engagement_rate"],
        body["expected_engagements"] / body["expected_impressions"],
        rel_tol=1e-9,
    )
    assert body["campaign_context"]["duration_days"] == 31.0
    assert body["campaign_context"]["total_estimated_creator_fees_usd"] == 705.0
    assert len(body["creator_predictions"]) == 2
    assert body["creator_model_version"] == load_creator_model(DEFAULT_MODEL_PATH)["model_version"]


def test_campaign_prediction_route_uses_current_canonical_bundle_directly() -> None:
    from app.api.v1 import ml as ml_api
    from app.schemas.ml import CampaignPredictionRequest

    payload = CampaignPredictionRequest.model_validate(SAMPLE_CAMPAIGN_PAYLOAD)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    result = ml_api.predict_campaign(payload, request=request, db=None)

    assert result.creator_model_version == load_creator_model(DEFAULT_MODEL_PATH)["model_version"]
    assert result.predicted_creator_count == len(payload.creators)
    assert result.expected_engagements is not None


def test_assess_risk_uses_point_in_time_enriched_prediction_inputs(
    monkeypatch,
) -> None:
    from app.api.v1 import ml as ml_api
    from app.schemas.ml import CampaignPredictionRequest

    captured: dict[str, object] = {}

    def enrich(db, creators, *, target_start, target_campaign_id):
        captured["target_start"] = target_start
        captured["target_campaign_id"] = target_campaign_id
        captured["creator"] = {**creators[0], "historical_campaign_count": 3}
        return [captured["creator"]]

    def predict(campaign, creators, *, bundle, is_synthetic=True):
        captured["predicted_creator"] = creators[0]
        return {
            "campaign_id": campaign.get("campaign_id"),
            "campaign_model_version": "m3.4-campaign-v1",
            "creator_model_version": bundle["model_version"],
            "is_preliminary": True,
            "is_synthetic": True,
            "creator_count": 1,
            "predicted_creator_count": 1,
            "impressions_creator_count": 1,
            "expected_impressions": 1000.0,
            "expected_engagements": 40.0,
            "expected_engagement_rate": 0.04,
            "campaign_context": {"budget_usd": 1000.0, "risk_ceiling": 0.35},
            "creator_predictions": [{
                "creator_id": "creator-a",
                "expected_impressions": 1000.0,
                "expected_engagements": 40.0,
                "predicted_engagement_rate": 0.04,
                "was_clipped": False,
                "fee_usd": 300.0,
            }],
        }

    monkeypatch.setattr(ml_api, "safe_enrich_creator_inputs", enrich)
    monkeypatch.setattr(ml_api, "predict_campaign_performance", predict)
    monkeypatch.setattr(
        ml_api,
        "_load_model_bundle_safely",
        lambda request: {"model_version": "m8-verified", "evaluation": {"is_synthetic": True}},
    )
    payload = CampaignPredictionRequest.model_validate(SAMPLE_CAMPAIGN_PAYLOAD)
    response = ml_api.assess_risk(payload, request=object(), db=None)

    assert captured["target_start"].isoformat() == "2026-07-01"
    assert captured["target_campaign_id"] == "api-test-campaign-001"
    assert captured["predicted_creator"]["historical_campaign_count"] == 3
    assert response.creator_model_version == "m8-verified"


def test_assess_risk_returns_200_with_structured_factors(client: TestClient) -> None:
    response = client.post("/api/v1/ml/assess/risk", json=SAMPLE_CAMPAIGN_PAYLOAD)
    assert response.status_code == 200

    body = response.json()
    assert body["campaign_id"] == "api-test-campaign-001"
    assert body["is_preliminary"] is True
    assert body["is_synthetic"] is True
    assert body["overall_risk_level"] in {"LOW", "MEDIUM", "HIGH"}
    assert 0.0 <= body["overall_risk_score"] <= 1.0
    assert body["risk_ceiling"] == 0.35
    assert body["exceeds_risk_ceiling"] == (body["overall_risk_score"] > 0.35)
    assert set(body["risk_factors"].keys()) == {
        "budget_overrun_risk",
        "low_engagement_risk",
        "data_sufficiency_risk",
        "creator_concentration_risk",
    }
    assert body["summary"]


def test_evaluation_summary_returns_sanitized_200(client: TestClient) -> None:
    response = client.get("/api/v1/ml/evaluation/summary")
    assert response.status_code == 200

    body = response.json()
    assert body["data_mode"] == "synthetic"
    assert body["is_synthetic"] is True
    assert body["is_preliminary"] is True
    assert body["is_production_ready"] is False
    assert body["model_status"] == "PRELIMINARY_NOT_PRODUCTION_READY"
    assert "train_creator_ids" not in response.text
    assert "test_predictions" not in response.text
    assert "per_campaign" not in response.text
    assert str(DEFAULT_MODEL_PATH.parent) not in response.text
    assert "limitations" in body and len(body["limitations"]) > 0


def test_invalid_inputs_and_outcome_fields_return_422(client: TestClient) -> None:
    # Final outcome fields must be rejected to prevent leakage through the API.
    outcome_payload = dict(SAMPLE_CREATOR_PAYLOAD, impressions=50000, conversions=10)
    resp_outcome = client.post("/api/v1/ml/predict/creator", json=outcome_payload)
    assert resp_outcome.status_code == 422
    assert resp_outcome.json()["error"]["code"] == "VALIDATION_ERROR"

    # Out-of-range numeric feature.
    bad_range = dict(SAMPLE_CREATOR_PAYLOAD, engagement_rate=1.5)
    resp_range = client.post("/api/v1/ml/predict/creator", json=bad_range)
    assert resp_range.status_code == 422
    assert resp_range.json()["error"]["code"] == "VALIDATION_ERROR"

    # Empty creator roster and negative budget.
    bad_campaign = {
        "campaign": {"budget_usd": -100.0, "risk_ceiling": 1.5},
        "creators": [],
    }
    resp_camp = client.post("/api/v1/ml/predict/campaign", json=bad_campaign)
    assert resp_camp.status_code == 422
    assert resp_camp.json()["error"]["code"] == "VALIDATION_ERROR"

    resp_risk = client.post("/api/v1/ml/assess/risk", json=bad_campaign)
    assert resp_risk.status_code == 422
    assert resp_risk.json()["error"]["code"] == "VALIDATION_ERROR"


def test_missing_and_invalid_model_artifacts_return_503_without_path_leak(
    app: FastAPI, tmp_path: Path
) -> None:
    missing_path = tmp_path / "does_not_exist.joblib"
    app.state.ml_model_path = missing_path
    with TestClient(app) as client:
        for method, url, payload in (
            ("post", "/api/v1/ml/predict/creator", SAMPLE_CREATOR_PAYLOAD),
            ("post", "/api/v1/ml/predict/campaign", SAMPLE_CAMPAIGN_PAYLOAD),
            ("post", "/api/v1/ml/assess/risk", SAMPLE_CAMPAIGN_PAYLOAD),
            ("get", "/api/v1/ml/evaluation/summary", None),
        ):
            resp = client.post(url, json=payload) if method == "post" else client.get(url)
            assert resp.status_code == 503
            body = resp.json()
            assert body["error"]["code"] == "MODEL_ARTIFACT_MISSING"
            assert str(tmp_path) not in resp.text
            assert "does_not_exist.joblib" not in resp.text

    corrupt_path = tmp_path / "corrupt.joblib"
    corrupt_path.write_text("not-a-valid-joblib-file", encoding="utf-8")
    app.state.ml_model_path = corrupt_path
    with TestClient(app) as client:
        resp = client.post("/api/v1/ml/predict/creator", json=SAMPLE_CREATOR_PAYLOAD)
        assert resp.status_code == 503
        assert resp.json()["error"]["code"] == "MODEL_ARTIFACT_INVALID"
        assert str(tmp_path) not in resp.text
        assert "corrupt.joblib" not in resp.text


def test_openapi_exposes_ml_and_existing_health_endpoints(client: TestClient) -> None:
    schema = client.get("/api/v1/openapi.json").json()
    paths = set(schema["paths"].keys())
    assert "/api/v1/health" in paths
    assert "/api/v1/ready" in paths
    assert "/api/v1/ml/predict/creator" in paths
    assert "/api/v1/ml/predict/campaign" in paths
    assert "/api/v1/ml/assess/risk" in paths
    assert "/api/v1/ml/evaluation/summary" in paths
