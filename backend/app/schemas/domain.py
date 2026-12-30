"""Pydantic request and response schemas for domain CRUD APIs (M2.7)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
import re
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

BrandSafetyTierLiteral = Literal["standard", "strict", "flexible"]
DataSourceLiteral = Literal["synthetic", "imported", "manual", "verified"]
BrandSortBy = Literal["name", "created_at", "id"]
PlatformLiteral = Literal["instagram", "youtube", "tiktok", "x", "twitch"]
CreatorTierLiteral = Literal["nano", "micro", "mid", "macro", "mega"]
CreatorSortBy = Literal["display_name", "external_key", "created_at", "id"]
ProfileSortBy = Literal["platform", "handle", "estimated_fee_usd", "created_at", "id"]
CampaignObjectiveLiteral = Literal["awareness", "traffic", "conversions", "launch"]
CampaignStatusLiteral = Literal["draft", "planned", "active", "completed", "cancelled"]
CampaignSortBy = Literal["start_date", "name", "budget_usd", "created_at", "id"]
SortOrder = Literal["asc", "desc"]

_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_COUNTRY_CODE_PATTERN = re.compile(r"^[A-Z]{2}$")
_HANDLE_PATTERN = re.compile(r"^[^@\s]+$")
_HTTP_URL_PATTERN = re.compile(r"^https?://\S+$", re.IGNORECASE)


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


# ------------------------------------------------------------------------------
# Creator & CreatorPlatformProfile Schemas (M2.7 Stage 2)
# ------------------------------------------------------------------------------


def _normalize_country_code(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().upper()
    return value


def _validate_country_code(value: str | None) -> str | None:
    if value is None:
        return None
    if not _COUNTRY_CODE_PATTERN.fullmatch(value):
        raise ValueError("country_code must be a 2-letter uppercase ISO-3166 alpha-2 code.")
    return value


def _normalize_handle(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().lower()
    return value


def _validate_handle(value: str | None) -> str | None:
    if value is None:
        return None
    if not _HANDLE_PATTERN.fullmatch(value):
        raise ValueError("handle must be lowercase, non-empty, without '@' or whitespace.")
    return value


def _validate_http_url(value: str | None) -> str | None:
    if value is None:
        return None
    if not _HTTP_URL_PATTERN.fullmatch(value):
        raise ValueError("profile_url must start with http:// or https:// and contain no spaces.")
    return value


class CreatorCreate(BaseModel):
    """Payload for creating a canonical creator (server owns ID, timestamps, provenance)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    external_key: str = Field(..., min_length=1, max_length=64)
    display_name: str = Field(..., min_length=1, max_length=120)
    primary_category: str = Field(..., min_length=1, max_length=64)
    country_code: str = Field(..., min_length=2, max_length=2)
    primary_language: str = Field(..., min_length=1, max_length=16)
    brand_safety_score: Decimal | None = Field(
        default=None,
        ge=0,
        le=1,
        max_digits=6,
        decimal_places=4,
        description="Optional brand safety score in [0, 1], passed as a decimal string.",
    )
    is_active: bool = Field(default=True)

    @field_validator("country_code", mode="before")
    @classmethod
    def _norm_country(cls, value: Any) -> Any:
        return _normalize_country_code(value)

    @field_validator("country_code", mode="after")
    @classmethod
    def _check_country(cls, value: str) -> str:
        validated = _validate_country_code(value)
        assert validated is not None
        return validated


