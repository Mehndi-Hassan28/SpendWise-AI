"""Backend hardening verification tests (ML metadata, seed idempotency, immutability, LLM fallback, CORS)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401 - register ORM models
from app.agents.llm_adapter import (
    AdapterConfigurationError,
    AdapterExecutionPolicy,
    CampaignExplanationInput,
    ExplanationAdapterRegistry,
    resolve_adapter_policy,
)
from app.agents.workflow import _finalize_recommendation_with_adapter, build_grounded_recommendation
from app.core.config import Settings
from app.db.base import Base
from app.db.dependencies import get_db
from app.db.models import (
    Brand,
    Campaign,
    CampaignParticipation,
    CampaignResult,
    Creator,
    CreatorPlatformProfile,
)
from app.db.seed.loader import seed_database
from app.main import create_app
from app.ml.creator_model import (
    DEFAULT_MODEL_PATH,
    MODEL_VERSION,
    predict_creator_performance,
)
from tests.test_workflow import _ready_for_allocation, _state, _allocation_plan


@pytest.fixture
def hardening_app_and_db(tmp_path: Path):
    """Isolated SQLite database with FK enforcement and FastAPI TestClient."""
    db_path = tmp_path / "hardening.db"
    engine = create_engine(f"sqlite:///{db_path}")

    @event.listens_for(engine, "connect")
    def _enable_fks(dbapi_conn, _record) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(engine)
    session_factory = sessionmaker(
        bind=engine,
        class_=Session,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    settings = Settings(
        _env_file=None,
        app_env="test",
        log_level="WARNING",
        app_secret_key="test-placeholder-secret",
        database_url=f"sqlite:///{db_path}",
    )
    app = create_app(settings)

    def _override_get_db():
        session = session_factory()
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            yield client, session_factory, engine, settings
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _create_campaign_graph(session_factory):
    with session_factory() as session:
        brand = Brand(
            name="Acme Hardening",
            slug="acme-hardening",
            industry="beauty",
            primary_region="US",
            brand_safety_tier="strict",
            currency="USD",
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add(brand)
        session.flush()
        campaign = Campaign(
            brand_id=brand.id,
            external_key="cmp-hard-1",
            name="Hardening Campaign",
            objective="conversions",
            status="active",
            target_category="beauty",
            target_region="US",
            budget_usd=Decimal("10000.00"),
            risk_ceiling=Decimal("0.4000"),
            currency="USD",
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 31),
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        creator = Creator(
            external_key="crt-hard-1",
            display_name="Hardening Creator",
            primary_category="beauty",
            country_code="US",
            primary_language="en",
            is_active=True,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add_all([campaign, creator])
        session.flush()
        profile = CreatorPlatformProfile(
            creator_id=creator.id,
            platform="instagram",
            handle="hardening_creator",
            niche="beauty",
            tier="micro",
            estimated_fee_usd=Decimal("1500.00"),
            currency="USD",
            is_active=True,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add(profile)
        session.flush()
        participation = CampaignParticipation(
            campaign_id=campaign.id,
            creator_id=creator.id,
            profile_id=profile.id,
            status="contracted",
            agreed_fee_usd=Decimal("1500.00"),
            deliverables_count=2,
            content_format="reel",
            is_exclusive=False,
            currency="USD",
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add(participation)
        session.commit()
        return str(brand.id), str(campaign.id), str(creator.id), str(profile.id), str(participation.id)


def test_seed_is_idempotent_across_repeated_runs(hardening_app_and_db) -> None:
    _client, session_factory, engine, settings = hardening_app_and_db
    first = seed_database(settings=settings, engine=engine)
    second = seed_database(settings=settings, engine=engine)

    assert first.total_inserted == first.total_generated > 0
    assert second.total_inserted == 0
    assert second.total_skipped == first.total_generated

    with session_factory() as session:
        for model, expected in (
            (Brand, 12),
            (Creator, 130),
            (Campaign, 80),
            (CampaignParticipation, 560),
            (CampaignResult, 630),
        ):
            actual = session.scalar(select(func.count()).select_from(model))
            assert actual == expected


def test_validation_rejections_and_utc_normalization(hardening_app_and_db) -> None:
    client, session_factory, _engine, _settings = hardening_app_and_db
    brand_id, campaign_id, creator_id, profile_id, part_id = _create_campaign_graph(session_factory)

    # UTC normalization on CampaignResponse
    camp = client.get(f"/api/v1/campaigns/{campaign_id}")
    assert camp.status_code == 200
    assert camp.json()["created_at"].endswith("Z")
    assert camp.json()["updated_at"].endswith("Z")

    # Negative budget & out-of-range risk_ceiling rejected
    for overrides in (
        {"budget_usd": "-10.00"},
        {"budget_usd": "0.00"},
        {"risk_ceiling": "-0.01"},
        {"risk_ceiling": "1.01"},
    ):
        payload = {
            "brand_id": brand_id,
            "external_key": f"cmp-bad-{abs(hash(str(overrides)))}",
            "name": "Bad Campaign",
            "objective": "awareness",
            "target_category": "beauty",
            "target_region": "US",
            "budget_usd": "1000.00",
            "risk_ceiling": "0.35",
            "start_date": "2026-10-01",
            "end_date": "2026-10-31",
        }
        payload.update(overrides)
        assert client.post("/api/v1/campaigns", json=payload).status_code == 422

    # Negative participation fee rejected
    assert client.post(
        f"/api/v1/campaigns/{campaign_id}/participations",
        json={
            "creator_id": creator_id,
            "profile_id": profile_id,
            "agreed_fee_usd": "-50.00",
            "deliverables_count": 1,
            "content_format": "reel",
        },
    ).status_code == 422

    base_result = {
        "measurement_window": "7d",
        "is_final": False,
        "measured_at": "2026-10-08T05:30:00+05:30",
        "attribution_model": "click_and_view",
        "impressions": 1000,
        "reach": 800,
        "engagements": 50,
        "clicks": 40,
        "click_through_conversions": 2,
        "view_through_conversions": 1,
        "conversions": 3,
        "attributed_revenue_usd": "120.00",
        "currency": "USD",
    }
    # Invalid funnel bounds, negative revenue, and tz-naive timestamp
    for overrides in (
        {"reach": 1001},
        {"clicks": 1001},
        {"attributed_revenue_usd": "-1.00"},
        {"measured_at": "2026-10-08T00:00:00"},
    ):
        case = {**base_result, **overrides}
        assert client.post(f"/api/v1/campaign-participations/{part_id}/results", json=case).status_code == 422

    # Valid result normalizes +05:30 offset to UTC Z
    created = client.post(f"/api/v1/campaign-participations/{part_id}/results", json=base_result)
    assert created.status_code == 201
    assert created.json()["measured_at"] == "2026-10-08T00:00:00Z"


def test_campaign_result_immutability_http_and_orm(hardening_app_and_db) -> None:
    client, session_factory, _engine, _settings = hardening_app_and_db
    _brand_id, _campaign_id, _creator_id, _profile_id, part_id = _create_campaign_graph(session_factory)

    res = client.post(
        f"/api/v1/campaign-participations/{part_id}/results",
        json={
            "measurement_window": "final",
            "is_final": True,
            "measured_at": "2026-11-01T00:00:00Z",
            "attribution_model": "click_and_view",
            "impressions": 5000,
            "reach": 4000,
            "engagements": 250,
            "clicks": 100,
            "click_through_conversions": 5,
            "view_through_conversions": 5,
            "conversions": 10,
            "attributed_revenue_usd": "500.00",
            "currency": "USD",
        },
    )
    assert res.status_code == 201
    result_id = res.json()["id"]

    # HTTP 405 on direct edits/deletes, HTTP 409 on deleting parent participation
    assert client.patch(f"/api/v1/campaign-results/{result_id}", json={"impressions": 1}).status_code == 405
    assert client.put(f"/api/v1/campaign-results/{result_id}", json={"impressions": 1}).status_code == 405
    assert client.delete(f"/api/v1/campaign-results/{result_id}").status_code == 405
    assert client.delete(f"/api/v1/campaign-participations/{part_id}").status_code == 409

    # ORM-level update and delete are blocked by event listeners
    from uuid import UUID
    with session_factory() as session:
        row = session.get(CampaignResult, UUID(result_id))
        assert row is not None
        row.impressions = 9999
        with pytest.raises(ValueError, match="immutable"):
            session.flush()
        session.rollback()

    with session_factory() as session:
        row = session.get(CampaignResult, UUID(result_id))
        assert row is not None
        session.delete(row)
        with pytest.raises(ValueError, match="immutable"):
            session.flush()
        session.rollback()


def test_ml_baseline_metadata_and_ready_health_endpoints(hardening_app_and_db) -> None:
    client, _session_factory, _engine, _settings = hardening_app_and_db
    if DEFAULT_MODEL_PATH.is_file():
        pred = predict_creator_performance({"followers": 50000, "engagement_rate": 0.05})
        assert pred["model_version"] == MODEL_VERSION
        assert pred["is_synthetic_baseline"] is True

        api_pred = client.post(
            "/api/v1/ml/predict/creator",
            json={"followers": 50000, "engagement_rate": 0.05},
        )
        assert api_pred.status_code == 200
        body = api_pred.json()
        assert body["model_version"] == MODEL_VERSION
        assert body["is_preliminary"] is True
        assert body["is_synthetic"] is True

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    ready = client.get("/api/v1/ready")
    assert ready.status_code == (200 if DEFAULT_MODEL_PATH.is_file() else 503)
    if ready.status_code == 200:
        assert ready.json()["checks"] == {"database": "ok", "ml_model": "ok"}


def test_langgraph_timeout_missing_key_and_config_fallback() -> None:
    settings_missing_key = Settings(
        _env_file=None,
        app_env="test",
        llm_provider="gemini",
        llm_api_key="",
        llm_timeout_seconds=1.5,
        llm_max_retries=2,
    )
    policy = resolve_adapter_policy(settings_missing_key)
    assert policy.timeout_seconds == 1.5
    assert policy.max_retries == 2

    registry = ExplanationAdapterRegistry()
    adapter, warning = registry.resolve(None, settings=settings_missing_key)
    assert adapter.name == "deterministic_mock"
    assert warning is not None and "API key" in warning

    state = _ready_for_allocation().model_copy(
        update={"allocation_plan": _allocation_plan(feasible=True)}
    )
    recommendation = build_grounded_recommendation(state)

    class _SlowAdapter:
        name = "slow_test_adapter"

        def generate(self, _request: CampaignExplanationInput):
            time.sleep(0.3)
            raise AssertionError("Should have timed out before returning.")

    timed_out_rec, timeout_warn = _finalize_recommendation_with_adapter(
        recommendation,
        state=state,
        adapter=_SlowAdapter(),
        adapter_policy=AdapterExecutionPolicy(timeout_seconds=0.05, max_retries=0),
    )
    assert timed_out_rec.adapter_name == "deterministic_fallback"
    assert timeout_warn is not None and "timed out" in timeout_warn.lower()

    class _UnconfiguredAdapter:
        name = "unconfigured_adapter"

        def generate(self, _request: CampaignExplanationInput):
            raise AdapterConfigurationError("missing secret key xyz")

    cfg_rec, cfg_warn = _finalize_recommendation_with_adapter(
        recommendation,
        state=state,
        adapter=_UnconfiguredAdapter(),
        adapter_policy=AdapterExecutionPolicy(timeout_seconds=0.5, max_retries=0),
    )
    assert cfg_rec.adapter_name == "deterministic_fallback"
    assert cfg_warn is not None and "not configured" in cfg_warn.lower()
    assert "xyz" not in cfg_warn


def test_production_rejects_wildcard_cors() -> None:
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(
            _env_file=None,
            app_env="production",
            api_auth_enabled=True,
            app_secret_key="a" * 40,
            cors_origins="*",
        )

    bypassed = Settings.model_construct(
        app_name="SpendWise-AI",
        service_name="spendwise-ai-backend",
        app_version="0.1.0",
        app_env="production",
        app_debug=False,
        log_level="WARNING",
        api_v1_prefix="/api/v1",
        cors_origins=["*"],
    )
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        create_app(bypassed)
