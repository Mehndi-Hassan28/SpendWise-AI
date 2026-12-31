"""Comprehensive P1 authentication lifecycle tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401
from app.core.config import Settings
from app.core.rate_limit import rate_limiter
from app.core.security import (
    create_access_token,
    decode_token,
    hash_password,
    hash_token,
)
from app.db import admin_cli
from app.db.base import Base
from app.db.dependencies import get_db
from app.db.models import RefreshToken, User
from app.main import create_app
from app.schemas.auth import LoginRequest, RegisterRequest

_STRONG_SECRET = "p1-auth-strong-signing-secret-0123456789abcdef"


def _make_app(
    tmp_path: Path,
    *,
    auth_rate_limit: int = 50,
    max_failed_logins: int = 3,
    lockout_minutes: int = 15,
    jwt_issuer: str = "spendwise-ai",
    jwt_audience: str = "spendwise-ai-api",
    secret_key: str = _STRONG_SECRET,
):
    db_path = tmp_path / f"p1_auth_{uuid4().hex[:6]}.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def _enable_fks(dbapi_conn, _record) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(engine)
    sf = sessionmaker(
        bind=engine, class_=Session, autoflush=False, autocommit=False, expire_on_commit=False
    )
    settings = Settings(
        _env_file=None,
        app_env="test",
        log_level="WARNING",
        app_secret_key=secret_key,
        api_auth_enabled=True,
        auth_rate_limit_per_minute=auth_rate_limit,
        auth_max_failed_login_attempts=max_failed_logins,
        auth_lockout_minutes=lockout_minutes,
        jwt_issuer=jwt_issuer,
        jwt_audience=jwt_audience,
    )
    app = create_app(settings)

    def _override_db():
        session = sf()
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_db
    return app, sf, engine, settings


def _register(client: TestClient, email: str = "user@example.com", password: str = "StrongPass!123", brand: str = "Acme Brand"):
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Test User",
            "password": password,
            "brand_name": brand,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture(autouse=True)
def _reset_limits():
    rate_limiter.reset()
    yield
    rate_limiter.reset()


def test_staging_security_guards_and_optional_api_access_key() -> None:
    # Staging rejects disabled auth, debug mode, weak/placeholder secrets, wildcard CORS, and SQLite.
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="staging", api_auth_enabled=False, app_secret_key=_STRONG_SECRET)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="staging", api_auth_enabled=True, app_debug=True, app_secret_key=_STRONG_SECRET)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="staging", api_auth_enabled=True, app_secret_key="short")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="staging", api_auth_enabled=True, app_secret_key=_STRONG_SECRET, cors_origins=["*"])
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="staging",
            api_auth_enabled=True,
            app_secret_key=_STRONG_SECRET,
            database_url="sqlite:///local.db",
        )
    # Valid staging config succeeds WITHOUT deprecated API_ACCESS_KEY.
    ok = Settings(
        _env_file=None,
        app_env="staging",
        api_auth_enabled=True,
        api_access_key="",
        app_secret_key=_STRONG_SECRET,
        cors_origins=["https://staging.spendwise.example"],
        database_url="postgresql+psycopg://u:p@db:5432/spendwise",
    )
    assert ok.api_auth_enabled is True
    assert "app_secret_key" not in ok.safe_summary()


def test_jwt_claims_expiry_signature_issuer_audience_and_token_version(tmp_path: Path) -> None:
    app, _sf, engine, settings = _make_app(tmp_path)
    try:
        uid = uuid4()
        valid = create_access_token(user_id=uid, role="brand", brand_id=uuid4(), settings=settings, token_version=2)
        claims = decode_token(valid, expected_type="access", settings=settings)
        assert claims["iss"] == settings.jwt_issuer
        assert claims["aud"] == settings.jwt_audience
        assert claims["tv"] == 2

        # Wrong issuer, audience, signature, type, and expired token must fail.
        wrong_iss = Settings(_env_file=None, app_env="test", app_secret_key=_STRONG_SECRET, jwt_issuer="other-iss")
        wrong_aud = Settings(_env_file=None, app_env="test", app_secret_key=_STRONG_SECRET, jwt_audience="other-aud")
        wrong_key = Settings(_env_file=None, app_env="test", app_secret_key="z" * 40)
        for bad_settings in (wrong_iss, wrong_aud, wrong_key):
            with pytest.raises(Exception):
                decode_token(valid, expected_type="access", settings=bad_settings)
        with pytest.raises(Exception):
            decode_token(valid, expected_type="refresh", settings=settings)

        expired = jwt.encode(
            {
                "sub": str(uid),
                "type": "access",
                "tv": 0,
                "iss": settings.jwt_issuer,
                "aud": settings.jwt_audience,
                "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
                "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
                "jti": uuid4().hex,
            },
            _STRONG_SECRET,
            algorithm="HS256",
        )
        with pytest.raises(Exception):
            decode_token(expired, expected_type="access", settings=settings)

        # Missing signing key returns 503 AUTH_CONFIG_ERROR (not 401).
        bad_app, _bsf, bad_engine, _bs = _make_app(tmp_path, secret_key="short")
        try:
            with TestClient(bad_app) as bad_client:
                resp = bad_client.post(
                    "/api/v1/auth/login",
                    json={"email": "a@example.com", "password": "StrongPass!123"},
                )
                assert resp.status_code == 503
                assert resp.json()["error"]["code"] == "AUTH_CONFIG_ERROR"
        finally:
            bad_app.dependency_overrides.clear()
            bad_engine.dispose()
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_refresh_token_hashing_rotation_replay_detection_and_family_revocation(tmp_path: Path) -> None:
    app, sf, engine, _settings = _make_app(tmp_path)
    try:
        with TestClient(app) as client:
            t1 = _register(client)
            refresh_1 = t1["refresh_token"]

            # Only SHA-256 hash is stored in DB (never plaintext refresh token).
            with sf() as session:
                rows = session.scalars(select(RefreshToken)).all()
                assert len(rows) == 1
                assert rows[0].token_hash == hash_token(refresh_1)
                assert rows[0].token_hash != refresh_1
                family_id = rows[0].family_id

            # First rotation succeeds and emits refresh_2 inside same family.
            r2 = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
            assert r2.status_code == 200, r2.text
            refresh_2 = r2.json()["refresh_token"]
            assert refresh_2 != refresh_1

            # Replaying refresh_1 is detected as reuse and revokes the ENTIRE family (including refresh_2).
            replay = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
            assert replay.status_code == 401
            assert "reuse" in replay.json()["error"]["message"].lower()

            # refresh_2 (from same family) is now also revoked!
            after_replay = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2})
            assert after_replay.status_code == 401

            with sf() as session:
                fam_rows = session.scalars(select(RefreshToken).where(RefreshToken.family_id == family_id)).all()
                assert len(fam_rows) == 2
                assert all(row.revoked_at is not None for row in fam_rows)
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_concurrent_refresh_allows_only_one_winner(tmp_path: Path) -> None:
    app, sf, engine, _settings = _make_app(tmp_path)
    try:
        with TestClient(app) as client:
            tokens = _register(client, email="race@example.com")
            raw_refresh = tokens["refresh_token"]

        barrier = threading.Barrier(2)

        def _worker() -> int:
            # Synchronize before TestClient creates its per-thread event loop. This
            # keeps client startup out of the concurrency gate and prevents the
            # harness itself from breaking the barrier during slow app startup.
            barrier.wait(timeout=15)
            with TestClient(app) as c:
                resp = c.post("/api/v1/auth/refresh", json={"refresh_token": raw_refresh})
                return resp.status_code

        # Futures surface worker exceptions and timeouts instead of silently leaving
        # an incomplete status list when a TestClient thread fails.
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(_worker) for _ in range(2)]
            statuses = [future.result(timeout=15) for future in futures]

        # At most one concurrent rotation may succeed; a second must fail with 401.
        assert statuses.count(200) == 1
        assert statuses.count(401) == 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_logout_single_session_and_logout_all_invalidate_access_tokens(tmp_path: Path) -> None:
    app, _sf, engine, _settings = _make_app(tmp_path)
    try:
        with TestClient(app) as client:
            s1 = _register(client, email="multi@example.com")
            s2 = client.post(
                "/api/v1/auth/login",
                json={"email": "multi@example.com", "password": "StrongPass!123"},
            ).json()

            # Single-session logout revokes s1 refresh token, leaves s2 intact.
            lo1 = client.post("/api/v1/auth/logout", json={"refresh_token": s1["refresh_token"]})
            assert lo1.status_code == 200
            assert lo1.json()["revoked_sessions"] == 1
            # Idempotent repeat logout returns 200 with 0 revoked.
            lo1_again = client.post("/api/v1/auth/logout", json={"refresh_token": s1["refresh_token"]})
            assert lo1_again.status_code == 200
            assert lo1_again.json()["revoked_sessions"] == 0
            assert client.post("/api/v1/auth/refresh", json={"refresh_token": s1["refresh_token"]}).status_code == 401
            assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {s2['access_token']}"}).status_code == 200

            # Logout-all bumps token_version and immediately invalidates s2 access & refresh tokens.
            lo_all = client.post("/api/v1/auth/logout-all", headers={"Authorization": f"Bearer {s2['access_token']}"})
            assert lo_all.status_code == 200
            assert lo_all.json()["revoked_sessions"] >= 1
            assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {s2['access_token']}"}).status_code == 401
            assert client.post("/api/v1/auth/refresh", json={"refresh_token": s2["refresh_token"]}).status_code == 401
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_change_password_revokes_sessions_and_issues_fresh_tokens(tmp_path: Path) -> None:
    app, sf, engine, _settings = _make_app(tmp_path)
    try:
        with TestClient(app) as client:
            old = _register(client, email="pwchange@example.com", password="OldStrong!123")
            old_hdr = {"Authorization": f"Bearer {old['access_token']}"}

            # Wrong current password -> 401.
            assert client.post(
                "/api/v1/auth/change-password",
                headers=old_hdr,
                json={"current_password": "WrongPassword!1", "new_password": "NewStrong!456"},
            ).status_code == 401

            # Reusing current password -> 400.
            assert client.post(
                "/api/v1/auth/change-password",
                headers=old_hdr,
                json={"current_password": "OldStrong!123", "new_password": "OldStrong!123"},
            ).status_code == 400

            # Valid change updates password_changed_at, bumps token_version, revokes old tokens, returns fresh pair.
            changed = client.post(
                "/api/v1/auth/change-password",
                headers=old_hdr,
                json={"current_password": "OldStrong!123", "new_password": "NewStrong!456"},
            )
            assert changed.status_code == 200, changed.text
            fresh = changed.json()

            assert client.get("/api/v1/auth/me", headers=old_hdr).status_code == 401
            assert client.post("/api/v1/auth/refresh", json={"refresh_token": old["refresh_token"]}).status_code == 401
            assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {fresh['access_token']}"}).status_code == 200
            assert client.post("/api/v1/auth/login", json={"email": "pwchange@example.com", "password": "OldStrong!123"}).status_code == 401
            assert client.post("/api/v1/auth/login", json={"email": "pwchange@example.com", "password": "NewStrong!456"}).status_code == 200

            with sf() as session:
                user = session.scalar(select(User).where(User.email == "pwchange@example.com"))
                assert user is not None
                assert user.token_version == 1
                assert user.password_changed_at is not None
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_email_password_validation_and_whitespace_preservation() -> None:
    for bad_email in ("@.", "a@b.", "a..b@c.com", "a b@c.com", "missingdomain@"):
        with pytest.raises(ValidationError):
            RegisterRequest(
                email=bad_email,
                full_name="Test",
                password="StrongPass!123",
                brand_name="Brand",
            )
    for weak_pw in ("Sh0!xyz", "alllowercase!1", "ALLUPPERCASE!1", "NoDigitsHere!", "NoSpecialChar1", "Password123!"):
        with pytest.raises(ValidationError):
            RegisterRequest(
                email="ok@example.com",
                full_name="Test",
                password=weak_pw,
                brand_name="Brand",
            )

    # Passwords must NOT have leading/trailing whitespace silently stripped.
    reg = RegisterRequest(
        email="  Spaces@Example.COM ",
        full_name="  Alice  ",
        password="  StrongPass!123  ",
        brand_name="  Brand  ",
    )
    assert reg.email == "spaces@example.com"
    assert reg.full_name == "Alice"
    assert reg.password == "  StrongPass!123  "
    login = LoginRequest(email="spaces@example.com", password="  StrongPass!123  ")
    assert login.password == "  StrongPass!123  "


def test_account_lockout_rehash_on_login_and_inactive_user(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, sf, engine, _settings = _make_app(tmp_path, max_failed_logins=2, lockout_minutes=15)
    try:
        with TestClient(app) as client:
            tokens = _register(client, email="lock@example.com", password="StrongPass!123")

            # Two failures lock the account; even correct password returns generic 401 while locked.
            for _ in range(2):
                assert client.post("/api/v1/auth/login", json={"email": "lock@example.com", "password": "WrongPass!123"}).status_code == 401
            locked_resp = client.post("/api/v1/auth/login", json={"email": "lock@example.com", "password": "StrongPass!123"})
            assert locked_resp.status_code == 401
            assert locked_resp.json()["error"]["message"] == "Invalid email or password."

            # Clear lockout to test rehash-on-login.
            with sf() as session:
                u = session.scalar(select(User).where(User.email == "lock@example.com"))
                assert u is not None and u.locked_until is not None
                old_hash = u.password_hash
                u.locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
                session.commit()

            monkeypatch.setattr("app.api.v1.auth.needs_password_rehash", lambda _h: True)
            ok = client.post("/api/v1/auth/login", json={"email": "lock@example.com", "password": "StrongPass!123"})
            assert ok.status_code == 200
            with sf() as session:
                u = session.scalar(select(User).where(User.email == "lock@example.com"))
                assert u is not None
                assert u.password_hash != old_hash
                assert u.failed_login_attempts == 0
                assert u.locked_until is None
                # Deactivating user immediately blocks /auth/me and /refresh.
                u.is_active = False
                session.commit()

            assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}).status_code == 401
            assert client.post("/api/v1/auth/refresh", json={"refresh_token": ok.json()["refresh_token"]}).status_code == 401
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_auth_me_rate_limited(tmp_path: Path) -> None:
    app, _sf, engine, _settings = _make_app(tmp_path, auth_rate_limit=2)
    try:
        with TestClient(app) as client:
            tokens = _register(client, email="limit@example.com")
            hdr = {"Authorization": f"Bearer {tokens['access_token']}"}
            assert client.get("/api/v1/auth/me", headers=hdr).status_code == 200
            assert client.get("/api/v1/auth/me", headers=hdr).status_code == 200
            limited = client.get("/api/v1/auth/me", headers=hdr)
            assert limited.status_code == 429
            assert int(limited.headers["retry-after"]) >= 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_admin_bootstrap_cli(tmp_path: Path) -> None:
    db_path = tmp_path / f"admin_cli_{uuid4().hex[:6]}.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, class_=Session, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        with sf() as session:
            admin = admin_cli.create_admin_user(
                session,
                email="Root.Admin@SpendWise.Test",
                full_name="Root Admin",
                password="AdminStrongPass!123",
            )
            assert admin.email == "root.admin@spendwise.test"
            assert admin.role == "admin"
            assert admin.brand_id is None
            assert admin.password_hash.startswith("$argon2id$")

            # Duplicate email and weak password rejected.
            with pytest.raises(ValueError):
                admin_cli.create_admin_user(
                    session,
                    email="root.admin@spendwise.test",
                    full_name="Dup Admin",
                    password="AdminStrongPass!123",
                )
            with pytest.raises(ValueError):
                admin_cli.create_admin_user(
                    session,
                    email="weak@spendwise.test",
                    full_name="Weak Admin",
                    password="weak",
                )

        # CLI parser must NOT accept a --password flag.
        parser = admin_cli._build_parser()
        with pytest.raises(SystemExit):
            parser.parse_args(["--email", "x@y.com", "--full-name", "X", "--password", "secret"])
    finally:
        engine.dispose()
