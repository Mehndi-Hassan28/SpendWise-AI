"""Focused tests for M2.7 Stage 2: Campaign APIs."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401 - register all seven MVP tables
from app.core.config import Settings
from app.db.base import Base
from app.db.dependencies import get_db
from app.db.models import Brand, CampaignParticipation, Creator, CreatorPlatformProfile
from app.main import create_app


@pytest.fixture
def campaign_client_and_session(tmp_path: Path):
    """Create a FastAPI TestClient wired to a file-backed SQLite DB with FKs enforced."""
    db_path = tmp_path / "campaigns_api.db"
    engine = create_engine(f"sqlite:///{db_path}")

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session_factory = sessionmaker(
        bind=engine,
        class_=Session,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    test_app: FastAPI = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            log_level="WARNING",
            app_secret_key="test-placeholder-secret",
        )
    )

    def _override_get_db():
        session = session_factory()
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    test_app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(test_app) as client:
            yield client, session_factory
    finally:
        test_app.dependency_overrides.clear()
        engine.dispose()


def _seed_brand(session_factory, slug: str = "luma-botanics") -> str:
    with session_factory() as session:
        brand = Brand(
            name="Luma Botanics",
            slug=slug,
            industry="beauty",
            primary_region="US",
            brand_safety_tier="strict",
            currency="USD",
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add(brand)
        session.commit()
        return str(brand.id)


def _campaign_payload(brand_id: str, **overrides):
    data = {
        "brand_id": brand_id,
        "external_key": "cmp-manual-001",
        "name": "Winter Serum Launch",
        "objective": "conversions",
        "status": "draft",
        "target_category": "beauty",
        "target_region": "US",
        "target_platform": "instagram",
        "budget_usd": "25000.00",
        "risk_ceiling": "0.3500",
        "currency": "USD",
        "start_date": "2026-12-01",
        "end_date": "2026-12-20",
        "notes": "Initial draft",
    }
    data.update(overrides)
    return data


def test_campaign_crud_lifecycle_and_guarded_delete(campaign_client_and_session) -> None:
    client, session_factory = campaign_client_and_session
    brand_id = _seed_brand(session_factory)

    created = client.post("/api/v1/campaigns", json=_campaign_payload(brand_id))
    assert created.status_code == 201
    campaign = created.json()
    campaign_id = campaign["id"]
    assert campaign["brand_id"] == brand_id
    assert campaign["budget_usd"] == "25000.00"
    assert campaign["risk_ceiling"] == "0.3500"
    assert campaign["is_synthetic"] is False
    assert campaign["data_source"] == "manual"
    assert campaign["seed_version"] is None

    assert client.get(f"/api/v1/campaigns/{campaign_id}").status_code == 200

    # Partial update works and allows clearing nullable target_platform and notes.
    updated = client.patch(
        f"/api/v1/campaigns/{campaign_id}",
        json={"name": "Winter Launch v2", "target_platform": None, "notes": None},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Winter Launch v2"
    assert updated.json()["target_platform"] is None
    assert updated.json()["notes"] is None

    # Empty draft and planned campaigns can be deleted.
    assert client.delete(f"/api/v1/campaigns/{campaign_id}").status_code == 204
    assert client.get(f"/api/v1/campaigns/{campaign_id}").status_code == 404
    assert client.delete(f"/api/v1/campaigns/{campaign_id}").status_code == 404

    planned = client.post(
        "/api/v1/campaigns",
        json=_campaign_payload(brand_id, external_key="cmp-planned", status="planned"),
    ).json()
    assert client.delete(f"/api/v1/campaigns/{planned['id']}").status_code == 204
    assert client.get(f"/api/v1/campaigns/{planned['id']}").status_code == 404

    # Active, completed, and cancelled campaigns cannot be deleted (409).
    for non_deletable_status in ("active", "completed", "cancelled"):
        non_del = client.post(
            "/api/v1/campaigns",
            json=_campaign_payload(
                brand_id,
                external_key=f"cmp-{non_deletable_status}",
                status=non_deletable_status,
            ),
        ).json()
        del_resp = client.delete(f"/api/v1/campaigns/{non_del['id']}")
        assert del_resp.status_code == 409
        assert del_resp.json()["error"]["code"] == "CONFLICT"
        assert client.get(f"/api/v1/campaigns/{non_del['id']}").status_code == 200

    # Draft campaign with existing participation cannot be deleted (409).
    with_part = client.post(
        "/api/v1/campaigns",
        json=_campaign_payload(brand_id, external_key="cmp-with-part", status="draft"),
    ).json()
    with session_factory() as session:
        creator = Creator(
            external_key="crt-guard",
            display_name="Guard Creator",
            primary_category="beauty",
            country_code="US",
            primary_language="en",
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add(creator)
        session.flush()
        profile = CreatorPlatformProfile(
            creator_id=creator.id,
            platform="instagram",
            handle="guard_creator",
            niche="beauty",
            tier="micro",
            estimated_fee_usd=Decimal("1000.00"),
            currency="USD",
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add(profile)
        session.flush()
        session.add(
            CampaignParticipation(
                campaign_id=UUID(with_part["id"]),
                creator_id=creator.id,
                profile_id=profile.id,
                baseline_snapshot_id=None,
                status="shortlisted",
                agreed_fee_usd=Decimal("1000.00"),
                deliverables_count=1,
                content_format="reel",
                is_exclusive=False,
                currency="USD",
                is_synthetic=False,
                data_source="manual",
                seed_version=None,
            )
        )
        session.commit()

    del_part = client.delete(f"/api/v1/campaigns/{with_part['id']}")
    assert del_part.status_code == 409
    assert del_part.json()["error"]["code"] == "CONFLICT"
    assert "participations" in del_part.json()["error"]["message"].lower()


def test_campaign_validation_immutable_fields_and_conflicts(campaign_client_and_session) -> None:
    client, session_factory = campaign_client_and_session
    brand_a = _seed_brand(session_factory, slug="brand-a")
    brand_b = _seed_brand(session_factory, slug="brand-b")

    # Missing brand -> 404.
    assert client.post("/api/v1/campaigns", json=_campaign_payload(str(uuid4()))).status_code == 404

    # Server-owned fields rejected on create.
    for field, value in (
        ("id", str(uuid4())),
        ("created_at", "2026-01-01T00:00:00Z"),
        ("updated_at", "2026-01-01T00:00:00Z"),
        ("is_synthetic", True),
        ("data_source", "synthetic"),
        ("seed_version", "v1.0.0"),
    ):
        assert client.post("/api/v1/campaigns", json=_campaign_payload(brand_a, **{field: value})).status_code == 422

    # Invalid dates, budget, risk_ceiling, currency -> 422.
    assert client.post("/api/v1/campaigns", json=_campaign_payload(brand_a, start_date="2026-12-20", end_date="2026-12-01")).status_code == 422
    assert client.post("/api/v1/campaigns", json=_campaign_payload(brand_a, budget_usd="0.00")).status_code == 422
    assert client.post("/api/v1/campaigns", json=_campaign_payload(brand_a, risk_ceiling="1.5000")).status_code == 422
    assert client.post("/api/v1/campaigns", json=_campaign_payload(brand_a, currency="EUR")).status_code == 422

    created = client.post("/api/v1/campaigns", json=_campaign_payload(brand_a)).json()
    campaign_id = created["id"]

    # Duplicate external_key -> 409.
    dup = client.post("/api/v1/campaigns", json=_campaign_payload(brand_b))
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "CONFLICT"

    # brand_id and external_key cannot be changed via PATCH.
    assert client.patch(f"/api/v1/campaigns/{campaign_id}", json={"brand_id": brand_b}).status_code == 422
    assert client.patch(f"/api/v1/campaigns/{campaign_id}", json={"external_key": "cmp-renamed"}).status_code == 422
    assert client.patch(f"/api/v1/campaigns/{campaign_id}", json={}).status_code == 422
    assert client.patch(f"/api/v1/campaigns/{campaign_id}", json={"name": None}).status_code == 422

    # PATCH checks effective end_date >= start_date in both directions.
    bad_end = client.patch(f"/api/v1/campaigns/{campaign_id}", json={"end_date": "2026-11-01"})
    assert bad_end.status_code == 422
    assert bad_end.json()["error"]["code"] == "VALIDATION_ERROR"
    bad_start = client.patch(f"/api/v1/campaigns/{campaign_id}", json={"start_date": "2027-01-01"})
    assert bad_start.status_code == 422
    assert bad_start.json()["error"]["code"] == "VALIDATION_ERROR"

    # Missing campaign_id on GET and PATCH returns 404.
    missing_id = str(uuid4())
    assert client.get(f"/api/v1/campaigns/{missing_id}").status_code == 404
    assert client.patch(f"/api/v1/campaigns/{missing_id}", json={"name": "Nope"}).status_code == 404

    # risk_ceiling boundary values 0 and 1 are accepted.
    r0 = client.post("/api/v1/campaigns", json=_campaign_payload(brand_a, external_key="cmp-r0", risk_ceiling="0.0000"))
    r1 = client.post("/api/v1/campaigns", json=_campaign_payload(brand_a, external_key="cmp-r1", risk_ceiling="1.0000"))
    assert r0.status_code == 201 and r0.json()["risk_ceiling"] == "0.0000"
    assert r1.status_code == 201 and r1.json()["risk_ceiling"] == "1.0000"


def test_campaign_filtering_sorting_pagination_and_openapi(campaign_client_and_session) -> None:
    client, session_factory = campaign_client_and_session
    brand_a = _seed_brand(session_factory, slug="brand-alpha")
    brand_b = _seed_brand(session_factory, slug="brand-beta")

    client.post("/api/v1/campaigns", json=_campaign_payload(brand_a, external_key="cmp-1", name="Alpha_100%", start_date="2026-10-01", end_date="2026-10-15", budget_usd="10000.00", status="planned", objective="awareness"))
    client.post("/api/v1/campaigns", json=_campaign_payload(brand_a, external_key="cmp-2", name="Beta Drop", start_date="2026-11-01", end_date="2026-11-15", budget_usd="30000.00", status="active", objective="launch"))
    client.post("/api/v1/campaigns", json=_campaign_payload(brand_b, external_key="cmp-3", name="Gamma Push", start_date="2026-12-01", end_date="2026-12-15", budget_usd="20000.00", status="draft", objective="conversions"))

    by_brand = client.get(f"/api/v1/campaigns?brand_id={brand_a}&sort_by=budget_usd&sort_order=desc").json()
    assert by_brand["total"] == 2
    assert [i["external_key"] for i in by_brand["items"]] == ["cmp-2", "cmp-1"]

    by_status = client.get("/api/v1/campaigns?status=planned").json()
    assert by_status["total"] == 1
    assert by_status["items"][0]["external_key"] == "cmp-1"

    by_dates = client.get("/api/v1/campaigns?start_date_from=2026-11-01&start_date_to=2026-12-01").json()
    assert by_dates["total"] == 2

    # Invalid date range & whitespace-only filters rejected with 422.
    assert client.get("/api/v1/campaigns?start_date_from=2026-12-10&start_date_to=2026-12-01").status_code == 422
    assert client.get("/api/v1/campaigns?search=%20%20").status_code == 422
    assert client.get("/api/v1/campaigns?target_category=%20%20").status_code == 422
    assert client.get("/api/v1/campaigns?search=%25").json()["items"][0]["external_key"] == "cmp-1"

    # Additional filters and offset > total.
    assert client.get("/api/v1/campaigns?objective=launch").json()["total"] == 1
    assert client.get("/api/v1/campaigns?target_platform=instagram").json()["total"] == 3
    assert client.get("/api/v1/campaigns?is_synthetic=false").json()["total"] == 3
    assert client.get("/api/v1/campaigns?is_synthetic=true").json()["total"] == 0
    past_end = client.get("/api/v1/campaigns?offset=50")
    assert past_end.status_code == 200
    assert past_end.json() == {"items": [], "total": 3, "limit": 25, "offset": 50}

    paths = set(client.get("/api/v1/openapi.json").json()["paths"])
    assert {
        "/api/v1/campaigns",
        "/api/v1/campaigns/{campaign_id}",
    } <= paths
