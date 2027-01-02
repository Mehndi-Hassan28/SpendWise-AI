"""Pydantic schemas for service health monitoring."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class HealthChecks(BaseModel):
    """Component-level health status indicators."""

    model_config = ConfigDict(extra="forbid")

    api: Literal["ok"] = Field(default="ok", description="FastAPI service availability.")


class HealthResponse(BaseModel):
    """Structured response returned by ``GET /api/v1/health``."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = Field(default="ok", description="Overall service status.")
    service: str = Field(..., description="Backend service identifier.")
    app_name: str = Field(..., description="Configured application name.")
    version: str = Field(..., description="Backend semantic version.")
    environment: str = Field(..., description="Active deployment environment.")
    timestamp: datetime = Field(..., description="UTC timestamp of the health check.")
    uptime_seconds: float = Field(..., ge=0.0, description="Process uptime in seconds.")
    checks: HealthChecks = Field(
        default_factory=HealthChecks,
        description="Individual subsystem readiness checks.",
    )


DatabaseStatus = Literal["ok", "unavailable", "not_configured"]
MLModelStatus = Literal["ok", "missing", "invalid", "incompatible", "unavailable"]


class ReadinessChecks(BaseModel):
    """Dependency-level readiness status indicators."""

    model_config = ConfigDict(extra="forbid")

    database: DatabaseStatus = Field(..., description="PostgreSQL connectivity status.")
    ml_model: MLModelStatus = Field(
        default="ok",
        description="Required ML creator prediction artifact status.",
    )


class ReadinessResponse(BaseModel):
    """Structured response returned by ``GET /api/v1/ready``."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "not_ready"] = Field(
        ...,
        description="Overall dependency readiness status.",
    )
    service: str = Field(..., description="Backend service identifier.")
    version: str = Field(..., description="Backend semantic version.")
    environment: str = Field(..., description="Active deployment environment.")
    timestamp: datetime = Field(..., description="UTC timestamp of the readiness check.")
    checks: ReadinessChecks = Field(
        ...,
        description="Backing dependency connectivity checks.",
    )
