"""Tests for standardized application exception handling and safe error responses."""

from __future__ import annotations

from fastapi import APIRouter, FastAPI, Query
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core.errors import ConflictError, NotFoundError


def _register_test_routes(app: FastAPI) -> None:
    """Register ephemeral routes solely for exercising global exception handlers."""
    test_router = APIRouter(prefix="/__test")

    @test_router.get("/app-error")
    async def trigger_app_error() -> None:
        raise NotFoundError("Creator record not found.")

    @test_router.get("/conflict")
    async def trigger_conflict() -> None:
        raise ConflictError("Duplicate campaign name.")

    @test_router.get("/validate")
    async def trigger_validation(limit: int = Query(..., ge=1, le=100)) -> dict[str, int]:
        return {"limit": limit}

    @test_router.get("/boom")
    async def trigger_unhandled() -> None:
        raise RuntimeError("secret-db-password-leak-check")

    @test_router.get("/db-down")
    async def trigger_db_down() -> None:
        raise OperationalError(
            "SELECT 1",
            params={"password": "secret-db-password"},
            orig=OSError("failed to resolve host 'db'"),
        )

    app.include_router(test_router)


def test_not_found_returns_standardized_envelope(client: TestClient) -> None:
    """Unknown paths should return HTTP 404 in the standardized error format."""
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404

    body = response.json()
    assert list(body.keys()) == ["error"]
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["message"] == "Not Found"
    assert body["error"]["request_id"] == response.headers["x-request-id"]
    assert body["error"]["details"] is None


def test_custom_app_errors_return_standardized_envelope(app: FastAPI) -> None:
    """Domain AppError subclasses should map cleanly to their status code and error code."""
    _register_test_routes(app)
    with TestClient(app) as test_client:
        not_found = test_client.get("/__test/app-error")
        assert not_found.status_code == 404
        assert not_found.json()["error"]["code"] == "NOT_FOUND"
        assert not_found.json()["error"]["message"] == "Creator record not found."

        conflict = test_client.get("/__test/conflict")
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "CONFLICT"
        assert conflict.json()["error"]["message"] == "Duplicate campaign name."


def test_validation_error_is_standardized_and_strips_raw_input(app: FastAPI) -> None:
    """Validation errors should return 422 without echoing sensitive raw input values."""
    _register_test_routes(app)
    with TestClient(app) as test_client:
        response = test_client.get("/__test/validate?limit=secret-bad-input")
        assert response.status_code == 422

        body = response.json()
        assert body["error"]["code"] == "VALIDATION_ERROR"
        assert body["error"]["message"] == "Request validation failed."
        assert body["error"]["request_id"] == response.headers["x-request-id"]
        assert isinstance(body["error"]["details"], list)
        assert len(body["error"]["details"]) == 1
        detail = body["error"]["details"][0]
        assert detail["field"] == "query.limit"
        assert "input" not in detail
        assert "secret-bad-input" not in response.text


def test_unhandled_exception_masks_internal_details(app: FastAPI) -> None:
    """Unexpected 500 errors must hide tracebacks, exception types, and secret strings."""
    _register_test_routes(app)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        response = test_client.get("/__test/boom", headers={"X-Request-ID": "err-trace-1"})
        assert response.status_code == 500
        assert response.headers["x-request-id"] == "err-trace-1"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "no-store"

        body = response.json()
        assert body["error"]["code"] == "INTERNAL_SERVER_ERROR"
        assert body["error"]["message"] == "An unexpected internal error occurred."
        assert body["error"]["request_id"] == "err-trace-1"
        assert body["error"]["details"] is None

        lowered = response.text.lower()
        assert "secret-db-password-leak-check" not in lowered
        assert "runtimeerror" not in lowered
        assert "traceback" not in lowered


def test_operational_error_returns_503_with_cors_and_masks_details(app: FastAPI) -> None:
    """Database OperationalError should return 503 inside CORSMiddleware without leaking details."""
    _register_test_routes(app)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        response = test_client.get(
            "/__test/db-down",
            headers={"Origin": "http://localhost:3000", "X-Request-ID": "db-down-1"},
        )
        assert response.status_code == 503
        assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
        assert response.headers.get("access-control-allow-credentials") == "true"
        assert response.headers["x-request-id"] == "db-down-1"

        body = response.json()
        assert body["error"]["code"] == "DATABASE_UNAVAILABLE"
        assert body["error"]["message"] == "The database service is currently unavailable."
        assert body["error"]["request_id"] == "db-down-1"

        lowered = response.text.lower()
        assert "secret-db-password" not in lowered
        assert "resolve host" not in lowered
        assert "select 1" not in lowered
        assert "traceback" not in lowered