class CreatorUpdate(BaseModel):
    """Partial update payload for a creator (external_key and server-owned fields forbidden)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    primary_category: str | None = Field(default=None, min_length=1, max_length=64)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    primary_language: str | None = Field(default=None, min_length=1, max_length=16)
    brand_safety_score: Decimal | None = Field(
        default=None,
        ge=0,
        le=1,
        max_digits=6,
        decimal_places=4,
        description="Optional brand safety score in [0, 1], passed as a decimal string.",
    )
    is_active: bool | None = Field(default=None)

    @field_validator("country_code", mode="before")
    @classmethod
    def _norm_country(cls, value: Any) -> Any:
        return _normalize_country_code(value)

    @field_validator("country_code", mode="after")
    @classmethod
    def _check_country(cls, value: str | None) -> str | None:
        return _validate_country_code(value)

    @model_validator(mode="after")
    def _validate_patch_fields(self) -> "CreatorUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided for update.")
        for field_name in (
            "display_name",
            "primary_category",
            "country_code",
            "primary_language",
            "is_active",
        ):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        return self


class CreatorPlatformProfileCreate(BaseModel):
    """Payload for creating a platform profile under a creator."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    platform: PlatformLiteral
    handle: str = Field(..., min_length=1, max_length=100)
    profile_url: str | None = Field(default=None, max_length=255)
    niche: str = Field(..., min_length=1, max_length=64)
    tier: CreatorTierLiteral
    estimated_fee_usd: Decimal = Field(
        ...,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description="Estimated fee in USD, passed as a decimal string (e.g. '2500.00').",
    )
    min_fee_usd: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description="Optional minimum fee in USD, passed as a decimal string.",
    )
    max_fee_usd: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description="Optional maximum fee in USD, passed as a decimal string.",
    )
    currency: Literal["USD"] = Field(default="USD")
    is_verified_account: bool = Field(default=False)
    is_active: bool = Field(default=True)

    @field_validator("handle", mode="before")
    @classmethod
    def _norm_handle(cls, value: Any) -> Any:
        return _normalize_handle(value)

    @field_validator("handle", mode="after")
    @classmethod
    def _check_handle(cls, value: str) -> str:
        validated = _validate_handle(value)
        assert validated is not None
        return validated

    @field_validator("profile_url", mode="after")
    @classmethod
    def _check_url(cls, value: str | None) -> str | None:
        return _validate_http_url(value)

    @model_validator(mode="after")
    def _check_fee_range(self) -> "CreatorPlatformProfileCreate":
        if (
            self.min_fee_usd is not None
            and self.max_fee_usd is not None
            and self.min_fee_usd > self.max_fee_usd
        ):
            raise ValueError("min_fee_usd cannot exceed max_fee_usd.")
        return self


class CreatorPlatformProfileUpdate(BaseModel):
    """Partial update payload for a platform profile (creator_id/provenance forbidden)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    platform: PlatformLiteral | None = Field(default=None)
    handle: str | None = Field(default=None, min_length=1, max_length=100)
    profile_url: str | None = Field(default=None, max_length=255)
    niche: str | None = Field(default=None, min_length=1, max_length=64)
    tier: CreatorTierLiteral | None = Field(default=None)
    estimated_fee_usd: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description="Estimated fee in USD, passed as a decimal string.",
    )
    min_fee_usd: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description="Optional minimum fee in USD, passed as a decimal string.",
    )
    max_fee_usd: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description="Optional maximum fee in USD, passed as a decimal string.",
    )
    currency: Literal["USD"] | None = Field(default=None)
    is_verified_account: bool | None = Field(default=None)
    is_active: bool | None = Field(default=None)

    @field_validator("handle", mode="before")
    @classmethod
    def _norm_handle(cls, value: Any) -> Any:
        return _normalize_handle(value)

    @field_validator("handle", mode="after")
    @classmethod
    def _check_handle(cls, value: str | None) -> str | None:
        return _validate_handle(value)

    @field_validator("profile_url", mode="after")
    @classmethod
    def _check_url(cls, value: str | None) -> str | None:
        return _validate_http_url(value)

    @model_validator(mode="after")
    def _validate_patch_fields(self) -> "CreatorPlatformProfileUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided for update.")
        for field_name in (
            "platform",
            "handle",
            "niche",
            "tier",
            "estimated_fee_usd",
            "currency",
            "is_verified_account",
            "is_active",
        ):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        if (
            self.min_fee_usd is not None
            and self.max_fee_usd is not None
            and self.min_fee_usd > self.max_fee_usd
        ):
            raise ValueError("min_fee_usd cannot exceed max_fee_usd.")
        return self


class CreatorPlatformProfileResponse(BaseModel):
    """Serialized CreatorPlatformProfile representation."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    creator_id: UUID
    platform: PlatformLiteral
    handle: str
    profile_url: str | None
    niche: str
    tier: CreatorTierLiteral
    estimated_fee_usd: Decimal
    min_fee_usd: Decimal | None
    max_fee_usd: Decimal | None
    currency: Literal["USD"]
    is_verified_account: bool
    is_active: bool
    is_synthetic: bool
    data_source: DataSourceLiteral
    seed_version: str | None
    created_at: datetime
    updated_at: datetime


