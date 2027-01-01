"""Application exception hierarchy and standardized HTTP error handlers."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.schemas.common import ErrorBody, ErrorResponse

logger = logging.getLogger(__name__)

_HTTP_STATUS_CODES: dict[int, tuple[str, str]] = {
    status.HTTP_400_BAD_REQUEST: ("BAD_REQUEST", "The request could not be processed."),
    status.HTTP_401_UNAUTHORIZED: ("UNAUTHORIZED", "Authentication is required."),
    status.HTTP_403_FORBIDDEN: ("FORBIDDEN", "You do not have permission to perform this action."),
    status.HTTP_404_NOT_FOUND: ("NOT_FOUND", "The requested resource was not found."),
    status.HTTP_405_METHOD_NOT_ALLOWED: (
        "METHOD_NOT_ALLOWED",
        "The HTTP method is not allowed for this endpoint.",
    ),
    status.HTTP_409_CONFLICT: ("CONFLICT", "The request conflicts with the current resource state."),
    status.HTTP_422_UNPROCESSABLE_CONTENT: (
        "VALIDATION_ERROR",
        "Request validation failed.",
    ),
    status.HTTP_429_TOO_MANY_REQUESTS: (
        "RATE_LIMITED",
        "Too many requests. Please try again later.",
    ),
}

_ERROR_SECURITY_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cache-Control": "no-store",
}


class AppError(Exception):
    """Base exception for expected domain and application errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        code: str = "APPLICATION_ERROR",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details


class BadRequestError(AppError):
    """Raised when client input violates business preconditions."""

    def __init__(
        self,
        message: str = "The request could not be processed.",
        *,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="BAD_REQUEST",
            details=details,
        )


class UnauthorizedError(AppError):
    """Raised when authentication credentials are missing or invalid."""

    def __init__(self, message: str = "Authentication is required.") -> None:
        super().__init__(
            message,
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHORIZED",
        )


class ForbiddenError(AppError):
    """Raised when an authenticated caller lacks required permissions."""

    def __init__(self, message: str = "You do not have permission to perform this action.") -> None:
        super().__init__(
            message,
            status_code=status.HTTP_403_FORBIDDEN,
            code="FORBIDDEN",
        )


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str = "The requested resource was not found.") -> None:
        super().__init__(
            message,
            status_code=status.HTTP_404_NOT_FOUND,
            code="NOT_FOUND",
        )


class ConflictError(AppError):
    """Raised when an operation conflicts with existing state."""

    def __init__(self, message: str = "The request conflicts with the current resource state.") -> None:
        super().__init__(
            message,
            status_code=status.HTTP_409_CONFLICT,
            code="CONFLICT",
        )


class ServiceUnavailableError(AppError):
    """Raised when a required backing dependency is temporarily unavailable."""

    def __init__(
        self,
        message: str = "The service is temporarily unavailable.",
        *,
        code: str = "SERVICE_UNAVAILABLE",
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code=code,
        )


def _build_error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    """Construct a standardized JSON error response without exposing internals."""
    request_id: str | None = getattr(request.state, "request_id", None)
    payload = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            request_id=request_id,
            details=details,
        )
    )
    headers = dict(_ERROR_SECURITY_HEADERS)
    if request_id:
        headers["X-Request-ID"] = request_id
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers=headers,
    )


def _sanitize_validation_errors(errors: list[Any]) -> list[dict[str, str]]:
    """Strip raw input values from Pydantic validation errors before returning them."""
    sanitized: list[dict[str, str]] = []
    for err in errors:
        loc = err.get("loc", ())
        field = ".".join(str(part) for part in loc) if loc else "request"
        sanitized.append(
            {
                "field": field,
                "message": str(err.get("msg", "Invalid value.")),
                "type": str(err.get("type", "value_error")),
            }
        )
    return sanitized


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers enforcing the standard error envelope."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        logger.warning(
            "Application error code=%s status=%d request_id=%s",
            exc.code,
            exc.status_code,
            getattr(request.state, "request_id", None),
        )
        response = _build_error_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
        )
        retry_after = getattr(exc, "retry_after_seconds", None)
        if retry_after is not None:
            response.headers["Retry-After"] = str(retry_after)
        return response

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        logger.info(
            "Validation error count=%d request_id=%s",
            len(exc.errors()),
            getattr(request.state, "request_id", None),
        )
        return _build_error_response(
            request,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="VALIDATION_ERROR",
            message="Request validation failed.",
            details=_sanitize_validation_errors(list(exc.errors())),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        if exc.status_code >= 500:
            code = "INTERNAL_SERVER_ERROR"
            message = "An unexpected internal error occurred."
            logger.error(
                "HTTP %d error request_id=%s",
                exc.status_code,
                getattr(request.state, "request_id", None),
            )
        else:
            default_code, default_message = _HTTP_STATUS_CODES.get(
                exc.status_code, ("HTTP_ERROR", "The request could not be completed.")
            )
            code = default_code
            message = (
                exc.detail
                if isinstance(exc.detail, str) and exc.detail.strip()
                else default_message
            )
        return _build_error_response(
            request,
            status_code=exc.status_code,
            code=code,
            message=message,
        )

    @app.exception_handler(OperationalError)
    async def handle_database_operational_error(
        request: Request, exc: OperationalError
    ) -> JSONResponse:
        # Registered specifically so Starlette routes it through ExceptionMiddleware
        # (inside CORSMiddleware) rather than ServerErrorMiddleware (outside CORS).
        logger.error(
            "Database operational error type=%s request_id=%s",
            type(exc).__name__,
            getattr(request.state, "request_id", None),
        )
        return _build_error_response(
            request,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="DATABASE_UNAVAILABLE",
            message="The database service is currently unavailable.",
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled exception type=%s request_id=%s",
            type(exc).__name__,
            getattr(request.state, "request_id", None),
        )
        return _build_error_response(
            request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred.",
        )
