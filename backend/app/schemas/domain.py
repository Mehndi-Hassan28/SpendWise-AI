"""Pydantic request and response schemas for domain CRUD APIs (M2.7 Stage 1: Brands)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

BrandSafetyTierLiteral = Literal["standard", "strict", "flexible"]
BrandSortBy = Literal["name", "created_at", "id"]
SortOrder = Literal["asc", "desc"]

_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _normalize_slug(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().lower()
    return value


def _validate_slug(value: str | None) -> str | None:
    if value is None:
        return None
    if not _SLUG_PATTERN.fullmatch(value):
        raise ValueError(
            "Slug must contain only lowercase letters, numbers, and single hyphens."
        )
    return value


class BrandCreate(BaseModel):
    """Payload for creating a new brand (server owns ID, timestamps, and provenance)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    name: str = Field(..., min_length=1, max_length=120)
    slug: str = Field(..., min_length=1, max_length=120)
    industry: str = Field(..., min_length=1, max_length=64)
    primary_region: str = Field(..., min_length=1, max_length=64)
    brand_safety_tier: BrandSafetyTierLiteral
    typical_monthly_budget_usd: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description=(
            "Optional typical monthly budget in USD. Pass as a decimal string "
            "(e.g. '45000.00') with up to 2 decimal places to avoid float rounding issues."
        ),
    )
    currency: Literal["USD"] = Field(default="USD")

    @field_validator("slug", mode="before")
    @classmethod
    def _norm_slug(cls, value: Any) -> Any:
        return _normalize_slug(value)

    @field_validator("slug", mode="after")
    @classmethod
    def _check_slug(cls, value: str) -> str:
        validated = _validate_slug(value)
        assert validated is not None
        return validated


class BrandUpdate(BaseModel):
    """Partial update payload for an existing brand (server-owned fields forbidden)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: str | None = Field(default=None, min_length=1, max_length=120)
    industry: str | None = Field(default=None, min_length=1, max_length=64)
    primary_region: str | None = Field(default=None, min_length=1, max_length=64)
    brand_safety_tier: BrandSafetyTierLiteral | None = Field(default=None)
    typical_monthly_budget_usd: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description=(
            "Optional typical monthly budget in USD. Pass as a decimal string "
            "(e.g. '45000.00') with up to 2 decimal places to avoid float rounding issues."
        ),
    )
    currency: Literal["USD"] | None = Field(default=None)

    @field_validator("slug", mode="before")
    @classmethod
    def _norm_slug(cls, value: Any) -> Any:
        return _normalize_slug(value)

    @field_validator("slug", mode="after")
    @classmethod
    def _check_slug(cls, value: str | None) -> str | None:
        return _validate_slug(value)

    @model_validator(mode="after")
    def _validate_patch_fields(self) -> "BrandUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided for update.")
        non_nullable = (
            "name",
            "slug",
            "industry",
            "primary_region",
            "brand_safety_tier",
            "currency",
        )
        for field_name in non_nullable:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        return self


class BrandResponse(BaseModel):
    """Serialized Brand representation including provenance and audit timestamps."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    name: str
    slug: str
    industry: str
    primary_region: str
    brand_safety_tier: BrandSafetyTierLiteral
    typical_monthly_budget_usd: Decimal | None = Field(
        default=None,
        description="Optional typical monthly budget in USD, serialized as a decimal string.",
    )
    currency: Literal["USD"]
    is_synthetic: bool
    data_source: str
    seed_version: str | None
    created_at: datetime
    updated_at: datetime
