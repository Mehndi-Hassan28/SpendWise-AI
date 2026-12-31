"""Pydantic schemas for user authentication, sessions, and password lifecycle (M7 + P1)."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.security import validate_password_strength

UserRoleLiteral = Literal["admin", "brand"]
BrandSafetyTierLiteral = Literal["standard", "strict", "flexible"]

_EMAIL_PATTERN = re.compile(
    r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)


def normalize_email(value: str) -> str:
    """Trim, lowercase, and validate email address structure without external deps."""
    cleaned = value.strip().lower()
    if len(cleaned) > 255 or ".." in cleaned or not _EMAIL_PATTERN.fullmatch(cleaned):
        raise ValueError("Provide a valid email address.")
    local, domain = cleaned.split("@", 1)
    if len(local) > 64 or len(domain) > 253 or local.startswith(".") or local.endswith("."):
        raise ValueError("Provide a valid email address.")
    return cleaned


def _strip_non_empty(value: str, *, field_name: str, min_len: int, max_len: int) -> str:
    cleaned = value.strip()
    if len(cleaned) < min_len or len(cleaned) > max_len:
        raise ValueError(f"{field_name} must be between {min_len} and {max_len} characters.")
    return cleaned


class RegisterRequest(BaseModel):
    """Self-registration payload (never strips whitespace from passwords)."""

    model_config = ConfigDict(extra="forbid")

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
        return normalize_email(value)

    @field_validator("full_name", mode="after")
    @classmethod
    def _check_full_name(cls, value: str) -> str:
        return _strip_non_empty(value, field_name="full_name", min_len=1, max_len=120)

    @field_validator("brand_name", mode="after")
    @classmethod
    def _check_brand_name(cls, value: str) -> str:
        return _strip_non_empty(value, field_name="brand_name", min_len=1, max_len=120)

    @field_validator("brand_industry", mode="after")
    @classmethod
    def _check_brand_industry(cls, value: str) -> str:
        return _strip_non_empty(value, field_name="brand_industry", min_len=1, max_len=64)

    @field_validator("brand_primary_region", mode="after")
    @classmethod
    def _check_brand_primary_region(cls, value: str) -> str:
        return _strip_non_empty(value, field_name="brand_primary_region", min_len=1, max_len=64)

    @field_validator("password", mode="after")
    @classmethod
    def _check_password(cls, value: str) -> str:
        return validate_password_strength(value)


class LoginRequest(BaseModel):
    """Email/password login credentials (preserves exact password whitespace)."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email", mode="after")
    @classmethod
    def _check_email(cls, value: str) -> str:
        return normalize_email(value)


class RefreshRequest(BaseModel):
    """Refresh token rotation payload."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    refresh_token: str = Field(..., min_length=20, max_length=4096)


class LogoutRequest(BaseModel):
    """Single-session logout payload."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    refresh_token: str | None = Field(default=None, min_length=20, max_length=4096)


class LogoutResponse(BaseModel):
    """Idempotent logout confirmation payload."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    revoked_sessions: int = Field(..., ge=0)


class ChangePasswordRequest(BaseModel):
    """Authenticated password-change payload (preserves exact password whitespace)."""

    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password", mode="after")
    @classmethod
    def _check_new_password(cls, value: str) -> str:
        return validate_password_strength(value)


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
