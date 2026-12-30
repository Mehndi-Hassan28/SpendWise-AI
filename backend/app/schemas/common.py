"""Standardized Pydantic schemas shared across API endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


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
