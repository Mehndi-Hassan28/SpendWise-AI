"""Shared pytest fixtures for backend foundation tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated Settings suitable for unit and API tests."""
    return Settings(
        _env_file=None,
        app_name="SpendWise-AI",
        service_name="spendwise-ai-backend",
        app_version="0.1.0",
        app_env="test",
        app_debug=False,
        log_level="WARNING",
        api_v1_prefix="/api/v1",
        cors_origins=["http://localhost:3000"],
        app_secret_key="test-placeholder-secret",
        api_auth_enabled=False,
    )


@pytest.fixture
def app(test_settings: Settings) -> FastAPI:
    """Create a fresh FastAPI application instance per test."""
    return create_app(test_settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """Provide a TestClient running the full FastAPI lifespan."""
    with TestClient(app) as test_client:
        yield test_client
