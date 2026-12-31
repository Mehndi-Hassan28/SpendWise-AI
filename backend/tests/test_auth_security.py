"""Focused M7 security tests: Argon2id auth, JWT, RBAC, tenant isolation, and rate limits."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401 - register all ORM models including User
from app.core.config import Settings
from app.core.rate_limit import rate_limiter
from app.core.security import hash_password, verify_password
from app.db.base import Base
from app.db.dependencies import get_db
from app.db.models import (
    Brand,
    Campaign,
    CampaignParticipation,
    CampaignResult,
    Creator,
    CreatorPlatformProfile,
    User,
)
from app.main import create_app

_STRONG_SECRET = "s" * 40


def _make_auth_app(
    tmp_path: Path,
    *,
    api_auth_enabled: bool = True,
    auth_rate_limit: int = 20,
    compute_rate_limit: int = 30,
):
    db_path = tmp_path / f"m7_auth_{uuid4().hex[:6]}.db"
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
        app_secret_key=_STRONG_SECRET,
        api_auth_enabled=api_auth_enabled,
        api_access_key="configured-api-access-key-not-for-jwt-bypass" if api_auth_enabled else "",
        auth_rate_limit_per_minute=auth_rate_limit,
        compute_rate_limit_per_minute=compute_rate_limit,
    )
    test_app: FastAPI = create_app(settings)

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
    return test_app, session_factory, engine


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


def test_production_settings_enforce_auth_strong_secret_and_no_wildcard_cors() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", api_auth_enabled=False, app_secret_key=_STRONG_SECRET)
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            api_auth_enabled=True,
            api_access_key="key-value",
            app_secret_key="short",
        )
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            api_auth_enabled=True,
            api_access_key="key-value",
            app_secret_key="replace-with-secure-random-secret-key-123456",
        )
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            api_auth_enabled=True,
            api_access_key="key-value",
            app_secret_key=_STRONG_SECRET,
            cors_origins=["*"],
        )


def test_argon2_register_login_refresh_and_privilege_escalation_blocked(tmp_path: Path) -> None:
    test_app, session_factory, engine = _make_auth_app(tmp_path, api_auth_enabled=True)
    try:
        with TestClient(test_app) as client:
            # Self-registration cannot supply role=admin or brand_id.
            bad_reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "attacker@example.com",
                    "full_name": "Evil User",
                    "password": "StrongPassword123!",
                    "brand_name": "Evil Brand",
                    "role": "admin",
                },
            )
            assert bad_reg.status_code == 422

            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "owner@brand-a.test",
                    "full_name": "Alice Brand",
                    "password": "StrongPassword123!",
                    "brand_name": "Brand Alpha",
                },
            )
            assert reg.status_code == 201, reg.text
            tokens = reg.json()
            assert tokens["user"]["role"] == "brand"
            assert tokens["user"]["brand_id"] is not None
            assert "password_hash" not in tokens["user"]

            # Password stored as Argon2id hash (never plaintext).
            with session_factory() as session:
                user = session.query(User).filter_by(email="owner@brand-a.test").one()
                assert user.password_hash.startswith("$argon2id$")
                assert user.password_hash != "StrongPassword123!"
                assert verify_password("StrongPassword123!", user.password_hash) is True
                assert verify_password("WrongPassword!", user.password_hash) is False

            # Duplicate email -> 409.
            dup = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "OWNER@brand-a.test",
                    "full_name": "Alice Dup",
                    "password": "StrongPassword123!",
                    "brand_name": "Brand Dup",
                },
            )
            assert dup.status_code == 409

            # Wrong password & unknown email return generic 401.
            assert client.post("/api/v1/auth/login", json={"email": "owner@brand-a.test", "password": "wrong"}).status_code == 401
            assert client.post("/api/v1/auth/login", json={"email": "nobody@brand-a.test", "password": "wrong"}).status_code == 401

            login = client.post(
                "/api/v1/auth/login",
                json={"email": "owner@brand-a.test", "password": "StrongPassword123!"},
            )
            assert login.status_code == 200
            access = login.json()["access_token"]
            refresh = login.json()["refresh_token"]

            # /auth/me works with access token, rejects refresh token.
            me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
            assert me.status_code == 200
            assert me.json()["email"] == "owner@brand-a.test"
            assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {refresh}"}).status_code == 401

            # Refresh rotates tokens and rejects access token.
            assert client.post("/api/v1/auth/refresh", json={"refresh_token": access}).status_code == 401
            rotated = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
            assert rotated.status_code == 200
            assert rotated.json()["access_token"] != access

            # API_ACCESS_KEY alone MUST NOT bypass user JWT auth.
            bypass = client.get(
                "/api/v1/campaigns",
                headers={"X-API-Key": "configured-api-access-key-not-for-jwt-bypass"},
            )
            assert bypass.status_code == 401
    finally:
        test_app.dependency_overrides.clear()
        engine.dispose()


def test_cross_brand_isolation_and_rbac(tmp_path: Path) -> None:
    test_app, session_factory, engine = _make_auth_app(tmp_path, api_auth_enabled=True)
    try:
        with TestClient(test_app) as client:
            # Unauthenticated access rejected on all protected routes.
            for method, path in (
                ("get", "/api/v1/brands"),
                ("get", "/api/v1/campaigns"),
                ("get", "/api/v1/creators"),
                ("get", "/api/v1/ml/evaluation/summary"),
            ):
                assert getattr(client, method)(path).status_code == 401

            # Register Brand A and Brand B.
            reg_a = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "a@example.com",
                    "full_name": "Brand A",
                    "password": "PasswordAlpha123!",
                    "brand_name": "Alpha Co",
                },
            ).json()
            reg_b = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "b@example.com",
                    "full_name": "Brand B",
                    "password": "PasswordBeta123!",
                    "brand_name": "Beta Co",
                },
            ).json()
            brand_a_id = reg_a["user"]["brand_id"]
            brand_b_id = reg_b["user"]["brand_id"]
            hdr_a = {"Authorization": f"Bearer {reg_a['access_token']}"}
            hdr_b = {"Authorization": f"Bearer {reg_b['access_token']}"}

            # Seed an admin user, a creator/profile, and a campaign/participation/result for Brand B.
            with session_factory() as session:
                admin = User(
                    email="admin@spendwise.test",
                    full_name="Admin User",
                    password_hash=hash_password("AdminStrongPass123!"),
                    role="admin",
                    brand_id=None,
                    is_active=True,
                )
                creator = Creator(
                    external_key="crt-iso-1",
                    display_name="Shared Creator",
                    primary_category="beauty",
                    country_code="US",
                    primary_language="en",
                    is_synthetic=False,
                    data_source="manual",
                    seed_version=None,
                )
                session.add_all([admin, creator])
                session.flush()
                profile = CreatorPlatformProfile(
                    creator_id=creator.id,
                    platform="instagram",
                    handle="shared_creator_iso",
                    niche="beauty",
                    tier="micro",
                    estimated_fee_usd=Decimal("1000.00"),
                    currency="USD",
                    is_synthetic=False,
                    data_source="manual",
                    seed_version=None,
                )
                camp_b = Campaign(
                    brand_id=session.get(Brand, UUID_or_str(brand_b_id)).id,  # type: ignore[arg-type]
                    external_key="cmp-brand-b-secret",
                    name="Beta Secret Campaign",
                    objective="conversions",
                    status="draft",
                    target_category="beauty",
                    target_region="US",
                    budget_usd=Decimal("10000.00"),
                    risk_ceiling=Decimal("0.3500"),
                    currency="USD",
                    start_date=date(2026, 12, 1),
                    end_date=date(2026, 12, 31),
                    is_synthetic=False,
                    data_source="manual",
                    seed_version=None,
                )
                session.add_all([profile, camp_b])
                session.flush()
                part_b = CampaignParticipation(
                    campaign_id=camp_b.id,
                    creator_id=creator.id,
                    profile_id=profile.id,
                    status="contracted",
                    agreed_fee_usd=Decimal("1000.00"),
                    deliverables_count=1,
                    content_format="reel",
                    is_exclusive=False,
                    currency="USD",
                    is_synthetic=False,
                    data_source="manual",
                    seed_version=None,
                )
                session.add(part_b)
                session.flush()
                res_b = CampaignResult(
                    participation_id=part_b.id,
                    measurement_window="7d",
                    is_final=False,
                    measured_at=datetime(2026, 12, 10, 0, 0, 0, tzinfo=timezone.utc),
                    attribution_model="click_and_view",
                    impressions=1000,
                    reach=800,
                    engagements=100,
                    clicks=20,
                    click_through_conversions=1,
                    view_through_conversions=1,
                    conversions=2,
                    attributed_revenue_usd=Decimal("200.00"),
                    currency="USD",
                    is_synthetic=False,
                    data_source="manual",
                    seed_version=None,
                )
                session.add(res_b)
                session.commit()
                camp_b_id = str(camp_b.id)
                part_b_id = str(part_b.id)
                res_b_id = str(res_b.id)

            # Brand A cannot read/modify Brand B or its campaigns, participations, or results.
            foreign_brand_get = client.get(f"/api/v1/brands/{brand_b_id}", headers=hdr_a)
            missing_brand_get = client.get(f"/api/v1/brands/{uuid4()}", headers=hdr_a)
            assert foreign_brand_get.status_code == missing_brand_get.status_code == 404
            assert foreign_brand_get.json()["error"]["code"] == missing_brand_get.json()["error"]["code"]
            assert client.patch(f"/api/v1/brands/{brand_b_id}", json={"name": "Hijack"}, headers=hdr_a).status_code == 404
            assert client.get("/api/v1/brands", headers=hdr_a).json()["total"] == 1
            foreign_brand_filter = client.get(f"/api/v1/campaigns?brand_id={brand_b_id}", headers=hdr_a)
            missing_brand_filter = client.get(f"/api/v1/campaigns?brand_id={uuid4()}", headers=hdr_a)
            assert foreign_brand_filter.status_code == missing_brand_filter.status_code == 404
            assert foreign_brand_filter.json()["error"]["code"] == missing_brand_filter.json()["error"]["code"]
            assert client.get("/api/v1/campaigns", headers=hdr_a).json()["total"] == 0
            foreign_campaign_get = client.get(f"/api/v1/campaigns/{camp_b_id}", headers=hdr_a)
            missing_campaign_get = client.get(f"/api/v1/campaigns/{uuid4()}", headers=hdr_a)
            assert foreign_campaign_get.status_code == missing_campaign_get.status_code == 404
            assert foreign_campaign_get.json()["error"]["code"] == missing_campaign_get.json()["error"]["code"]
            assert client.patch(f"/api/v1/campaigns/{camp_b_id}", json={"name": "Hijack"}, headers=hdr_a).status_code == 404
            assert client.delete(f"/api/v1/campaigns/{camp_b_id}", headers=hdr_a).status_code == 404
            assert client.get(f"/api/v1/campaigns/{camp_b_id}/participations", headers=hdr_a).status_code == 404
            assert client.get(f"/api/v1/campaign-participations/{part_b_id}", headers=hdr_a).status_code == 404
            assert client.get(f"/api/v1/campaigns/{camp_b_id}/results", headers=hdr_a).status_code == 404
            assert client.get(f"/api/v1/campaign-results/{res_b_id}", headers=hdr_a).status_code == 404

            # Brand A cannot create a campaign claiming Brand B ownership.
            spoof = client.post(
                "/api/v1/campaigns",
                headers=hdr_a,
                json={
                    "brand_id": brand_b_id,
                    "external_key": "cmp-spoof",
                    "name": "Spoofed",
                    "objective": "awareness",
                    "status": "draft",
                    "target_category": "beauty",
                    "target_region": "US",
                    "budget_usd": "5000.00",
                    "risk_ceiling": "0.3500",
                    "start_date": "2026-12-01",
                    "end_date": "2026-12-10",
                },
            )
            assert spoof.status_code == 404

            # Brand A can create and read its own campaign, and read shared creators (read-only).
            own_camp = client.post(
                "/api/v1/campaigns",
                headers=hdr_a,
                json={
                    "brand_id": brand_a_id,
                    "external_key": "cmp-alpha-own",
                    "name": "Alpha Own",
                    "objective": "awareness",
                    "status": "draft",
                    "target_category": "beauty",
                    "target_region": "US",
                    "budget_usd": "5000.00",
                    "risk_ceiling": "0.3500",
                    "start_date": "2026-12-01",
                    "end_date": "2026-12-10",
                },
            )
            assert own_camp.status_code == 201
            assert client.get("/api/v1/creators", headers=hdr_a).status_code == 200
            assert client.post(
                "/api/v1/creators",
                headers=hdr_a,
                json={
                    "external_key": "crt-brand-denied",
                    "display_name": "Denied",
                    "primary_category": "beauty",
                    "country_code": "US",
                    "primary_language": "en",
                },
            ).status_code == 403
            assert client.post(
                "/api/v1/brands",
                headers=hdr_a,
                json={
                    "name": "Unauthorized Brand",
                    "slug": "unauth-brand",
                    "industry": "tech",
                    "primary_region": "US",
                    "brand_safety_tier": "standard",
                },
            ).status_code == 403

            # Admin can see both brands and create shared creators.
            admin_login = client.post(
                "/api/v1/auth/login",
                json={"email": "admin@spendwise.test", "password": "AdminStrongPass123!"},
            ).json()
            hdr_admin = {"Authorization": f"Bearer {admin_login['access_token']}"}
            assert client.get("/api/v1/brands", headers=hdr_admin).json()["total"] == 2
            assert client.get(f"/api/v1/campaigns/{camp_b_id}", headers=hdr_admin).status_code == 200
            assert client.post(
                "/api/v1/creators",
                headers=hdr_admin,
                json={
                    "external_key": "crt-admin-ok",
                    "display_name": "Admin Created",
                    "primary_category": "tech",
                    "country_code": "US",
                    "primary_language": "en",
                },
            ).status_code == 201
            # Brand B still sees its own campaign cleanly.
            assert client.get(f"/api/v1/campaigns/{camp_b_id}", headers=hdr_b).status_code == 200
    finally:
        test_app.dependency_overrides.clear()
        engine.dispose()


def UUID_or_str(value: str):
    from uuid import UUID
    return UUID(value)


def test_rate_limiting_and_auth_disabled_mode(tmp_path: Path) -> None:
    test_app, _sf, engine = _make_auth_app(
        tmp_path,
        api_auth_enabled=False,
        auth_rate_limit=2,
        compute_rate_limit=2,
    )
    try:
        with TestClient(test_app) as client:
            # Disabled auth allows local dev/test access.
            r = client.get("/api/v1/brands")
            assert r.status_code == 200
            assert r.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
            assert "permissions-policy" in r.headers

            # Auth rate limit returns 429 + Retry-After on 3rd attempt.
            for _ in range(2):
                client.post("/api/v1/auth/login", json={"email": "x@y.com", "password": "wrong"})
            limited = client.post("/api/v1/auth/login", json={"email": "x@y.com", "password": "wrong"})
            assert limited.status_code == 429
            assert limited.json()["error"]["code"] == "RATE_LIMITED"
            assert int(limited.headers["retry-after"]) >= 1
    finally:
        test_app.dependency_overrides.clear()
        engine.dispose()
