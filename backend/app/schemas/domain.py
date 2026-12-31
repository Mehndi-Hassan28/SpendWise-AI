"""Pydantic request and response schemas for domain CRUD APIs (M2.7)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import math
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
ParticipationStatusLiteral = Literal[
    "shortlisted", "contracted", "completed", "cancelled", "rejected"
]
ContentFormatLiteral = Literal["reel", "short", "video", "story", "post", "stream"]
MeasurementWindowLiteral = Literal["7d", "14d", "30d", "final"]
AttributionModelLiteral = Literal["click_through", "view_through", "click_and_view"]
SnapshotSortBy = Literal["captured_at", "followers_count", "engagement_rate", "id"]
ParticipationSortBy = Literal["agreed_fee_usd", "created_at", "id"]
ResultSortBy = Literal["measured_at", "impressions", "conversions", "attributed_revenue_usd", "id"]
SortOrder = Literal["asc", "desc"]

_PG_INT32_MAX = 2_147_483_647
_PG_BIGINT_MAX = 9_223_372_036_854_775_807

_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_COUNTRY_CODE_PATTERN = re.compile(r"^[A-Z]{2}$")
_HANDLE_PATTERN = re.compile(r"^[^@\s]+$")
_HTTP_URL_PATTERN = re.compile(r"^https?://\S+$", re.IGNORECASE)


def _normalize_response_utc(value: datetime) -> datetime:
    """Ensure serialized ORM datetimes are always timezone-aware UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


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

    @field_validator("created_at", "updated_at", mode="after")
    @classmethod
    def _normalize_timestamps_utc(cls, value: datetime) -> datetime:
        return _normalize_response_utc(value)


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

    @field_validator("created_at", "updated_at", mode="after")
    @classmethod
    def _normalize_timestamps_utc(cls, value: datetime) -> datetime:
        return _normalize_response_utc(value)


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

    @field_validator("created_at", "updated_at", mode="after")
    @classmethod
    def _normalize_timestamps_utc(cls, value: datetime) -> datetime:
        return _normalize_response_utc(value)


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

    @field_validator("created_at", "updated_at", mode="after")
    @classmethod
    def _normalize_timestamps_utc(cls, value: datetime) -> datetime:
        return _normalize_response_utc(value)


# ------------------------------------------------------------------------------
# CreatorMetricSnapshot, CampaignParticipation & CampaignResult Schemas (M2.7 Stage 3)
# ------------------------------------------------------------------------------


def _require_utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timestamp must include a timezone offset (e.g. 'Z' or '+00:00').")
    return value.astimezone(timezone.utc)


