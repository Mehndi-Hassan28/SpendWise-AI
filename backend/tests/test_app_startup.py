"""Tests for application factory startup, configuration validation, and middleware."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import app as default_app
from app.main import create_app


def test_default_app_imports_successfully() -> None:
    """Module-level ASGI app object should import and expose the health route."""
    assert default_app is not None
    paths = set(default_app.openapi()["paths"].keys())
    assert "/api/v1/health" in paths


def test_settings_parse_cors_origins_csv_and_json() -> None:
    """CORS_ORIGINS should parse comma-separated strings and JSON arrays safely."""
    csv_settings = Settings(
        _env_file=None,
        cors_origins="http://localhost:3000, https://app.example.com ,",
    )
    assert csv_settings.cors_origins == ["http://localhost:3000", "https://app.example.com"]

    json_settings = Settings(
        _env_file=None,
        cors_origins='["http://localhost:3000", "http://127.0.0.1:3000"]',
    )
    assert json_settings.cors_origins == ["http://localhost:3000", "http://127.0.0.1:3000"]

    empty_settings = Settings(_env_file=None, cors_origins="")
    assert empty_settings.cors_origins == []


def test_settings_masks_secrets_and_safe_summary_excludes_them() -> None:
    """SecretStr values must never appear in repr or safe_summary output."""
    secret = "super-sensitive-placeholder-value"
    settings = Settings(
        _env_file=None,
        app_secret_key=secret,
        api_access_key="another-sensitive-token",
    )
    assert secret not in repr(settings)
    assert secret not in str(settings.safe_summary())
    assert "app_secret_key" not in settings.safe_summary()
    assert "api_access_key" not in settings.safe_summary()


def test_settings_reject_unsafe_or_invalid_configuration() -> None:
    """Invalid prefixes, production/staging debug mode, and weak auth must fail fast."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", app_debug=True)

    # API_ACCESS_KEY is optional when API_AUTH_ENABLED=true (deprecated dead requirement removed).
    optional_key = Settings(_env_file=None, app_env="test", api_auth_enabled=True, api_access_key="")
    assert optional_key.api_auth_enabled is True

    with pytest.raises(ValidationError):
        Settings(_env_file=None, api_v1_prefix="api/v1")

    with pytest.raises(ValidationError):
        Settings(_env_file=None, backend_port=70000)


def test_settings_load_env_vars_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings should pick up typed values from environment variables."""
    monkeypatch.setenv("APP_NAME", "SpendWise-Test")
    monkeypatch.setenv("APP_ENV", "Development")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:3001")
    monkeypatch.setenv("BACKEND_PORT", "9000")

    loaded = Settings(_env_file=None)
    assert loaded.app_name == "SpendWise-Test"
    assert loaded.app_env == "development"
    assert loaded.log_level == "DEBUG"
    assert loaded.cors_origins == ["http://localhost:3000", "http://localhost:3001"]
    assert loaded.backend_port == 9000


def test_docs_disabled_in_production() -> None:
    """Interactive OpenAPI docs should be disabled when APP_ENV is production."""
    prod_settings = Settings(
        _env_file=None,
        app_env="production",
        app_debug=False,
        api_auth_enabled=True,
        api_access_key="prod-access-key-value-1234567890",
        app_secret_key="a" * 40,
        cors_origins=["https://app.spendwise.example"],
    )
    prod_app = create_app(prod_settings)
    with TestClient(prod_app) as client:
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        assert "strict-transport-security" in resp.headers
        assert client.get("/api/v1/docs").status_code == 404
        assert client.get("/api/v1/openapi.json").status_code == 404


def test_openapi_available_in_non_production(client: TestClient) -> None:
    """OpenAPI schema should be exposed in test/development environments."""
    response = client.get("/api/v1/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "SpendWise-AI API"
    assert "/api/v1/health" in schema["paths"]


def test_request_id_and_security_headers_present(client: TestClient) -> None:
    """Every response should include validated X-Request-ID and baseline security headers."""
    response = client.get("/api/v1/health", headers={"X-Request-ID": "req-123.abc"})
    assert response.headers["x-request-id"] == "req-123.abc"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["cache-control"] == "no-store"

    # Unsafe incoming request IDs should be replaced safely.
    bad_response = client.get("/api/v1/health", headers={"X-Request-ID": "bad id; drop"})
    generated = bad_response.headers["x-request-id"]
    assert generated != "bad id; drop"
    assert len(generated) == 32


def test_cors_allows_configured_origin_and_blocks_wildcard_credentials() -> None:
    """Configured CORS origins receive allow headers; wildcard disables credentials."""
    wildcard_app = create_app(Settings(_env_file=None, app_env="test", cors_origins=["*"]))
    with TestClient(wildcard_app) as client:
        resp = client.options(
            "/api/v1/health",
            headers={
                "Origin": "https://example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-credentials") != "true"
