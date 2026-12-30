"""Focused tests for M2.7 Stage 1: pagination, IntegrityError mapping, and Brand API."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401 - register all seven MVP tables
from app.api.v1.dependencies import translate_integrity_error
from app.core.config import Settings
from app.core.errors import BadRequestError, ConflictError
from app.db.base import Base
from app.db.dependencies import get_db
from app.db.models import Brand, Campaign
from app.main import create_app


@pytest.fixture
def brand_client_and_session(tmp_path: Path):
    """Create a FastAPI TestClient wired to a file-backed SQLite DB with FKs enforced."""
    db_path = tmp_path / "brands_api.db"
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


def _brand_payload(**overrides):
    data = {
        "name": "Luma Botanics",
        "slug": "luma-botanics",
        "industry": "beauty",
        "primary_region": "US",
        "brand_safety_tier": "strict",
        "typical_monthly_budget_usd": "45000.00",
        "currency": "USD",
    }
    data.update(overrides)
    return data


def test_list_brands_empty_and_openapi_registered(brand_client_and_session) -> None:
    client, _ = brand_client_and_session
    response = client.get("/api/v1/brands")
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "limit": 25, "offset": 0}

    openapi = client.get("/api/v1/openapi.json").json()
    assert "/api/v1/brands" in openapi["paths"]
    assert set(openapi["paths"]["/api/v1/brands"].keys()) >= {"get", "post"}
    assert "/api/v1/brands/{brand_id}" in openapi["paths"]
    assert set(openapi["paths"]["/api/v1/brands/{brand_id}"].keys()) >= {
        "get",
        "patch",
        "delete",
    }


def test_create_get_update_delete_brand_lifecycle(brand_client_and_session) -> None:
    client, _ = brand_client_and_session

    created = client.post(
        "/api/v1/brands",
        json=_brand_payload(slug="  Luma-Botanics  "),
    )
    assert created.status_code == 201
    body = created.json()
    brand_id = body["id"]
    assert body["slug"] == "luma-botanics"
    assert body["currency"] == "USD"
    assert body["typical_monthly_budget_usd"] == "45000.00"
    assert body["is_synthetic"] is False
    assert body["data_source"] == "manual"
    assert body["seed_version"] is None
    assert body["created_at"]
    assert body["updated_at"]

    fetched = client.get(f"/api/v1/brands/{brand_id}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == brand_id

    # Partial update modifies only supplied fields and allows clearing nullable budget.
    updated = client.patch(
        f"/api/v1/brands/{brand_id}",
        json={"name": "Luma Botanics Co", "typical_monthly_budget_usd": None},
    )
    assert updated.status_code == 200
    updated_body = updated.json()
    assert updated_body["name"] == "Luma Botanics Co"
    assert updated_body["slug"] == "luma-botanics"
    assert updated_body["typical_monthly_budget_usd"] is None
    assert updated_body["created_at"] == body["created_at"]
    assert updated_body["is_synthetic"] is False
    assert updated_body["data_source"] == "manual"

    deleted = client.delete(f"/api/v1/brands/{brand_id}")
    assert deleted.status_code == 204
    assert deleted.text == ""

    missing = client.get(f"/api/v1/brands/{brand_id}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"

    # Omitted optional budget defaults to None.
    no_budget_payload = _brand_payload(slug="no-budget-brand")
    no_budget_payload.pop("typical_monthly_budget_usd")
    no_budget = client.post("/api/v1/brands", json=no_budget_payload)
    assert no_budget.status_code == 201
    assert no_budget.json()["typical_monthly_budget_usd"] is None

    # Missing brand IDs on PATCH and DELETE return 404.
    unknown_id = str(uuid4())
    missing_patch = client.patch(f"/api/v1/brands/{unknown_id}", json={"name": "Nope"})
    assert missing_patch.status_code == 404
    assert missing_patch.json()["error"]["code"] == "NOT_FOUND"
    missing_delete = client.delete(f"/api/v1/brands/{unknown_id}")
    assert missing_delete.status_code == 404
    assert missing_delete.json()["error"]["code"] == "NOT_FOUND"


def test_server_owned_fields_and_invalid_inputs_rejected(brand_client_and_session) -> None:
    client, _ = brand_client_and_session

    # Client cannot control ID, timestamps, or provenance fields on create.
    for forbidden_field, value in (
        ("id", str(uuid4())),
        ("created_at", "2026-01-01T00:00:00Z"),
        ("updated_at", "2026-01-01T00:00:00Z"),
        ("is_synthetic", True),
        ("data_source", "synthetic"),
        ("seed_version", "v1.0.0"),
    ):
        resp = client.post("/api/v1/brands", json=_brand_payload(**{forbidden_field: value}))
        assert resp.status_code == 422, f"Expected 422 for {forbidden_field}"
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR"

    # Invalid currency, budget, tier, and slug return standardized 422.
    invalid_cases = [
        _brand_payload(currency="EUR"),
        _brand_payload(typical_monthly_budget_usd="0.00"),
        _brand_payload(typical_monthly_budget_usd="-50.00"),
        _brand_payload(typical_monthly_budget_usd="10.123"),
        _brand_payload(brand_safety_tier="unsafe"),
        _brand_payload(slug="bad slug!"),
        _brand_payload(slug="-leading-hyphen"),
    ]
    for case in invalid_cases:
        resp = client.post("/api/v1/brands", json=case)
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR"

    # Create a valid brand to verify PATCH validation guards.
    created = client.post("/api/v1/brands", json=_brand_payload()).json()
    brand_id = created["id"]

    # Empty patch and explicit null on non-nullable fields rejected.
    assert client.patch(f"/api/v1/brands/{brand_id}", json={}).status_code == 422
    assert client.patch(f"/api/v1/brands/{brand_id}", json={"name": None}).status_code == 422
    assert client.patch(f"/api/v1/brands/{brand_id}", json={"is_synthetic": True}).status_code == 422
    assert client.get("/api/v1/brands/not-a-uuid").status_code == 422
    assert client.get("/api/v1/brands?limit=101").status_code == 422
    assert client.get("/api/v1/brands?offset=-1").status_code == 422


def test_duplicate_slug_returns_409_on_create_and_update(brand_client_and_session) -> None:
    client, _ = brand_client_and_session

    first = client.post("/api/v1/brands", json=_brand_payload(slug="alpha-brand"))
    assert first.status_code == 201

    dup = client.post("/api/v1/brands", json=_brand_payload(name="Alpha Two", slug="alpha-brand"))
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "CONFLICT"
    assert "sqlite" not in dup.text.lower()
    assert "integrityerror" not in dup.text.lower()

    second = client.post("/api/v1/brands", json=_brand_payload(name="Beta", slug="beta-brand"))
    assert second.status_code == 201
    second_id = second.json()["id"]

    dup_patch = client.patch(f"/api/v1/brands/{second_id}", json={"slug": "alpha-brand"})
    assert dup_patch.status_code == 409
    assert dup_patch.json()["error"]["code"] == "CONFLICT"


def test_delete_brand_returns_409_when_referenced_by_campaign(
    brand_client_and_session,
) -> None:
    client, session_factory = brand_client_and_session

    created = client.post("/api/v1/brands", json=_brand_payload()).json()
    brand_id = created["id"]

    with session_factory() as session:
        brand = session.query(Brand).filter_by(slug="luma-botanics").one()
        session.add(
            Campaign(
                brand_id=brand.id,
                external_key="cmp-guard-001",
                name="Guard Test Campaign",
                objective="awareness",
                status="draft",
                target_category="beauty",
                target_region="US",
                budget_usd=Decimal("10000.00"),
                risk_ceiling=Decimal("0.3500"),
                currency="USD",
                start_date=date(2026, 12, 1),
                end_date=date(2026, 12, 15),
                is_synthetic=False,
                data_source="manual",
                seed_version=None,
            )
        )
        session.commit()

    blocked = client.delete(f"/api/v1/brands/{brand_id}")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "CONFLICT"
    assert "campaigns" in blocked.json()["error"]["message"].lower()

    # Brand still exists unchanged.
    assert client.get(f"/api/v1/brands/{brand_id}").status_code == 200

    # IntegrityError fallback during delete also maps cleanly to 409 without leaking details.
    class _FakeRestrictOrig(Exception):
        sqlstate = "23503"

    def _raise_restrict(*_args, **_kwargs):
        raise IntegrityError("DELETE secret_sql", {"id": brand_id}, _FakeRestrictOrig("secret"))

    from unittest.mock import patch

    with patch.object(Session, "execute", side_effect=_raise_restrict):
        fallback_resp = client.delete(f"/api/v1/brands/{brand_id}")
    assert fallback_resp.status_code == 409
    assert fallback_resp.json()["error"]["code"] == "CONFLICT"
    assert "campaigns" in fallback_resp.json()["error"]["message"].lower()
    assert "secret_sql" not in fallback_resp.text


def test_filtering_sorting_and_deterministic_pagination(brand_client_and_session) -> None:
    client, session_factory = brand_client_and_session

    # Seed 3 manual brands via API + 1 synthetic brand via DB session to test is_synthetic filter.
    for name, slug, industry, region, tier in (
        ("Acme Goods", "acme-goods", "fashion", "US", "standard"),
        ("Beacon Labs", "beacon-labs", "tech", "GB", "flexible"),
        ("Crest_100%", "crest-100", "beauty", "US", "strict"),
    ):
        resp = client.post(
            "/api/v1/brands",
            json=_brand_payload(
                name=name,
                slug=slug,
                industry=industry,
                primary_region=region,
                brand_safety_tier=tier,
            ),
        )
        assert resp.status_code == 201

    with session_factory() as session:
        session.add(
            Brand(
                name="Delta Synthetic",
                slug="delta-synthetic",
                industry="beauty",
                primary_region="US",
                brand_safety_tier="strict",
                currency="USD",
                is_synthetic=True,
                data_source="synthetic",
                seed_version="v1.0.0",
            )
        )
        session.commit()

    # Pagination is deterministic across pages.
    page1 = client.get("/api/v1/brands?limit=2&offset=0&sort_by=name&sort_order=asc").json()
    page2 = client.get("/api/v1/brands?limit=2&offset=2&sort_by=name&sort_order=asc").json()
    assert page1["total"] == 4
    assert [item["slug"] for item in page1["items"]] == ["acme-goods", "beacon-labs"]
    assert [item["slug"] for item in page2["items"]] == ["crest-100", "delta-synthetic"]

    # Reverse sort + filters.
    filtered = client.get(
        "/api/v1/brands?industry=beauty&primary_region=US&brand_safety_tier=strict&is_synthetic=false"
    ).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["slug"] == "crest-100"

    # LIKE wildcard characters in search must be escaped literally.
    wildcard = client.get("/api/v1/brands?search=%25").json()
    assert wildcard["total"] == 1
    assert wildcard["items"][0]["slug"] == "crest-100"

    underscore = client.get("/api/v1/brands?search=_100").json()
    assert underscore["total"] == 1
    assert underscore["items"][0]["slug"] == "crest-100"

    # Whitespace-only filters return 422 instead of silently matching all or empty.
    for param in ("search", "industry", "primary_region"):
        blank = client.get(f"/api/v1/brands?{param}=%20%20")
        assert blank.status_code == 422, f"Expected 422 for blank {param}"
        assert blank.json()["error"]["code"] == "VALIDATION_ERROR"

    # Pagination boundaries and sorting options.
    assert client.get("/api/v1/brands?limit=0").status_code == 422
    limit_1 = client.get("/api/v1/brands?limit=1&sort_by=id&sort_order=desc")
    assert limit_1.status_code == 200
    assert len(limit_1.json()["items"]) == 1
    assert limit_1.json()["total"] == 4

    limit_100 = client.get("/api/v1/brands?limit=100&sort_by=created_at&sort_order=desc")
    assert limit_100.status_code == 200
    assert len(limit_100.json()["items"]) == 4

    past_end = client.get("/api/v1/brands?offset=100")
    assert past_end.status_code == 200
    assert past_end.json() == {"items": [], "total": 4, "limit": 25, "offset": 100}

    desc_names = client.get("/api/v1/brands?sort_by=name&sort_order=desc").json()
    assert [item["slug"] for item in desc_names["items"]] == [
        "delta-synthetic",
        "crest-100",
        "beacon-labs",
        "acme-goods",
    ]


def test_translate_integrity_error_masks_sql_and_maps_sqlstates() -> None:
    class _FakeOrig(Exception):
        def __init__(self, sqlstate: str | None, msg: str) -> None:
            super().__init__(msg)
            self.sqlstate = sqlstate

    err_unique = translate_integrity_error(
        IntegrityError("SQL", {"pw": "secret-pw"}, _FakeOrig("23505", "DETAIL: secret-pw")),
        unique_message="Duplicate slug.",
    )
    assert isinstance(err_unique, ConflictError)
    assert err_unique.status_code == 409
    assert err_unique.message == "Duplicate slug."
    assert "secret-pw" not in err_unique.message

    err_fk = translate_integrity_error(
        IntegrityError("SQL", {"pw": "secret-pw"}, _FakeOrig("23503", "DETAIL: secret-pw")),
        foreign_key_message="Referenced by campaigns.",
    )
    assert isinstance(err_fk, ConflictError)
    assert err_fk.status_code == 409
    assert err_fk.message == "Referenced by campaigns."

    err_check = translate_integrity_error(
        IntegrityError("SQL", {"pw": "secret-pw"}, _FakeOrig("23514", "DETAIL: secret-pw")),
        check_message="Constraint failed.",
    )
    assert isinstance(err_check, BadRequestError)
    assert err_check.status_code == 400
    assert err_check.message == "Constraint failed."

    err_unknown = translate_integrity_error(
        IntegrityError("SQL", {"pw": "secret-pw"}, _FakeOrig(None, "raw internal secret-pw")),
    )
    assert isinstance(err_unknown, ConflictError)
    assert err_unknown.status_code == 409
    assert "secret-pw" not in err_unknown.message

    # SQLite message-based constraint translation branches.
    sqlite_cases = [
        ("UNIQUE constraint failed: brands.slug", ConflictError, 409, "Dup slug."),
        ("FOREIGN KEY constraint failed", ConflictError, 409, "FK blocked."),
        ("CHECK constraint failed: ck_brands_currency_usd_only", BadRequestError, 400, "Bad val."),
        ("NOT NULL constraint failed: brands.name", BadRequestError, 400, "Bad val."),
    ]
    for msg, expected_cls, expected_status, expected_msg in sqlite_cases:
        mapped = translate_integrity_error(
            IntegrityError("SQL", {"pw": "secret-pw"}, _FakeOrig(None, msg)),
            unique_message="Dup slug.",
            foreign_key_message="FK blocked.",
            check_message="Bad val.",
        )
        assert isinstance(mapped, expected_cls)
        assert mapped.status_code == expected_status
        assert mapped.message == expected_msg
        assert "secret-pw" not in mapped.message