def _validate_jsonb_value(value: Any, path: str = "audience_summary") -> None:
    """Recursively reject values PostgreSQL JSONB refuses (NaN/Infinity/NUL chars)."""
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError(f"{path} cannot contain NUL (\\u0000) characters.")
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} cannot contain non-finite numbers (NaN or Infinity).")
    elif isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"{path} cannot contain non-finite numbers (NaN or Infinity).")
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{path} keys must be strings.")
            if "\x00" in key:
                raise ValueError(f"{path} keys cannot contain NUL (\\u0000) characters.")
            _validate_jsonb_value(item, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for idx, item in enumerate(value):
            _validate_jsonb_value(item, f"{path}[{idx}]")


class MetricSnapshotCreate(BaseModel):
    """Append-only payload for recording a point-in-time profile metric snapshot."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    captured_at: datetime
    followers_count: int = Field(..., ge=0, le=_PG_BIGINT_MAX)
    follower_growth_rate_30d: Decimal | None = Field(
        default=None,
        max_digits=8,
        decimal_places=4,
        description="Optional 30-day follower growth rate as a decimal string (e.g. '0.0520').",
    )
    avg_views: int = Field(..., ge=0, le=_PG_BIGINT_MAX)
    avg_likes: int = Field(..., ge=0, le=_PG_BIGINT_MAX)
    avg_comments: int = Field(..., ge=0, le=_PG_BIGINT_MAX)
    avg_shares: int = Field(default=0, ge=0, le=_PG_BIGINT_MAX)
    engagement_rate: Decimal = Field(
        ...,
        ge=0,
        le=1,
        max_digits=6,
        decimal_places=4,
        description="Engagement rate in [0, 1] as a decimal string (e.g. '0.0421').",
    )
    posts_last_30d: int = Field(..., ge=0, le=_PG_INT32_MAX)
    engagement_volatility: Decimal | None = Field(
        default=None,
        ge=0,
        le=1,
        max_digits=6,
        decimal_places=4,
        description="Optional engagement volatility in [0, 1] as a decimal string.",
    )
    audience_authenticity_score: Decimal | None = Field(
        default=None,
        ge=0,
        le=1,
        max_digits=6,
        decimal_places=4,
        description="Optional authenticity score in [0, 1] as a decimal string.",
    )
    suspicious_spike_flag: bool = Field(default=False)
    audience_summary: dict[str, Any] | None = Field(default=None)

    @field_validator("captured_at", mode="after")
    @classmethod
    def _check_captured_at(cls, value: datetime) -> datetime:
        return _require_utc_datetime(value)

    @field_validator("audience_summary", mode="after")
    @classmethod
    def _check_audience_summary(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None:
            _validate_jsonb_value(value)
        return value


class MetricSnapshotResponse(BaseModel):
    """Serialized append-only CreatorMetricSnapshot representation (no updated_at)."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    profile_id: UUID
    captured_at: datetime
    followers_count: int
    follower_growth_rate_30d: Decimal | None
    avg_views: int
    avg_likes: int
    avg_comments: int
    avg_shares: int
    engagement_rate: Decimal
    posts_last_30d: int
    engagement_volatility: Decimal | None
    audience_authenticity_score: Decimal | None
    suspicious_spike_flag: bool
    audience_summary: dict[str, Any] | None
    is_synthetic: bool
    data_source: DataSourceLiteral
    seed_version: str | None
    created_at: datetime

    @field_validator("captured_at", "created_at", mode="after")
    @classmethod
    def _normalize_timestamps_utc(cls, value: datetime) -> datetime:
        return _normalize_response_utc(value)


class ParticipationCreate(BaseModel):
    """Payload for linking an active creator (via an active profile) to a campaign."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    creator_id: UUID
    profile_id: UUID
    baseline_snapshot_id: UUID | None = Field(default=None)
    status: ParticipationStatusLiteral = Field(default="shortlisted")
    agreed_fee_usd: Decimal = Field(
        ...,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description="Agreed fee in USD, passed as a decimal string (e.g. '2500.00').",
    )
    deliverables_count: int = Field(..., ge=1, le=_PG_INT32_MAX)
    content_format: ContentFormatLiteral
    is_exclusive: bool = Field(default=False)
    currency: Literal["USD"] = Field(default="USD")


class ParticipationUpdate(BaseModel):
    """Partial update payload for participation terms/status (FK identity forbidden)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    status: ParticipationStatusLiteral | None = Field(default=None)
    agreed_fee_usd: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=14,
        decimal_places=2,
        description="Agreed fee in USD, passed as a decimal string.",
    )
    deliverables_count: int | None = Field(default=None, ge=1, le=_PG_INT32_MAX)
    content_format: ContentFormatLiteral | None = Field(default=None)
    is_exclusive: bool | None = Field(default=None)
    currency: Literal["USD"] | None = Field(default=None)

    @model_validator(mode="after")
    def _validate_patch_fields(self) -> "ParticipationUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided for update.")
        for field_name in (
            "status",
            "agreed_fee_usd",
            "deliverables_count",
            "content_format",
            "is_exclusive",
            "currency",
        ):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        return self


class ParticipationResponse(BaseModel):
    """Serialized CampaignParticipation representation."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    campaign_id: UUID
    creator_id: UUID
    profile_id: UUID
    baseline_snapshot_id: UUID | None
    status: ParticipationStatusLiteral
    agreed_fee_usd: Decimal
    deliverables_count: int
    content_format: ContentFormatLiteral
    is_exclusive: bool
    currency: Literal["USD"]
    is_synthetic: bool
    data_source: DataSourceLiteral
    seed_version: str | None
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at", mode="after")
    @classmethod
    def _normalize_timestamps_utc(cls, value: datetime) -> datetime:
        return _normalize_response_utc(value)


class CampaignResultCreate(BaseModel):
    """Immutable outcome payload for a participation and measurement window."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    measurement_window: MeasurementWindowLiteral
    is_final: bool
    measured_at: datetime
    attribution_model: AttributionModelLiteral = Field(default="click_and_view")
    impressions: int = Field(..., ge=0, le=_PG_BIGINT_MAX)
    reach: int = Field(..., ge=0, le=_PG_BIGINT_MAX)
    engagements: int = Field(..., ge=0, le=_PG_BIGINT_MAX)
    clicks: int = Field(..., ge=0, le=_PG_BIGINT_MAX)
    click_through_conversions: int = Field(default=0, ge=0, le=_PG_INT32_MAX)
    view_through_conversions: int = Field(default=0, ge=0, le=_PG_INT32_MAX)
    conversions: int = Field(..., ge=0, le=_PG_INT32_MAX)
    attributed_revenue_usd: Decimal = Field(
        ...,
        ge=0,
        max_digits=14,
        decimal_places=2,
        description="Attributed revenue in USD, passed as a decimal string.",
    )
    estimated_emv_usd: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=14,
        decimal_places=2,
        description="Optional estimated earned media value in USD as a decimal string.",
    )
    currency: Literal["USD"] = Field(default="USD")

    @field_validator("measured_at", mode="after")
    @classmethod
    def _check_measured_at(cls, value: datetime) -> datetime:
        return _require_utc_datetime(value)

    @model_validator(mode="after")
    def _validate_result_invariants(self) -> "CampaignResultCreate":
        if self.is_final != (self.measurement_window == "final"):
            raise ValueError("is_final must be true if and only if measurement_window is 'final'.")
        if self.reach > self.impressions:
            raise ValueError("reach cannot exceed impressions.")
        if self.clicks > self.impressions:
            raise ValueError("clicks cannot exceed impressions.")
        if self.conversions != self.click_through_conversions + self.view_through_conversions:
            raise ValueError(
                "conversions must equal click_through_conversions + view_through_conversions."
            )
        if self.attribution_model == "click_through" and self.view_through_conversions != 0:
            raise ValueError("view_through_conversions must be 0 when attribution_model is 'click_through'.")
        if self.attribution_model == "view_through" and self.click_through_conversions != 0:
            raise ValueError("click_through_conversions must be 0 when attribution_model is 'view_through'.")
        return self


class CampaignResultResponse(BaseModel):
    """Serialized immutable CampaignResult representation."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    participation_id: UUID
    measurement_window: MeasurementWindowLiteral
    is_final: bool
    measured_at: datetime
    attribution_model: AttributionModelLiteral
    impressions: int
    reach: int
    engagements: int
    clicks: int
    click_through_conversions: int
    view_through_conversions: int
    conversions: int
    attributed_revenue_usd: Decimal
    estimated_emv_usd: Decimal | None
    currency: Literal["USD"]
    is_synthetic: bool
    data_source: DataSourceLiteral
    seed_version: str | None
    created_at: datetime
    updated_at: datetime

    @field_validator("measured_at", "created_at", "updated_at", mode="after")
    @classmethod
    def _normalize_timestamps_utc(cls, value: datetime) -> datetime:
        return _normalize_response_utc(value)
