"""Shared ORM mixins, controlled vocabularies, and portable constraint helpers."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

DATA_SOURCES: tuple[str, ...] = ("synthetic", "imported", "manual", "verified")
BRAND_SAFETY_TIERS: tuple[str, ...] = ("standard", "strict", "flexible")
CAMPAIGN_OBJECTIVES: tuple[str, ...] = ("awareness", "traffic", "conversions", "launch")
CAMPAIGN_STATUSES: tuple[str, ...] = ("draft", "planned", "active", "completed", "cancelled")
PLATFORMS: tuple[str, ...] = ("instagram", "youtube", "tiktok", "x", "twitch")
CREATOR_TIERS: tuple[str, ...] = ("nano", "micro", "mid", "macro", "mega")
PARTICIPATION_STATUSES: tuple[str, ...] = (
    "shortlisted",
    "contracted",
    "completed",
    "cancelled",
    "rejected",
)
CONTENT_FORMATS: tuple[str, ...] = ("reel", "short", "video", "story", "post", "stream")
MEASUREMENT_WINDOWS: tuple[str, ...] = ("7d", "14d", "30d", "final")
ATTRIBUTION_MODELS: tuple[str, ...] = ("click_through", "view_through", "click_and_view")


def utc_now() -> datetime:
    """Return the current UTC timezone-aware timestamp."""
    return datetime.now(timezone.utc)


def sql_in_clause(column: str, values: tuple[str, ...]) -> str:
    """Format a deterministic SQL ``IN (...)`` CHECK expression for allowed string values."""
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


def currency_usd_check() -> CheckConstraint:
    """Return the MVP USD-only currency CHECK constraint."""
    return CheckConstraint("currency = 'USD'", name="currency_usd_only")


def provenance_check_constraints() -> tuple[CheckConstraint, ...]:
    """Return portable provenance CHECK constraints enforcing synthetic/source consistency."""
    return (
        CheckConstraint(sql_in_clause("data_source", DATA_SOURCES), name="data_source_valid"),
        CheckConstraint(
            "(data_source = 'synthetic' AND is_synthetic = true) "
            "OR (data_source <> 'synthetic' AND is_synthetic = false)",
            name="provenance_synthetic_match",
        ),
        CheckConstraint(
            "(is_synthetic = true AND seed_version IS NOT NULL AND length(seed_version) > 0) "
            "OR (is_synthetic = false AND seed_version IS NULL)",
            name="seed_version_consistency",
        ),
    )


class UUIDPrimaryKeyMixin:
    """Portable UUID primary key mixin (native UUID on PostgreSQL 16)."""

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)


class CreatedAtMixin:
    """UTC creation timestamp mixin for append-only entities."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )


class TimestampMixin(CreatedAtMixin):
    """UTC creation and update timestamp mixin."""

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class ProvenanceMixin:
    """Data provenance columns distinguishing synthetic from non-synthetic records."""

    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    data_source: Mapped[str] = mapped_column(String(32), nullable=False, default="manual")
    seed_version: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
