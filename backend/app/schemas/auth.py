"""Pydantic schemas for user authentication and JWT responses (M7)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

UserRoleLiteral = Literal["admin", "brand"]
BrandSafetyTierLiteral = Literal["standard", "strict", "flexible"]


def _normalize_email(value: str) -> str:
    cleaned = value.strip().lower()
    if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
        raise ValueError("Provide a valid email address.")
    return cleaned


class RegisterRequest(BaseModel):
    """Self-registration payload.

    Always creates a ``brand`` role user linked to a newly created brand.
    Clients cannot supply ``role`` or ``brand_id`` (``extra="forbid"``).
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(..., min_length=5, max_length=255)
    full_name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    brand_name: str = Field(..., min_length=1, max_length=120)
    brand_industry: str = Field(default="general", min_length=1, max_length=64)
    brand_primary_region: str = Field(default="US", min_length=1, max_length=64)
    brand_safety_tier: BrandSafetyTierLiteral = Field(default="standard")

    @field_validator("email", mode="after")
    @classmethod
    def _check_email(cls, value: str) -> str:
        return _normalize_email(value)


class LoginRequest(BaseModel):
    """Email/password login credentials."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email", mode="after")
    @classmethod
    def _check_email(cls, value: str) -> str:
        return _normalize_email(value)


class RefreshRequest(BaseModel):
    """Refresh token rotation payload."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    refresh_token: str = Field(..., min_length=20, max_length=4096)


class UserResponse(BaseModel):
    """Sanitized authenticated user profile (never exposes password_hash)."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    email: str
    full_name: str
    role: UserRoleLiteral
    brand_id: UUID | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at", mode="after")
    @classmethod
    def _ensure_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class AuthTokenResponse(BaseModel):
    """Issued access + refresh JWT pair alongside sanitized user metadata."""

    model_config = ConfigDict(extra="forbid")

    user: UserResponse
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in_seconds: int
