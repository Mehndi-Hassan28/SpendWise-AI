"""Focused tests for M2.7 Stage 3: append-only CreatorMetricSnapshot APIs."""

from __future__ import annotations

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
from app.db.models import Creator, CreatorPlatformProfile
from app.main import create_app


@pytest.fixture
def snapshot_client_and_session(tmp_path: Path):
    """Create a FastAPI TestClient wired to a file-backed SQLite DB with FKs enforced."""
    db_path = tmp_path / "snapshots_api.db"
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


def _seed_profile(session_factory, *, handle: str = "maya_ig") -> str:
    with session_factory() as session:
        creator = Creator(
            external_key=f"crt-{handle}",
            display_name="Maya Lin",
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
            handle=handle,
            niche="beauty",
            tier="micro",
            estimated_fee_usd=Decimal("2000.00"),
            currency="USD",
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add(profile)
        session.commit()
        return str(profile.id)


def _snapshot_payload(**overrides):
    data = {
        "captured_at": "2026-10-01T05:30:00+05:30",
        "followers_count": 45000,
        "follower_growth_rate_30d": "0.0520",
        "avg_views": 12000,
        "avg_likes": 1800,
        "avg_comments": 95,
        "avg_shares": 45,
        "engagement_rate": "0.0431",
        "posts_last_30d": 12,
        "engagement_volatility": "0.1200",
        "audience_authenticity_score": "0.9300",
        "suspicious_spike_flag": False,
        "audience_summary": {"top_countries": {"US": 0.62}},
    }
    data.update(overrides)
    return data


def test_snapshot_append_get_list_and_immutability(snapshot_client_and_session) -> None:
    client, session_factory = snapshot_client_and_session
    profile_id = _seed_profile(session_factory)

    # Create normalizes offset timestamp to UTC and sets manual provenance.
    created = client.post(
        f"/api/v1/creator-profiles/{profile_id}/snapshots",
        json=_snapshot_payload(),
    )
    assert created.status_code == 201
    snap = created.json()
    snap_id = snap["id"]
    assert snap["profile_id"] == profile_id
    assert snap["captured_at"] == "2026-10-01T00:00:00Z"
    assert snap["created_at"].endswith("Z")
    assert snap["engagement_rate"] == "0.0431"
    assert snap["audience_summary"] == {"top_countries": {"US": 0.62}}
    assert snap["is_synthetic"] is False
    assert snap["data_source"] == "manual"
    assert snap["seed_version"] is None
    assert "updated_at" not in snap

    fetched = client.get(f"/api/v1/creator-metric-snapshots/{snap_id}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == snap_id
    assert fetched.json()["captured_at"] == "2026-10-01T00:00:00Z"
    assert fetched.json()["created_at"].endswith("Z")

    # Strictly append-only: PATCH, PUT, DELETE return 405.
    assert client.patch(f"/api/v1/creator-metric-snapshots/{snap_id}", json={"followers_count": 1}).status_code == 405
    assert client.put(f"/api/v1/creator-metric-snapshots/{snap_id}", json=_snapshot_payload()).status_code == 405
    assert client.delete(f"/api/v1/creator-metric-snapshots/{snap_id}").status_code == 405

    # Missing profile / snapshot -> 404.
    missing_id = str(uuid4())
    assert client.get(f"/api/v1/creator-profiles/{missing_id}/snapshots").status_code == 404
    assert client.post(f"/api/v1/creator-profiles/{missing_id}/snapshots", json=_snapshot_payload()).status_code == 404
    assert client.get(f"/api/v1/creator-metric-snapshots/{missing_id}").status_code == 404


def test_snapshot_validation_duplicates_and_bounds(snapshot_client_and_session) -> None:
    client, session_factory = snapshot_client_and_session
    profile_id = _seed_profile(session_factory)

    # Server-owned fields rejected.
    for field, value in (
        ("id", str(uuid4())),
        ("profile_id", profile_id),
        ("created_at", "2026-01-01T00:00:00Z"),
        ("is_synthetic", True),
        ("data_source", "synthetic"),
        ("seed_version", "v1.0.0"),
    ):
        resp = client.post(
            f"/api/v1/creator-profiles/{profile_id}/snapshots",
            json=_snapshot_payload(**{field: value}),
        )
        assert resp.status_code == 422, f"Expected 422 for {field}"

    # Naive timestamp, negative counts, out-of-range rates, int32/bigint overflow,
    # non-dict audience_summary, and NUL chars in audience_summary keys/values.
    bigint_overflow = 9_223_372_036_854_775_808
    invalid_cases = [
        _snapshot_payload(captured_at="2026-10-01T00:00:00"),
        _snapshot_payload(followers_count=-1),
        _snapshot_payload(avg_views=-1),
        _snapshot_payload(followers_count=bigint_overflow),
        _snapshot_payload(avg_views=bigint_overflow),
        _snapshot_payload(avg_likes=bigint_overflow),
        _snapshot_payload(avg_comments=bigint_overflow),
        _snapshot_payload(avg_shares=bigint_overflow),
        _snapshot_payload(engagement_rate="1.0001"),
        _snapshot_payload(engagement_volatility="-0.0100"),
        _snapshot_payload(audience_authenticity_score="1.2000"),
        _snapshot_payload(posts_last_30d=2_147_483_648),
        _snapshot_payload(audience_summary=["not", "a", "dict"]),
        _snapshot_payload(audience_summary={"bad\x00key": 1}),
        _snapshot_payload(audience_summary={"nested": [{"note": "bad\x00val"}]}),
    ]
    for case in invalid_cases:
        resp = client.post(f"/api/v1/creator-profiles/{profile_id}/snapshots", json=case)
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR"

    # Non-finite JSON numbers (NaN, Infinity, -Infinity) sent raw must return 422, not 500.
    import json

    for bad_literal in ("NaN", "Infinity", "-Infinity"):
        base_json = json.dumps(_snapshot_payload(audience_summary={"placeholder": 0}))
        raw_body = base_json.replace('{"placeholder": 0}', f'{{"score": {bad_literal}}}')
        resp = client.post(
            f"/api/v1/creator-profiles/{profile_id}/snapshots",
            content=raw_body,
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code == 422, f"Expected 422 for {bad_literal}, got {resp.status_code}"
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR"

    assert client.post(f"/api/v1/creator-profiles/{profile_id}/snapshots", json=_snapshot_payload()).status_code == 201
    dup = client.post(
        f"/api/v1/creator-profiles/{profile_id}/snapshots",
        json=_snapshot_payload(captured_at="2026-10-01T00:00:00Z"),
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "CONFLICT"


def test_snapshot_filtering_sorting_pagination_and_openapi(snapshot_client_and_session) -> None:
    client, session_factory = snapshot_client_and_session
    profile_id = _seed_profile(session_factory)

    client.post(f"/api/v1/creator-profiles/{profile_id}/snapshots", json=_snapshot_payload(captured_at="2026-08-01T00:00:00Z", followers_count=10000, engagement_rate="0.0500", suspicious_spike_flag=False))
    client.post(f"/api/v1/creator-profiles/{profile_id}/snapshots", json=_snapshot_payload(captured_at="2026-09-01T00:00:00Z", followers_count=20000, engagement_rate="0.0200", suspicious_spike_flag=True, audience_summary=None))
    client.post(f"/api/v1/creator-profiles/{profile_id}/snapshots", json=_snapshot_payload(captured_at="2026-10-01T00:00:00Z", followers_count=22000, engagement_rate="0.0450", suspicious_spike_flag=False))

    # Default sort is captured_at DESC.
    page = client.get(f"/api/v1/creator-profiles/{profile_id}/snapshots?limit=2&offset=0").json()
    assert page["total"] == 3
    assert [i["followers_count"] for i in page["items"]] == [22000, 20000]

    # Spike filter and date-range filter.
    spikes = client.get(f"/api/v1/creator-profiles/{profile_id}/snapshots?suspicious_spike_flag=true").json()
    assert spikes["total"] == 1
    assert spikes["items"][0]["audience_summary"] is None

    date_filtered = client.get(
        f"/api/v1/creator-profiles/{profile_id}/snapshots"
        "?captured_from=2026-08-15T00:00:00Z&captured_to=2026-09-15T00:00:00Z"
    ).json()
    assert date_filtered["total"] == 1
    assert date_filtered["items"][0]["followers_count"] == 20000

    # Naive query timestamp or inverted range -> 422.
    assert client.get(f"/api/v1/creator-profiles/{profile_id}/snapshots?captured_from=2026-09-01T00:00:00").status_code == 422
    assert client.get(
        f"/api/v1/creator-profiles/{profile_id}/snapshots"
        "?captured_from=2026-10-01T00:00:00Z&captured_to=2026-09-01T00:00:00Z"
    ).status_code == 422

    # Offset beyond total and pagination boundaries.
    past = client.get(f"/api/v1/creator-profiles/{profile_id}/snapshots?offset=50").json()
    assert past == {"items": [], "total": 3, "limit": 25, "offset": 50}
    assert client.get(f"/api/v1/creator-profiles/{profile_id}/snapshots?limit=0").status_code == 422
    assert client.get(f"/api/v1/creator-profiles/{profile_id}/snapshots?limit=101").status_code == 422
    assert client.get(f"/api/v1/creator-profiles/{profile_id}/snapshots?offset=-1").status_code == 422

    # Additional filters and sort options.
    assert client.get(f"/api/v1/creator-profiles/{profile_id}/snapshots?is_synthetic=false").json()["total"] == 3
    assert client.get(f"/api/v1/creator-profiles/{profile_id}/snapshots?is_synthetic=true").json()["total"] == 0
    by_followers = client.get(
        f"/api/v1/creator-profiles/{profile_id}/snapshots?sort_by=followers_count&sort_order=asc"
    ).json()
    assert [i["followers_count"] for i in by_followers["items"]] == [10000, 20000, 22000]
    by_er = client.get(
        f"/api/v1/creator-profiles/{profile_id}/snapshots?sort_by=engagement_rate&sort_order=asc"
    ).json()
    assert [i["engagement_rate"] for i in by_er["items"]] == ["0.0200", "0.0450", "0.0500"]
    assert client.get(
        f"/api/v1/creator-profiles/{profile_id}/snapshots?sort_by=id&sort_order=asc"
    ).status_code == 200

    openapi = client.get("/api/v1/openapi.json").json()
    assert "/api/v1/creator-profiles/{profile_id}/snapshots" in openapi["paths"]
    assert "/api/v1/creator-metric-snapshots/{snapshot_id}" in openapi["paths"]
    assert openapi["paths"]["/api/v1/creator-profiles/{profile_id}/snapshots"]["get"]["tags"] == [
        "creator-metric-snapshots"
    ]
    assert openapi["components"]["schemas"]["MetricSnapshotResponse"]["properties"]["data_source"]["enum"] == [
        "synthetic",
        "imported",
        "manual",
        "verified",
    ]
