"""Focused tests for M2.7 Stage 3: CampaignParticipation & CampaignResult APIs."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401 - register all seven MVP tables
from app.core.config import Settings
from app.db.base import Base
from app.db.dependencies import get_db
from app.db.models import (
    Brand,
    Campaign,
    Creator,
    CreatorMetricSnapshot,
    CreatorPlatformProfile,
)
from app.main import create_app


@pytest.fixture
def stage3_client_and_session(tmp_path: Path):
    """Create a FastAPI TestClient wired to a file-backed SQLite DB with FKs enforced."""
    db_path = tmp_path / "participations_results_api.db"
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


def _seed_graph(session_factory):
    """Seed one campaign, two creators (one active, one inactive), profiles, and snapshots."""
    with session_factory() as session:
        brand = Brand(
            name="Luma Botanics",
            slug="luma-botanics",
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
            external_key="cmp-s3-001",
            name="Stage 3 Campaign",
            objective="conversions",
            status="active",
            target_category="beauty",
            target_region="US",
            budget_usd=Decimal("25000.00"),
            risk_ceiling=Decimal("0.3500"),
            currency="USD",
            start_date=date(2026, 10, 10),
            end_date=date(2026, 10, 31),
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        creator_a = Creator(
            external_key="crt-a",
            display_name="Creator A",
            primary_category="beauty",
            country_code="US",
            primary_language="en",
            is_active=True,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        creator_b = Creator(
            external_key="crt-b",
            display_name="Creator B",
            primary_category="beauty",
            country_code="US",
            primary_language="en",
            is_active=True,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        creator_inactive = Creator(
            external_key="crt-inactive",
            display_name="Inactive Creator",
            primary_category="beauty",
            country_code="US",
            primary_language="en",
            is_active=False,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add_all([campaign, creator_a, creator_b, creator_inactive])
        session.flush()

        profile_a_ig = CreatorPlatformProfile(
            creator_id=creator_a.id,
            platform="instagram",
            handle="creator_a_ig",
            niche="beauty",
            tier="micro",
            estimated_fee_usd=Decimal("2000.00"),
            currency="USD",
            is_active=True,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        profile_a_yt = CreatorPlatformProfile(
            creator_id=creator_a.id,
            platform="youtube",
            handle="creator_a_yt",
            niche="beauty",
            tier="micro",
            estimated_fee_usd=Decimal("3000.00"),
            currency="USD",
            is_active=True,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        profile_a_inactive = CreatorPlatformProfile(
            creator_id=creator_a.id,
            platform="tiktok",
            handle="creator_a_tt_off",
            niche="beauty",
            tier="micro",
            estimated_fee_usd=Decimal("1500.00"),
            currency="USD",
            is_active=False,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        profile_b_ig = CreatorPlatformProfile(
            creator_id=creator_b.id,
            platform="instagram",
            handle="creator_b_ig",
            niche="beauty",
            tier="mid",
            estimated_fee_usd=Decimal("4000.00"),
            currency="USD",
            is_active=True,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        profile_inactive_creator = CreatorPlatformProfile(
            creator_id=creator_inactive.id,
            platform="instagram",
            handle="inactive_creator_ig",
            niche="beauty",
            tier="nano",
            estimated_fee_usd=Decimal("800.00"),
            currency="USD",
            is_active=True,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add_all(
            [profile_a_ig, profile_a_yt, profile_a_inactive, profile_b_ig, profile_inactive_creator]
        )
        session.flush()

        snap_before = CreatorMetricSnapshot(
            profile_id=profile_a_ig.id,
            captured_at=datetime(2026, 10, 1, 0, 0, 0, tzinfo=timezone.utc),
            followers_count=45000,
            avg_views=12000,
            avg_likes=1800,
            avg_comments=95,
            avg_shares=45,
            engagement_rate=Decimal("0.0431"),
            posts_last_30d=12,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        snap_after = CreatorMetricSnapshot(
            profile_id=profile_a_ig.id,
            captured_at=datetime(2026, 10, 15, 0, 0, 0, tzinfo=timezone.utc),
            followers_count=48000,
            avg_views=14000,
            avg_likes=2000,
            avg_comments=110,
            avg_shares=55,
            engagement_rate=Decimal("0.0451"),
            posts_last_30d=14,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        snap_exact_start = CreatorMetricSnapshot(
            profile_id=profile_a_yt.id,
            captured_at=datetime(2026, 10, 10, 0, 0, 0, tzinfo=timezone.utc),
            followers_count=60000,
            avg_views=18000,
            avg_likes=2400,
            avg_comments=120,
            avg_shares=60,
            engagement_rate=Decimal("0.0430"),
            posts_last_30d=8,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        profile_b_inactive = CreatorPlatformProfile(
            creator_id=creator_b.id,
            platform="tiktok",
            handle="creator_b_tt_off",
            niche="beauty",
            tier="mid",
            estimated_fee_usd=Decimal("2500.00"),
            currency="USD",
            is_active=False,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        snap_b = CreatorMetricSnapshot(
            profile_id=profile_b_ig.id,
            captured_at=datetime(2026, 10, 1, 0, 0, 0, tzinfo=timezone.utc),
            followers_count=100000,
            avg_views=30000,
            avg_likes=4000,
            avg_comments=200,
            avg_shares=100,
            engagement_rate=Decimal("0.0430"),
            posts_last_30d=10,
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add_all([snap_before, snap_after, snap_exact_start, profile_b_inactive, snap_b])
        session.commit()
        return {
            "campaign_id": str(campaign.id),
            "creator_a_id": str(creator_a.id),
            "creator_b_id": str(creator_b.id),
            "creator_inactive_id": str(creator_inactive.id),
            "profile_a_ig_id": str(profile_a_ig.id),
            "profile_a_yt_id": str(profile_a_yt.id),
            "profile_a_inactive_id": str(profile_a_inactive.id),
            "profile_b_ig_id": str(profile_b_ig.id),
            "profile_b_inactive_id": str(profile_b_inactive.id),
            "profile_inactive_creator_id": str(profile_inactive_creator.id),
            "snap_before_id": str(snap_before.id),
            "snap_after_id": str(snap_after.id),
            "snap_exact_start_id": str(snap_exact_start.id),
            "snap_b_id": str(snap_b.id),
        }


def _participation_payload(ids: dict[str, str], **overrides):
    data = {
        "creator_id": ids["creator_a_id"],
        "profile_id": ids["profile_a_ig_id"],
        "baseline_snapshot_id": ids["snap_before_id"],
        "status": "shortlisted",
        "agreed_fee_usd": "2200.00",
        "deliverables_count": 2,
        "content_format": "reel",
        "is_exclusive": False,
        "currency": "USD",
    }
    data.update(overrides)
    return data


def _result_payload(**overrides):
    data = {
        "measurement_window": "7d",
        "is_final": False,
        "measured_at": "2026-10-17T00:00:00Z",
        "attribution_model": "click_and_view",
        "impressions": 10000,
        "reach": 7500,
        "engagements": 600,
        "clicks": 150,
        "click_through_conversions": 12,
        "view_through_conversions": 8,
        "conversions": 20,
        "attributed_revenue_usd": "1800.00",
        "estimated_emv_usd": "500.00",
        "currency": "USD",
    }
    data.update(overrides)
    return data


def test_participation_crud_and_guarded_delete(stage3_client_and_session) -> None:
    client, session_factory = stage3_client_and_session
    ids = _seed_graph(session_factory)

    # Create with valid baseline snapshot.
    created = client.post(
        f"/api/v1/campaigns/{ids['campaign_id']}/participations",
        json=_participation_payload(ids),
    )
    assert created.status_code == 201
    part = created.json()
    part_id = part["id"]
    assert part["agreed_fee_usd"] == "2200.00"
    assert part["is_synthetic"] is False
    assert part["data_source"] == "manual"
    assert part["seed_version"] is None
    assert part["created_at"].endswith("Z")
    assert part["updated_at"].endswith("Z")

    # Nullable baseline_snapshot_id allowed.
    created_b = client.post(
        f"/api/v1/campaigns/{ids['campaign_id']}/participations",
        json=_participation_payload(
            ids,
            creator_id=ids["creator_b_id"],
            profile_id=ids["profile_b_ig_id"],
            baseline_snapshot_id=None,
            agreed_fee_usd="4000.00",
            is_exclusive=True,
        ),
    )
    assert created_b.status_code == 201
    part_b_id = created_b.json()["id"]

    # Get & list with filters, sorting, and pagination boundaries.
    assert client.get(f"/api/v1/campaign-participations/{part_id}").status_code == 200
    filtered = client.get(
        f"/api/v1/campaigns/{ids['campaign_id']}/participations"
        "?is_exclusive=true&sort_by=agreed_fee_usd&sort_order=desc"
    ).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["id"] == part_b_id

    for query in (
        f"status=shortlisted&creator_id={ids['creator_a_id']}&profile_id={ids['profile_a_ig_id']}&content_format=reel&is_synthetic=false",
        "sort_by=created_at&sort_order=asc",
        "sort_by=id&sort_order=desc",
    ):
        resp = client.get(f"/api/v1/campaigns/{ids['campaign_id']}/participations?{query}")
        assert resp.status_code == 200
        assert resp.json()["total"] >= 1
    assert client.get(
        f"/api/v1/campaigns/{ids['campaign_id']}/participations?offset=50"
    ).json() == {"items": [], "total": 2, "limit": 25, "offset": 50}
    assert client.get(f"/api/v1/campaigns/{ids['campaign_id']}/participations?limit=0").status_code == 422
    assert client.get(f"/api/v1/campaigns/{ids['campaign_id']}/participations?limit=101").status_code == 422
    assert client.get(f"/api/v1/campaigns/{ids['campaign_id']}/participations?offset=-1").status_code == 422
    assert client.get(f"/api/v1/campaigns/{uuid4()}/participations").status_code == 404

    # Update mutable terms.
    updated = client.patch(
        f"/api/v1/campaign-participations/{part_id}",
        json={"status": "contracted", "agreed_fee_usd": "2500.00", "deliverables_count": 3},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "contracted"
    assert updated.json()["agreed_fee_usd"] == "2500.00"
    assert updated.json()["updated_at"].endswith("Z")

    # Empty participation without results can be deleted; missing IDs return 404.
    assert client.delete(f"/api/v1/campaign-participations/{part_b_id}").status_code == 204
    assert client.get(f"/api/v1/campaign-participations/{part_b_id}").status_code == 404
    assert client.patch(
        f"/api/v1/campaign-participations/{part_b_id}",
        json={"status": "cancelled"},
    ).status_code == 404
    assert client.delete(f"/api/v1/campaign-participations/{part_b_id}").status_code == 404


def test_participation_integrity_temporal_inactive_and_immutable_fields(
    stage3_client_and_session,
) -> None:
    client, session_factory = stage3_client_and_session
    ids = _seed_graph(session_factory)
    campaign_id = ids["campaign_id"]

    # Inactive creator and inactive profile rejected for new participations (409).
    inactive_c = client.post(
        f"/api/v1/campaigns/{campaign_id}/participations",
        json=_participation_payload(
            ids,
            creator_id=ids["creator_inactive_id"],
            profile_id=ids["profile_inactive_creator_id"],
            baseline_snapshot_id=None,
        ),
    )
    assert inactive_c.status_code == 409
    assert inactive_c.json()["error"]["code"] == "CONFLICT"

    inactive_p = client.post(
        f"/api/v1/campaigns/{campaign_id}/participations",
        json=_participation_payload(
            ids,
            profile_id=ids["profile_a_inactive_id"],
            baseline_snapshot_id=None,
        ),
    )
    assert inactive_p.status_code == 409
    assert inactive_p.json()["error"]["code"] == "CONFLICT"

    # Mismatched profile/creator and baseline_snapshot/profile rejected (422).
    bad_profile = client.post(
        f"/api/v1/campaigns/{campaign_id}/participations",
        json=_participation_payload(
            ids,
            creator_id=ids["creator_a_id"],
            profile_id=ids["profile_b_ig_id"],
            baseline_snapshot_id=None,
        ),
    )
    assert bad_profile.status_code == 422
    assert bad_profile.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_snap = client.post(
        f"/api/v1/campaigns/{campaign_id}/participations",
        json=_participation_payload(ids, baseline_snapshot_id=ids["snap_b_id"]),
    )
    assert bad_snap.status_code == 422

    # Mismatched profile/creator MUST return 422 even when the profile or creator is inactive (L1).
    mismatch_inactive_profile = client.post(
        f"/api/v1/campaigns/{campaign_id}/participations",
        json=_participation_payload(
            ids,
            creator_id=ids["creator_a_id"],
            profile_id=ids["profile_b_inactive_id"],
            baseline_snapshot_id=None,
        ),
    )
    assert mismatch_inactive_profile.status_code == 422
    assert mismatch_inactive_profile.json()["error"]["code"] == "VALIDATION_ERROR"

    mismatch_inactive_creator = client.post(
        f"/api/v1/campaigns/{campaign_id}/participations",
        json=_participation_payload(
            ids,
            creator_id=ids["creator_inactive_id"],
            profile_id=ids["profile_a_ig_id"],
            baseline_snapshot_id=None,
        ),
    )
    assert mismatch_inactive_creator.status_code == 422
    assert mismatch_inactive_creator.json()["error"]["code"] == "VALIDATION_ERROR"

    # Exact baseline equality (captured_at == campaign.start_date UTC) is accepted.
    exact_start_part = client.post(
        f"/api/v1/campaigns/{campaign_id}/participations",
        json=_participation_payload(
            ids,
            profile_id=ids["profile_a_yt_id"],
            baseline_snapshot_id=ids["snap_exact_start_id"],
        ),
    )
    assert exact_start_part.status_code == 201
    assert client.delete(f"/api/v1/campaign-participations/{exact_start_part.json()['id']}").status_code == 204

    # Baseline snapshot after campaign start_date rejected (422).
    future_snap = client.post(
        f"/api/v1/campaigns/{campaign_id}/participations",
        json=_participation_payload(ids, baseline_snapshot_id=ids["snap_after_id"]),
    )
    assert future_snap.status_code == 422

    # Missing campaign/creator/profile/snapshot -> 404.
    missing = str(uuid4())
    assert client.post(f"/api/v1/campaigns/{missing}/participations", json=_participation_payload(ids)).status_code == 404
    assert client.post(f"/api/v1/campaigns/{campaign_id}/participations", json=_participation_payload(ids, creator_id=missing)).status_code == 404
    assert client.post(f"/api/v1/campaigns/{campaign_id}/participations", json=_participation_payload(ids, profile_id=missing)).status_code == 404
    assert client.post(f"/api/v1/campaigns/{campaign_id}/participations", json=_participation_payload(ids, baseline_snapshot_id=missing)).status_code == 404

    # Create valid participation, then reject duplicate creator via another profile (409).
    part = client.post(
        f"/api/v1/campaigns/{campaign_id}/participations",
        json=_participation_payload(ids),
    ).json()
    dup_creator = client.post(
        f"/api/v1/campaigns/{campaign_id}/participations",
        json=_participation_payload(
            ids,
            profile_id=ids["profile_a_yt_id"],
            baseline_snapshot_id=None,
        ),
    )
    assert dup_creator.status_code == 409

    # Immutable FK identity and provenance fields forbidden on PATCH.
    for field, value in (
        ("campaign_id", campaign_id),
        ("creator_id", ids["creator_b_id"]),
        ("profile_id", ids["profile_a_yt_id"]),
        ("baseline_snapshot_id", ids["snap_before_id"]),
        ("is_synthetic", True),
        ("data_source", "synthetic"),
        ("seed_version", "v1.0.0"),
    ):
        assert client.patch(
            f"/api/v1/campaign-participations/{part['id']}",
            json={field: value},
        ).status_code == 422
    assert client.patch(f"/api/v1/campaign-participations/{part['id']}", json={}).status_code == 422
    assert client.patch(f"/api/v1/campaign-participations/{part['id']}", json={"status": None}).status_code == 422
    for invalid_patch in (
        {"agreed_fee_usd": None},
        {"deliverables_count": None},
        {"agreed_fee_usd": "0.00"},
        {"agreed_fee_usd": "-10.00"},
        {"deliverables_count": 0},
        {"deliverables_count": 2_147_483_648},
        {"currency": "EUR"},
    ):
        assert client.patch(
            f"/api/v1/campaign-participations/{part['id']}",
            json=invalid_patch,
        ).status_code == 422, f"Expected 422 for {invalid_patch}"


def test_campaign_results_immutability_validations_and_delete_guard(
    stage3_client_and_session,
) -> None:
    client, session_factory = stage3_client_and_session
    ids = _seed_graph(session_factory)
    part = client.post(
        f"/api/v1/campaigns/{ids['campaign_id']}/participations",
        json=_participation_payload(ids),
    ).json()
    part_id = part["id"]

    # Create interim 7d result (offset timestamp normalized to UTC).
    r_7d = client.post(
        f"/api/v1/campaign-participations/{part_id}/results",
        json=_result_payload(measured_at="2026-10-17T05:30:00+05:30"),
    )
    assert r_7d.status_code == 201
    res_7d = r_7d.json()
    assert res_7d["measured_at"] == "2026-10-17T00:00:00Z"
    assert res_7d["created_at"].endswith("Z")
    assert res_7d["updated_at"].endswith("Z")
    assert res_7d["is_synthetic"] is False
    assert res_7d["data_source"] == "manual"
    assert res_7d["seed_version"] is None

    # Exact campaign start_date UTC boundary (measured_at == 2026-10-10T00:00:00Z) is allowed.
    r_exact_start = client.post(
        f"/api/v1/campaign-participations/{part_id}/results",
        json=_result_payload(measurement_window="14d", measured_at="2026-10-10T00:00:00Z"),
    )
    assert r_exact_start.status_code == 201
    assert r_exact_start.json()["measured_at"] == "2026-10-10T00:00:00Z"

    # Repeat conversions > clicks allowed; monotonicity NOT enforced.
    r_final = client.post(
        f"/api/v1/campaign-participations/{part_id}/results",
        json=_result_payload(
            measurement_window="final",
            is_final=True,
            measured_at="2026-11-02T00:00:00Z",
            attribution_model="click_through",
            impressions=8000,  # lower than interim 10000 intentionally allowed
            reach=6000,
            engagements=400,
            clicks=10,
            click_through_conversions=15,  # > clicks allowed
            view_through_conversions=0,
            conversions=15,
            estimated_emv_usd=None,
        ),
    )
    assert r_final.status_code == 201

    # Deleting participation that has results is blocked (409).
    del_blocked = client.delete(f"/api/v1/campaign-participations/{part_id}")
    assert del_blocked.status_code == 409
    assert del_blocked.json()["error"]["code"] == "CONFLICT"

    # Results are strictly immutable: PATCH/PUT/DELETE return 405.
    res_id = res_7d["id"]
    assert client.get(f"/api/v1/campaign-results/{res_id}").status_code == 200
    assert client.patch(f"/api/v1/campaign-results/{res_id}", json={"impressions": 1}).status_code == 405
    assert client.put(f"/api/v1/campaign-results/{res_id}", json=_result_payload()).status_code == 405
    assert client.delete(f"/api/v1/campaign-results/{res_id}").status_code == 405

    # Duplicate window -> 409.
    assert client.post(
        f"/api/v1/campaign-participations/{part_id}/results",
        json=_result_payload(),
    ).status_code == 409

    # Measured before campaign start_date -> 422.
    assert client.post(
        f"/api/v1/campaign-participations/{part_id}/results",
        json=_result_payload(measurement_window="30d", measured_at="2026-10-09T23:59:59Z"),
    ).status_code == 422

    # Naive timestamp, is_final mismatch, funnel bounds, sum, attribution, int32/bigint overflow, provenance.
    bigint_overflow = 9_223_372_036_854_775_808
    invalid_results = [
        _result_payload(measurement_window="30d", measured_at="2026-10-20T00:00:00"),
        _result_payload(measurement_window="30d", is_final=True),
        _result_payload(measurement_window="final", is_final=False),
        _result_payload(measurement_window="30d", reach=10001),
        _result_payload(measurement_window="30d", clicks=10001),
        _result_payload(measurement_window="30d", impressions=bigint_overflow),
        _result_payload(measurement_window="30d", impressions=bigint_overflow, reach=bigint_overflow),
        _result_payload(measurement_window="30d", engagements=bigint_overflow),
        _result_payload(measurement_window="30d", impressions=bigint_overflow, clicks=bigint_overflow),
        _result_payload(measurement_window="30d", conversions=99),
        _result_payload(measurement_window="30d", attribution_model="click_through", view_through_conversions=1, click_through_conversions=19),
        _result_payload(measurement_window="30d", attribution_model="view_through", click_through_conversions=1, view_through_conversions=19),
        _result_payload(measurement_window="30d", conversions=2_147_483_648, click_through_conversions=2_147_483_648, view_through_conversions=0),
        _result_payload(measurement_window="30d", currency="EUR"),
        _result_payload(measurement_window="30d", is_synthetic=True),
    ]
    for case in invalid_results:
        resp = client.post(f"/api/v1/campaign-participations/{part_id}/results", json=case)
        assert resp.status_code == 422, f"Expected 422 for {case}"

    # List by participation & across campaign with filters, sorting, and pagination bounds.
    by_part = client.get(f"/api/v1/campaign-participations/{part_id}/results?is_final=true").json()
    assert by_part["total"] == 1
    assert by_part["items"][0]["measurement_window"] == "final"

    by_campaign = client.get(f"/api/v1/campaigns/{ids['campaign_id']}/results?sort_by=measured_at&sort_order=asc").json()
    assert by_campaign["total"] == 3
    assert [i["measurement_window"] for i in by_campaign["items"]] == ["14d", "7d", "final"]

    for query in (
        "measurement_window=7d&attribution_model=click_and_view&is_synthetic=false",
        "measured_from=2026-10-10T00:00:00Z&measured_to=2026-10-20T00:00:00Z",
        "sort_by=impressions&sort_order=desc",
        "sort_by=conversions&sort_order=asc",
        "sort_by=attributed_revenue_usd&sort_order=desc",
        "sort_by=id&sort_order=asc",
    ):
        assert client.get(f"/api/v1/campaigns/{ids['campaign_id']}/results?{query}").status_code == 200
    assert client.get(f"/api/v1/campaigns/{ids['campaign_id']}/results?offset=50").json() == {
        "items": [],
        "total": 3,
        "limit": 25,
        "offset": 50,
    }
    assert client.get(f"/api/v1/campaigns/{ids['campaign_id']}/results?limit=0").status_code == 422
    assert client.get(f"/api/v1/campaigns/{ids['campaign_id']}/results?limit=101").status_code == 422
    assert client.get(f"/api/v1/campaigns/{ids['campaign_id']}/results?offset=-1").status_code == 422

    # Naive query timestamp & inverted range -> 422.
    assert client.get(f"/api/v1/campaigns/{ids['campaign_id']}/results?measured_from=2026-10-17T00:00:00").status_code == 422
    assert client.get(
        f"/api/v1/campaigns/{ids['campaign_id']}/results"
        "?measured_from=2026-11-01T00:00:00Z&measured_to=2026-10-01T00:00:00Z"
    ).status_code == 422

    # Missing IDs -> 404.
    missing = str(uuid4())
    assert client.get(f"/api/v1/campaign-participations/{missing}/results").status_code == 404
    assert client.post(f"/api/v1/campaign-participations/{missing}/results", json=_result_payload()).status_code == 404
    assert client.get(f"/api/v1/campaigns/{missing}/results").status_code == 404
    assert client.get(f"/api/v1/campaign-results/{missing}").status_code == 404

    openapi = client.get("/api/v1/openapi.json").json()
    assert {
        "/api/v1/campaigns/{campaign_id}/participations",
        "/api/v1/campaign-participations/{participation_id}",
        "/api/v1/campaign-participations/{participation_id}/results",
        "/api/v1/campaigns/{campaign_id}/results",
        "/api/v1/campaign-results/{result_id}",
    } <= set(openapi["paths"])
    for schema_name in ("ParticipationResponse", "CampaignResultResponse"):
        assert openapi["components"]["schemas"][schema_name]["properties"]["data_source"]["enum"] == [
            "synthetic",
            "imported",
            "manual",
            "verified",
        ]
    # L2: all four result endpoints must be tagged exclusively with "campaign-results".
    for path, method in (
        ("/api/v1/campaign-participations/{participation_id}/results", "get"),
        ("/api/v1/campaign-participations/{participation_id}/results", "post"),
        ("/api/v1/campaigns/{campaign_id}/results", "get"),
        ("/api/v1/campaign-results/{result_id}", "get"),
    ):
        assert openapi["paths"][path][method]["tags"] == ["campaign-results"]