class CreatorResponse(BaseModel):
    """Serialized canonical Creator representation."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    external_key: str
    display_name: str
    primary_category: str
    country_code: str
    primary_language: str
    brand_safety_score: Decimal | None
    is_active: bool
    is_synthetic: bool
    data_source: DataSourceLiteral
    seed_version: str | None
    created_at: datetime
    updated_at: datetime


class CreatorDetailResponse(CreatorResponse):
    """Creator representation including its linked platform profiles."""

    profiles: list[CreatorPlatformProfileResponse] = Field(default_factory=list)


# ------------------------------------------------------------------------------
# Campaign Schemas (M2.7 Stage 2)
# ------------------------------------------------------------------------------


class CampaignCreate(BaseModel):
    """Payload for creating a campaign (server owns ID, timestamps, provenance)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    brand_id: UUID
    external_key: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=160)
    objective: CampaignObjectiveLiteral
    status: CampaignStatusLiteral = Field(default="draft")
    target_category: str = Field(..., min_length=1, max_length=64)
    target_region: str = Field(..., min_length=1, max_length=64)
    target_platform: PlatformLiteral | None = Field(default=None)
    budget_usd: Decimal = Field(
        ...,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description="Campaign budget in USD, passed as a decimal string (e.g. '25000.00').",
    )
    risk_ceiling: Decimal = Field(
        default=Decimal("0.3500"),
        ge=0,
        le=1,
        max_digits=6,
        decimal_places=4,
        description="Risk ceiling in [0, 1], passed as a decimal string (e.g. '0.3500').",
    )
    currency: Literal["USD"] = Field(default="USD")
    start_date: date
    end_date: date
    notes: str | None = Field(default=None)

    @model_validator(mode="after")
    def _check_dates(self) -> "CampaignCreate":
        if self.end_date < self.start_date:
            raise ValueError("end_date cannot be earlier than start_date.")
        return self


class CampaignUpdate(BaseModel):
    """Partial update payload for a campaign (brand_id, external_key, provenance forbidden)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    name: str | None = Field(default=None, min_length=1, max_length=160)
    objective: CampaignObjectiveLiteral | None = Field(default=None)
    status: CampaignStatusLiteral | None = Field(default=None)
    target_category: str | None = Field(default=None, min_length=1, max_length=64)
    target_region: str | None = Field(default=None, min_length=1, max_length=64)
    target_platform: PlatformLiteral | None = Field(default=None)
    budget_usd: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description="Campaign budget in USD, passed as a decimal string.",
    )
    risk_ceiling: Decimal | None = Field(
        default=None,
        ge=0,
        le=1,
        max_digits=6,
        decimal_places=4,
        description="Risk ceiling in [0, 1], passed as a decimal string.",
    )
    currency: Literal["USD"] | None = Field(default=None)
    start_date: date | None = Field(default=None)
    end_date: date | None = Field(default=None)
    notes: str | None = Field(default=None)

    @model_validator(mode="after")
    def _validate_patch_fields(self) -> "CampaignUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided for update.")
        for field_name in (
            "name",
            "objective",
            "status",
            "target_category",
            "target_region",
            "budget_usd",
            "risk_ceiling",
            "currency",
            "start_date",
            "end_date",
        ):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        if (
            self.start_date is not None
            and self.end_date is not None
            and self.end_date < self.start_date
        ):
            raise ValueError("end_date cannot be earlier than start_date.")
        return self


class CampaignResponse(BaseModel):
    """Serialized Campaign representation including provenance and audit timestamps."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    brand_id: UUID
    external_key: str
    name: str
    objective: CampaignObjectiveLiteral
    status: CampaignStatusLiteral
    target_category: str
    target_region: str
    target_platform: PlatformLiteral | None
    budget_usd: Decimal
    risk_ceiling: Decimal
    currency: Literal["USD"]
    start_date: date
    end_date: date
    notes: str | None
    is_synthetic: bool
    data_source: DataSourceLiteral
    seed_version: str | None
    created_at: datetime
    updated_at: datetime
