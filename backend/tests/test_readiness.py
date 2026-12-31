"""Tests for GET /api/v1/ready database readiness endpoint and liveness independence."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_ready_returns_200_when_database_is_reachable(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /api/v1/ready should return HTTP 200 and structured payload when DB and ML are ready."""
    monkeypatch.setattr(
        "app.api.v1.ready.check_ml_artifact_readiness",
        lambda _req: (True, "ok"),
    )
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite:///:memory:",
    )
    test_app = create_app(settings)
    with TestClient(test_app) as client:
        response = client.get("/api/v1/ready")
        assert response.status_code == 200
        assert "x-request-id" in response.headers
        assert response.headers["x-content-type-options"] == "nosniff"

        body = response.json()
        assert set(body.keys()) == {
            "status",
            "service",
            "version",
            "environment",
            "timestamp",
            "checks",
        }
        assert body["status"] == "ready"
        assert body["service"] == "spendwise-ai-backend"
        assert body["version"] == "0.1.0"
        assert body["environment"] == "test"
        assert body["checks"] == {"database": "ok", "ml_model": "ok"}
        assert datetime.fromisoformat(body["timestamp"]).tzinfo is not None


def test_ready_returns_503_when_database_is_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /api/v1/ready should return HTTP 503 without leaking config when unset."""
    monkeypatch.setattr(
        "app.api.v1.ready.check_ml_artifact_readiness",
        lambda _req: (True, "ok"),
    )
    settings = Settings(_env_file=None, app_env="test", database_url="")
    test_app = create_app(settings)
    with TestClient(test_app) as client:
        response = client.get("/api/v1/ready")
        assert response.status_code == 503
        body = response.json()
        assert body["status"] == "not_ready"
        assert body["checks"] == {"database": "not_configured", "ml_model": "ok"}

        # Liveness endpoint remains independent of database state.
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"


def test_ready_returns_503_without_leaking_credentials_when_db_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GET /api/v1/ready must return safe 503 metadata when PostgreSQL cannot be reached."""
    secret_url = "postgresql+psycopg://svc:super-secret-db-pass@internal-db:5432/spendwise"
    settings = Settings(_env_file=None, app_env="test", database_url=secret_url)
    monkeypatch.setattr(
        "app.api.v1.ready.check_database_connection",
        lambda **_: (False, "unavailable"),
    )
    monkeypatch.setattr(
        "app.api.v1.ready.check_ml_artifact_readiness",
        lambda _req: (True, "ok"),
    )

    test_app = create_app(settings)
    with TestClient(test_app) as client:
        response = client.get("/api/v1/ready")
        assert response.status_code == 503
        assert "x-request-id" in response.headers

        body = response.json()
        assert body["status"] == "not_ready"
        assert body["checks"] == {"database": "unavailable", "ml_model": "ok"}

        text = response.text.lower()
        assert "super-secret-db-pass" not in text
        assert "internal-db" not in text
        assert "postgresql" not in text
        assert "select 1" not in text
        assert "traceback" not in text

        # Liveness remains healthy even while DB is unavailable.
        assert client.get("/api/v1/health").status_code == 200


def test_openapi_registers_both_health_and_ready(client: TestClient) -> None:
    """OpenAPI schema should expose both /api/v1/health and /api/v1/ready."""
    paths = client.get("/api/v1/openapi.json").json()["paths"]
    assert "/api/v1/health" in paths
    assert "/api/v1/ready" in paths


def test_custom_app_shutdown_does_not_dispose_default_cached_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Shutting down a create_app(custom_settings) instance must preserve default global engine."""
    from app.core.config import get_settings
    from app.db.session import dispose_engine, get_engine

    monkeypatch.setattr(
        "app.api.v1.ready.check_ml_artifact_readiness",
        lambda _req: (True, "ok"),
    )
    dispose_engine()
    get_settings.cache_clear()
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    try:
        default_engine = get_engine()
        custom_app = create_app(
            Settings(_env_file=None, app_env="test", database_url="sqlite:///:memory:")
        )
        with TestClient(custom_app) as client:
            assert client.get("/api/v1/ready").status_code == 200
        # Default global engine must still be the exact cached instance.
        assert get_engine() is default_engine
    finally:
        dispose_engine()
        get_settings.cache_clear()


def test_default_app_reuses_cached_engine_even_after_settings_cache_clear(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default app /ready must reuse the cached global engine without identity checks."""
    from app.core.config import get_settings
    from app.db.session import dispose_engine, get_engine

    monkeypatch.setattr(
        "app.api.v1.ready.check_ml_artifact_readiness",
        lambda _req: (True, "ok"),
    )
    dispose_engine()
    get_settings.cache_clear()
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    try:
        default_app = create_app()
        with TestClient(default_app) as client:
            assert client.get("/api/v1/ready").status_code == 200
            first_engine = get_engine()
            get_settings.cache_clear()
            assert client.get("/api/v1/ready").status_code == 200
            assert get_engine() is first_engine
    finally:
        dispose_engine()
        get_settings.cache_clear()
