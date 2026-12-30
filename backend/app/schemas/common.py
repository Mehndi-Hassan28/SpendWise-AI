"""Standardized Pydantic schemas shared across API endpoints."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

DEFAULT_PAGE_LIMIT = 25
MAX_PAGE_LIMIT = 100

T = TypeVar("T")


class PaginationParams(BaseModel):
    """Validated offset pagination parameters shared across list endpoints."""

    model_config = ConfigDict(extra="forbid")

    limit: int = Field(
        default=DEFAULT_PAGE_LIMIT,
        ge=1,
        le=MAX_PAGE_LIMIT,
        description="Maximum number of items to return (1-100).",
    )
    offset: int = Field(
        default=0,
        ge=0,
        description="Number of items to skip before returning results.",
    )


class PageResponse(BaseModel, Generic[T]):
    """Typed generic envelope returned by paginated collection endpoints."""

    model_config = ConfigDict(extra="forbid")

    items: list[T] = Field(..., description="Page items in deterministic sort order.")
    total: int = Field(..., ge=0, description="Total matching items across all pages.")
    limit: int = Field(..., ge=1, le=MAX_PAGE_LIMIT, description="Applied page size.")
    offset: int = Field(..., ge=0, description="Applied offset.")


class ErrorBody(BaseModel):
    """Consistent error payload returned by all application exception handlers."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., description="Stable machine-readable error code.")
    message: str = Field(..., description="Safe human-readable error message.")
    request_id: str | None = Field(
        default=None,
        description="Correlation identifier for tracing the failed request.",
    )
    details: list[dict[str, Any]] | None = Field(
        default=None,
        description="Optional sanitized diagnostic entries (e.g., validation fields).",
    )


class ErrorResponse(BaseModel):
    """Top-level envelope wrapping every error response."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorBody
