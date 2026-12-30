"""Focused tests for M2.7 Stage 2: Creator & CreatorPlatformProfile APIs."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401 - register all seven MVP tables
from app.core.config import Settings
from app.db.base import Base
from app.db.dependencies import get_db
from app.db.models import Brand, Campaign, CampaignParticipation, Creator, CreatorPlatformProfile
from app.main import create_app


@pytest.fixture
def stage2_client_and_session(tmp_path: Path):
    """Create a FastAPI TestClient wired to a file-backed SQLite DB with FKs enforced."""
    db_path = tmp_path / "creators_api.db"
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


def _creator_payload(**overrides):
    data = {
        "external_key": "crt-manual-001",
        "display_name": "Maya Lin",
        "primary_category": "beauty",
        "country_code": "us",
        "primary_language": "en",
        "brand_safety_score": "0.9200",
        "is_active": True,
    }
    data.update(overrides)
    return data


def _profile_payload(**overrides):
    data = {
        "platform": "instagram",
        "handle": "  MayaLin.Beauty  ",
        "profile_url": "https://example.invalid/instagram/mayalin.beauty",
        "niche": "skincare",
        "tier": "micro",
        "estimated_fee_usd": "2500.00",
        "min_fee_usd": "2000.00",
        "max_fee_usd": "3200.00",
        "currency": "USD",
        "is_verified_account": True,
        "is_active": True,
    }
    data.update(overrides)
    return data


def test_creator_and_profile_lifecycle_and_safe_deactivation(stage2_client_and_session) -> None:
    client, _ = stage2_client_and_session

    created = client.post("/api/v1/creators", json=_creator_payload())
    assert created.status_code == 201
    creator = created.json()
    creator_id = creator["id"]
    assert creator["country_code"] == "US"
    assert creator["brand_safety_score"] == "0.9200"
    assert creator["is_synthetic"] is False
    assert creator["data_source"] == "manual"
    assert creator["seed_version"] is None

    # Create a profile under the creator.
    prof_resp = client.post(f"/api/v1/creators/{creator_id}/profiles", json=_profile_payload())
    assert prof_resp.status_code == 201
    profile = prof_resp.json()
    profile_id = profile["id"]
    assert profile["creator_id"] == creator_id
    assert profile["handle"] == "mayalin.beauty"
    assert profile["estimated_fee_usd"] == "2500.00"
    assert profile["is_synthetic"] is False
    assert profile["data_source"] == "manual"

    # Detail endpoint includes linked profiles.
    detail = client.get(f"/api/v1/creators/{creator_id}")
    assert detail.status_code == 200
    assert len(detail.json()["profiles"]) == 1
    assert detail.json()["profiles"][0]["id"] == profile_id

    # Update creator and profile.
    upd_creator = client.patch(
        f"/api/v1/creators/{creator_id}",
        json={"display_name": "Maya Lin Updated", "brand_safety_score": None},
    )
    assert upd_creator.status_code == 200
    assert upd_creator.json()["display_name"] == "Maya Lin Updated"
    assert upd_creator.json()["brand_safety_score"] is None

    upd_prof = client.patch(
        f"/api/v1/creator-profiles/{profile_id}",
        json={"tier": "mid", "max_fee_usd": "4000.00"},
    )
    assert upd_prof.status_code == 200
    assert upd_prof.json()["tier"] == "mid"
    assert upd_prof.json()["max_fee_usd"] == "4000.00"

    # Direct profile lookup works.
    assert client.get(f"/api/v1/creator-profiles/{profile_id}").status_code == 200

    # Safe deactivation (idempotent) preserves records and history.
    deact_prof = client.post(f"/api/v1/creator-profiles/{profile_id}/deactivate")
    assert deact_prof.status_code == 200
    assert deact_prof.json()["is_active"] is False
    assert client.post(f"/api/v1/creator-profiles/{profile_id}/deactivate").status_code == 200

    deact_creator = client.post(f"/api/v1/creators/{creator_id}/deactivate")
    assert deact_creator.status_code == 200
    assert deact_creator.json()["is_active"] is False
    assert client.post(f"/api/v1/creators/{creator_id}/deactivate").status_code == 200

    # Hard DELETE is intentionally disallowed on creators and profiles.
    assert client.delete(f"/api/v1/creators/{creator_id}").status_code == 405
    assert client.delete(f"/api/v1/creator-profiles/{profile_id}").status_code == 405

    # Nullable profile_url, min_fee_usd, and max_fee_usd can be cleared explicitly.
    cleared = client.patch(
        f"/api/v1/creator-profiles/{profile_id}",
        json={"profile_url": None, "min_fee_usd": None, "max_fee_usd": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["profile_url"] is None
    assert cleared.json()["min_fee_usd"] is None
    assert cleared.json()["max_fee_usd"] is None


def test_deactivation_preserves_existing_participation_history(
    stage2_client_and_session,
) -> None:
    client, session_factory = stage2_client_and_session
    creator = client.post("/api/v1/creators", json=_creator_payload(external_key="crt-hist")).json()
    profile = client.post(
        f"/api/v1/creators/{creator['id']}/profiles",
        json=_profile_payload(handle="hist_creator"),
    ).json()

    with session_factory() as session:
        brand = Brand(
            name="History Brand",
            slug="history-brand",
            industry="beauty",
            primary_region="US",
            brand_safety_tier="standard",
            currency="USD",
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add(brand)
        session.flush()
        campaign = Campaign(
            brand_id=brand.id,
            external_key="cmp-hist-001",
            name="History Campaign",
            objective="awareness",
            status="completed",
            target_category="beauty",
            target_region="US",
            budget_usd=Decimal("5000.00"),
            risk_ceiling=Decimal("0.3500"),
            currency="USD",
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 15),
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add(campaign)
        session.flush()
        part = CampaignParticipation(
            campaign_id=campaign.id,
            creator_id=UUID(creator["id"]),
            profile_id=UUID(profile["id"]),
            baseline_snapshot_id=None,
            status="completed",
            agreed_fee_usd=Decimal("2500.00"),
            deliverables_count=1,
            content_format="reel",
            is_exclusive=False,
            currency="USD",
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add(part)
        session.commit()
        part_id = part.id

    assert client.post(f"/api/v1/creator-profiles/{profile['id']}/deactivate").status_code == 200
    assert client.post(f"/api/v1/creators/{creator['id']}/deactivate").status_code == 200

    with session_factory() as session:
        kept = session.scalar(
            select(CampaignParticipation).where(CampaignParticipation.id == part_id)
        )
        assert kept is not None
        assert kept.creator_id == UUID(creator["id"])
        assert kept.profile_id == UUID(profile["id"])


def test_creator_and_profile_validation_conflicts_and_forbidden_fields(
    stage2_client_and_session,
) -> None:
    client, _ = stage2_client_and_session

    # Server-owned fields rejected on Creator create.
    for field, value in (
        ("id", str(uuid4())),
        ("created_at", "2026-01-01T00:00:00Z"),
        ("updated_at", "2026-01-01T00:00:00Z"),
        ("is_synthetic", True),
        ("data_source", "synthetic"),
        ("seed_version", "v1.0.0"),
    ):
        resp = client.post("/api/v1/creators", json=_creator_payload(**{field: value}))
        assert resp.status_code == 422, f"Expected 422 for {field}"

    # Invalid country code and brand safety score rejected.
    assert client.post("/api/v1/creators", json=_creator_payload(country_code="USA")).status_code == 422
    assert client.post("/api/v1/creators", json=_creator_payload(country_code="12")).status_code == 422
    assert client.post("/api/v1/creators", json=_creator_payload(brand_safety_score="1.5000")).status_code == 422

    created = client.post("/api/v1/creators", json=_creator_payload()).json()
    creator_id = created["id"]

    # Duplicate external_key -> 409.
    dup_creator = client.post("/api/v1/creators", json=_creator_payload(display_name="Other"))
    assert dup_creator.status_code == 409
    assert dup_creator.json()["error"]["code"] == "CONFLICT"

    # external_key and provenance forbidden on Creator PATCH; empty PATCH rejected.
    assert client.patch(f"/api/v1/creators/{creator_id}", json={"external_key": "new-key"}).status_code == 422
    assert client.patch(f"/api/v1/creators/{creator_id}", json={"is_synthetic": True}).status_code == 422
    assert client.patch(f"/api/v1/creators/{creator_id}", json={}).status_code == 422
    assert client.patch(f"/api/v1/creators/{creator_id}", json={"display_name": None}).status_code == 422

    # Missing creator -> 404 on profile list/create/get/patch/deactivate.
    missing_id = str(uuid4())
    assert client.get(f"/api/v1/creators/{missing_id}").status_code == 404
    assert client.get(f"/api/v1/creators/{missing_id}/profiles").status_code == 404
    assert client.post(f"/api/v1/creators/{missing_id}/profiles", json=_profile_payload()).status_code == 404
    assert client.post(f"/api/v1/creators/{missing_id}/deactivate").status_code == 404
    assert client.get(f"/api/v1/creator-profiles/{missing_id}").status_code == 404
    assert client.patch(f"/api/v1/creator-profiles/{missing_id}", json={"tier": "mid"}).status_code == 404
    assert client.post(f"/api/v1/creator-profiles/{missing_id}/deactivate").status_code == 404

    # Profile validation: leading @, bad URL, fee range, non-USD, server-owned fields.
    assert client.post(f"/api/v1/creators/{creator_id}/profiles", json=_profile_payload(handle="@maya")).status_code == 422
    assert client.post(f"/api/v1/creators/{creator_id}/profiles", json=_profile_payload(handle="has space")).status_code == 422
    assert client.post(f"/api/v1/creators/{creator_id}/profiles", json=_profile_payload(profile_url="javascript:alert(1)")).status_code == 422
    assert client.post(f"/api/v1/creators/{creator_id}/profiles", json=_profile_payload(min_fee_usd="5000.00", max_fee_usd="2000.00")).status_code == 422
    assert client.post(f"/api/v1/creators/{creator_id}/profiles", json=_profile_payload(currency="EUR")).status_code == 422
    assert client.post(f"/api/v1/creators/{creator_id}/profiles", json=_profile_payload(creator_id=missing_id)).status_code == 422
    assert client.post(f"/api/v1/creators/{creator_id}/profiles", json=_profile_payload(is_synthetic=True)).status_code == 422

    profile = client.post(f"/api/v1/creators/{creator_id}/profiles", json=_profile_payload()).json()
    profile_id = profile["id"]

    # Duplicate (platform, handle) -> 409.
    dup_prof = client.post(f"/api/v1/creators/{creator_id}/profiles", json=_profile_payload())
    assert dup_prof.status_code == 409
    assert dup_prof.json()["error"]["code"] == "CONFLICT"

    # PATCH checks effective min_fee_usd <= max_fee_usd against existing DB row.
    bad_range = client.patch(
        f"/api/v1/creator-profiles/{profile_id}",
        json={"min_fee_usd": "9000.00"},
    )
    assert bad_range.status_code == 422
    assert bad_range.json()["error"]["code"] == "VALIDATION_ERROR"

    # PATCH moving (platform, handle) onto another existing profile returns 409.
    second_prof = client.post(
        f"/api/v1/creators/{creator_id}/profiles",
        json=_profile_payload(platform="youtube", handle="mayalin.yt"),
    ).json()
    dup_patch = client.patch(
        f"/api/v1/creator-profiles/{second_prof['id']}",
        json={"platform": profile["platform"], "handle": profile["handle"]},
    )
    assert dup_patch.status_code == 409
    assert dup_patch.json()["error"]["code"] == "CONFLICT"


def test_creator_and_profile_filtering_pagination_and_openapi(stage2_client_and_session) -> None:
    client, session_factory = stage2_client_and_session

    c1 = client.post("/api/v1/creators", json=_creator_payload(external_key="crt-a", display_name="Aanya", primary_category="beauty", country_code="US", brand_safety_score="0.9500")).json()
    c2 = client.post("/api/v1/creators", json=_creator_payload(external_key="crt-b", display_name="Blake_100%", primary_category="fitness", country_code="GB", brand_safety_score="0.7000")).json()
    with session_factory() as session:
        session.add(
            Creator(
                external_key="crt-syn",
                display_name="Camila Synthetic",
                primary_category="beauty",
                country_code="US",
                primary_language="en",
                brand_safety_score=None,
                is_active=False,
                is_synthetic=True,
                data_source="synthetic",
                seed_version="v1.0.0",
            )
        )
        session.commit()

    page1 = client.get("/api/v1/creators?limit=2&offset=0&sort_by=display_name&sort_order=asc").json()
    page2 = client.get("/api/v1/creators?limit=2&offset=2&sort_by=display_name&sort_order=asc").json()
    assert page1["total"] == 3
    assert [i["external_key"] for i in page1["items"]] == ["crt-a", "crt-b"]
    assert [i["external_key"] for i in page2["items"]] == ["crt-syn"]

    filtered = client.get("/api/v1/creators?primary_category=beauty&is_active=true&min_brand_safety_score=0.9").json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["id"] == c1["id"]

    # Escaped LIKE wildcards + blank filter rejected.
    assert client.get("/api/v1/creators?search=%25").json()["items"][0]["id"] == c2["id"]
    assert client.get("/api/v1/creators?search=%20%20").status_code == 422
    assert client.get("/api/v1/creators?primary_category=%20%20").status_code == 422

    # country_code filter normalizes case and rejects non-ASCII-alpha values with 422.
    us_creators = client.get("/api/v1/creators?country_code=us").json()
    assert us_creators["total"] == 2
    for bad_country in ("12", "U$"):
        resp = client.get(f"/api/v1/creators?country_code={bad_country}")
        assert resp.status_code == 422, f"Expected 422 for country_code={bad_country!r}"
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR"

    # min_brand_safety_score boundaries.
    assert client.get("/api/v1/creators?min_brand_safety_score=0").json()["total"] == 2
    assert client.get("/api/v1/creators?min_brand_safety_score=1").json()["total"] == 0
    assert client.get("/api/v1/creators?min_brand_safety_score=1.1").status_code == 422

    # Sorting options, descending order, and offset > total.
    by_key_desc = client.get("/api/v1/creators?sort_by=external_key&sort_order=desc").json()
    assert [i["external_key"] for i in by_key_desc["items"]] == ["crt-syn", "crt-b", "crt-a"]
    assert client.get("/api/v1/creators?sort_by=created_at&sort_order=desc").status_code == 200
    assert client.get("/api/v1/creators?sort_by=id&sort_order=desc").status_code == 200
    past_end = client.get("/api/v1/creators?offset=50")
    assert past_end.status_code == 200
    assert past_end.json() == {"items": [], "total": 3, "limit": 25, "offset": 50}

    # Profile list filters & pagination.
    client.post(f"/api/v1/creators/{c1['id']}/profiles", json=_profile_payload(platform="instagram", handle="aanya_ig", tier="micro", estimated_fee_usd="1500.00"))
    client.post(f"/api/v1/creators/{c1['id']}/profiles", json=_profile_payload(platform="youtube", handle="aanya_yt", tier="mid", estimated_fee_usd="4000.00"))
    prof_page = client.get(f"/api/v1/creators/{c1['id']}/profiles?platform=youtube&sort_by=estimated_fee_usd&sort_order=desc").json()
    assert prof_page["total"] == 1
    assert prof_page["items"][0]["handle"] == "aanya_yt"
    assert client.get(f"/api/v1/creators/{c1['id']}/profiles?search=%20%20").status_code == 422

    openapi = client.get("/api/v1/openapi.json").json()
    paths = set(openapi["paths"])
    assert {
        "/api/v1/creators",
        "/api/v1/creators/{creator_id}",
        "/api/v1/creators/{creator_id}/deactivate",
        "/api/v1/creators/{creator_id}/profiles",
        "/api/v1/creator-profiles/{profile_id}",
        "/api/v1/creator-profiles/{profile_id}/deactivate",
    } <= paths

    # OpenAPI exposes data_source enum on Creator, Profile, and Campaign response schemas.
    expected_sources = ["synthetic", "imported", "manual", "verified"]
    schemas = openapi["components"]["schemas"]
    for schema_name in ("CreatorResponse", "CreatorPlatformProfileResponse", "CampaignResponse"):
        assert schemas[schema_name]["properties"]["data_source"]["enum"] == expected_sources
