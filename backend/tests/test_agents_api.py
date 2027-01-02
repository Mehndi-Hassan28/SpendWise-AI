"""Focused tests for POST /api/v1/agents/analyze (M7)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401
from app.core.config import Settings
from app.core.rate_limit import rate_limiter
from app.db.base import Base
from app.db.dependencies import get_db
from app.main import create_app
from app.ml.creator_model import DEFAULT_MODEL_PATH, load_creator_model


def _sample_request(*, max_risk_score: float = 0.75, budget: float = 10000.0):
    creator = {
        "creator_id": "crt-agent-1",
        "platform": "instagram",
        "primary_category": "beauty",
        "niche": "beauty",
        "tier": "micro",
        "country_code": "US",
        "primary_language": "en",
        "deliverables_count": 1,
        "followers": 45000,
        "avg_views": 12000,
        "snapshot_captured_at": "2026-06-30T12:00:00Z",
        "avg_likes": 1800,
        "avg_comments": 95,
        "avg_shares": 45,
        "engagement_rate": 0.043,
        "posts_last_30d": 12,
        "engagement_volatility": 0.12,
        "audience_authenticity_score": 0.92,
        "brand_safety_score": 0.9,
        "trust_score": 0.91,
        "estimated_fee_usd": 2000.0,
    }
    return {
        "prediction_request": {
            "campaign": {
                "campaign_id": "cmp-agent-test",
                "budget_usd": budget,
                "risk_ceiling": max_risk_score,
                "duration_days": 30,
                "start_date": "2026-07-01",
                "objective": "conversions",
                "target_category": "beauty",
                "target_region": "US",
                "currency": "USD",
                "total_estimated_creator_fees_usd": 2000.0,
            },
            "creators": [{**creator, "agreed_fee_usd": 2000.0}],
        },
        "optimization_problem": {
            "campaign_id": "cmp-agent-test",
            "campaign_objective": "conversions",
            "target_region": "US",
            "optimization_objective": "maximize_expected_engagements",
            "constraints": {
                "total_budget_usd": budget,
                "currency": "USD",
                "min_creators": 1,
                "max_risk_score": max_risk_score,
                "require_active": True,
                "start_date": "2026-07-01",
                "end_date": "2026-07-30",
                "campaign_duration_days": 30,
            },
            "candidates": [{**creator, "is_active": True, "is_synthetic": True}],
            "is_synthetic": True,
            "data_source": "synthetic",
        },
        "is_synthetic": True,
        "data_source": "synthetic",
    }


@pytest.fixture(autouse=True)
def _reset_limits():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


def test_agent_analyze_success_validation_and_infeasible(client: TestClient) -> None:
    # Validation error -> 422.
    assert client.post("/api/v1/agents/analyze", json={"bad": "payload"}).status_code == 422
    unexpected_creator_field = _sample_request()
    unexpected_creator_field["prediction_request"]["creators"][0]["suspicious_spike_flag"] = True
    assert client.post("/api/v1/agents/analyze", json=unexpected_creator_field).status_code == 422

    # Valid run -> completed with grounded recommendation.
    resp = client.post("/api/v1/agents/analyze", json=_sample_request())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "completed"
    assert body["recommendation"] is not None
    assert body["recommendation"]["is_synthetic"] is True
    assert body["errors"] == []
    assert body["campaign_prediction"]["creator_model_version"] == load_creator_model(
        DEFAULT_MODEL_PATH
    )["model_version"]
    assert body["allocation_plan"]["allocation_breakdown"]
    assert all(
        item["predicted_engagement_rate"] is not None
        for item in body["allocation_plan"]["allocation_breakdown"]
    )

    # Impossible budget (< creator fee) -> workflow fails safely with status="failed".
    infeasible = client.post("/api/v1/agents/analyze", json=_sample_request(budget=100.0))
    assert infeasible.status_code == 200
    assert infeasible.json()["status"] == "failed"
    assert len(infeasible.json()["errors"]) >= 1


def test_agent_route_uses_canonical_m8_bundle_directly() -> None:
    from app.api.v1.agents import analyze_campaign
    from app.agents.workflow import CampaignAnalysisRequest

    payload = CampaignAnalysisRequest.model_validate(_sample_request())
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace()),
        state=SimpleNamespace(request_id="m9-direct-integration"),
    )
    result = analyze_campaign(payload, request=request, db=None)

    assert result.status == "completed"
    assert result.campaign_prediction is not None
    assert result.campaign_prediction.creator_model_version == load_creator_model(
        DEFAULT_MODEL_PATH
    )["model_version"]
    assert result.allocation_plan is not None
    assert all(
        item.predicted_engagement_rate is not None
        for item in result.allocation_plan.allocation_breakdown
    )


def test_agent_analyze_auth_and_rate_limit(tmp_path: Path) -> None:
    db_path = tmp_path / f"agent_auth_{uuid4().hex[:6]}.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, class_=Session, autoflush=False, autocommit=False, expire_on_commit=False)
    app = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            log_level="WARNING",
            app_secret_key="x" * 40,
            api_auth_enabled=True,
            api_access_key="configured-api-key",
            compute_rate_limit_per_minute=1,
        )
    )

    def _override_db():
        s = sf()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            # Unauthenticated -> 401.
            assert client.post("/api/v1/agents/analyze", json=_sample_request()).status_code == 401

            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "agent@brand.test",
                    "full_name": "Agent User",
                    "password": "StrongPassword123!",
                    "brand_name": "Agent Brand",
                },
            ).json()
            hdr = {"Authorization": f"Bearer {reg['access_token']}"}
            assert client.post("/api/v1/agents/analyze", json=_sample_request(), headers=hdr).status_code == 200
            # 2nd call hits rate limit -> 429.
            limited = client.post("/api/v1/agents/analyze", json=_sample_request(), headers=hdr)
            assert limited.status_code == 429
            assert limited.json()["error"]["code"] == "RATE_LIMITED"
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
