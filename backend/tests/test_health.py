"""Tests for the GET /api/v1/health endpoint."""

from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient


def test_health_returns_200_and_expected_structure(client: TestClient) -> None:
    """Health check should return HTTP 200 with structured non-sensitive metadata."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200

    body = response.json()
    assert set(body.keys()) == {
        "status",
        "service",
        "app_name",
        "version",
        "environment",
        "timestamp",
        "uptime_seconds",
        "checks",
    }
    assert body["status"] == "ok"
    assert body["service"] == "spendwise-ai-backend"
    assert body["app_name"] == "SpendWise-AI"
    assert body["version"] == "0.1.0"
    assert body["environment"] == "test"
    assert isinstance(body["uptime_seconds"], (int, float))
    assert body["uptime_seconds"] >= 0.0
    assert body["checks"] == {"api": "ok"}

    parsed_ts = datetime.fromisoformat(body["timestamp"])
    assert parsed_ts.tzinfo is not None


def test_health_does_not_leak_secrets(client: TestClient) -> None:
    """Health response body must never expose configured secret values."""
    text = client.get("/api/v1/health").text
    assert "test-placeholder-secret" not in text
    assert "secret" not in text.lower()
    assert "password" not in text.lower()


def test_health_rejects_unsupported_method(client: TestClient) -> None:
    """POST against GET-only health endpoint should return standardized 405 error."""
    response = client.post("/api/v1/health")
    assert response.status_code == 405
    body = response.json()
    assert body["error"]["code"] == "METHOD_NOT_ALLOWED"
    assert body["error"]["request_id"] == response.headers["x-request-id"]
