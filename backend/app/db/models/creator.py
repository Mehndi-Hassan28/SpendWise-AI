"""SQLAlchemy models for creators, platform profiles, and metric snapshots."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import (
    CREATOR_TIERS,
    PLATFORMS,
    CreatedAtMixin,
    ProvenanceMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    currency_usd_check,
    provenance_check_constraints,
    sql_in_clause,
)

if TYPE_CHECKING:
    from app.db.models.participation import CampaignParticipation

AudienceSummaryType = JSON().with_variant(JSONB(), "postgresql")


class Creator(UUIDPrimaryKeyMixin, ProvenanceMixin, TimestampMixin, Base):
    """Canonical creator identity spanning one or more social platform profiles."""

    __tablename__ = "creators"
    __table_args__ = (
        UniqueConstraint("external_key", name="uq_creators_external_key"),
        CheckConstraint("length(country_code) = 2", name="country_code_iso2"),
        CheckConstraint(
            "brand_safety_score IS NULL OR (brand_safety_score >= 0 AND brand_safety_score <= 1)",
            name="brand_safety_score_bounds",
        ),
        *provenance_check_constraints(),
        Index("ix_creators_primary_category", "primary_category"),
        Index("ix_creators_country_code", "country_code"),
        Index("ix_creators_is_active", "is_active"),
    )

    external_key: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    primary_category: Mapped[str] = mapped_column(String(64), nullable=False)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    primary_language: Mapped[str] = mapped_column(String(16), nullable=False)
    brand_safety_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    profiles: Mapped[list["CreatorPlatformProfile"]] = relationship(
        back_populates="creator",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    participations: Mapped[list["CampaignParticipation"]] = relationship(
        back_populates="creator",
        foreign_keys="[CampaignParticipation.creator_id]",
    )


class CreatorPlatformProfile(UUIDPrimaryKeyMixin, ProvenanceMixin, TimestampMixin, Base):
    """Platform-specific account operated by a canonical creator."""

    __tablename__ = "creator_platform_profiles"
    __table_args__ = (
        UniqueConstraint("platform", "handle", name="uq_creator_platform_profiles_platform_handle"),
        UniqueConstraint("id", "creator_id", name="uq_creator_platform_profiles_id_creator_id"),
        currency_usd_check(),
        CheckConstraint(
            "length(handle) > 0 AND handle = lower(handle) AND handle NOT LIKE '@%'",
            name="handle_normalized",
        ),
        CheckConstraint("estimated_fee_usd > 0", name="estimated_fee_positive"),
        CheckConstraint("min_fee_usd IS NULL OR min_fee_usd > 0", name="min_fee_positive"),
        CheckConstraint("max_fee_usd IS NULL OR max_fee_usd > 0", name="max_fee_positive"),
        CheckConstraint(
            "min_fee_usd IS NULL OR max_fee_usd IS NULL OR min_fee_usd <= max_fee_usd",
            name="fee_range_valid",
        ),
        CheckConstraint(sql_in_clause("platform", PLATFORMS), name="platform_valid"),
        CheckConstraint(sql_in_clause("tier", CREATOR_TIERS), name="tier_valid"),
        *provenance_check_constraints(),
        Index("ix_creator_platform_profiles_creator_id", "creator_id"),
        Index("ix_creator_platform_profiles_platform_niche", "platform", "niche"),
        Index("ix_creator_platform_profiles_tier", "tier"),
    )

    creator_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("creators.id", ondelete="CASCADE"),
        nullable=False,
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    handle: Mapped[str] = mapped_column(String(100), nullable=False)
    profile_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    niche: Mapped[str] = mapped_column(String(64), nullable=False)
    tier: Mapped[str] = mapped_column(String(24), nullable=False)
    estimated_fee_usd: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    min_fee_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    max_fee_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    is_verified_account: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    creator: Mapped["Creator"] = relationship(back_populates="profiles")
    metric_snapshots: Mapped[list["CreatorMetricSnapshot"]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    participations: Mapped[list["CampaignParticipation"]] = relationship(
        back_populates="profile",
        primaryjoin=(
            "and_(CreatorPlatformProfile.id == CampaignParticipation.profile_id, "
            "CreatorPlatformProfile.creator_id == CampaignParticipation.creator_id)"
        ),
        foreign_keys="[CampaignParticipation.profile_id, CampaignParticipation.creator_id]",
        overlaps="creator,participations",
    )


class CreatorMetricSnapshot(UUIDPrimaryKeyMixin, ProvenanceMixin, CreatedAtMixin, Base):
    """Append-only point-in-time performance and audience snapshot for a profile."""

    __tablename__ = "creator_metric_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "profile_id",
            "captured_at",
            name="uq_creator_metric_snapshots_profile_captured_at",
        ),
        UniqueConstraint("id", "profile_id", name="uq_creator_metric_snapshots_id_profile_id"),
        CheckConstraint(
            "followers_count >= 0 AND avg_views >= 0 AND avg_likes >= 0 "
            "AND avg_comments >= 0 AND avg_shares >= 0 AND posts_last_30d >= 0",
            name="metric_counts_non_negative",
        ),
        CheckConstraint(
            "engagement_rate >= 0 AND engagement_rate <= 1",
            name="engagement_rate_bounds",
        ),
        CheckConstraint(
            "engagement_volatility IS NULL "
            "OR (engagement_volatility >= 0 AND engagement_volatility <= 1)",
            name="engagement_volatility_bounds",
        ),
        CheckConstraint(
            "audience_authenticity_score IS NULL "
            "OR (audience_authenticity_score >= 0 AND audience_authenticity_score <= 1)",
            name="audience_authenticity_bounds",
        ),
        *provenance_check_constraints(),
        Index("ix_creator_metric_snapshots_profile_captured", "profile_id", "captured_at"),
        Index("ix_creator_metric_snapshots_captured_at", "captured_at"),
    )

    profile_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("creator_platform_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    followers_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    follower_growth_rate_30d: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    avg_views: Mapped[int] = mapped_column(BigInteger, nullable=False)
    avg_likes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    avg_comments: Mapped[int] = mapped_column(BigInteger, nullable=False)
    avg_shares: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    engagement_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    posts_last_30d: Mapped[int] = mapped_column(Integer, nullable=False)
    engagement_volatility: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    audience_authenticity_score: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 4),
        nullable=True,
    )
    suspicious_spike_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    audience_summary: Mapped[dict[str, Any] | None] = mapped_column(
        AudienceSummaryType,
        nullable=True,
    )

    profile: Mapped["CreatorPlatformProfile"] = relationship(back_populates="metric_snapshots")
    baseline_for_participations: Mapped[list["CampaignParticipation"]] = relationship(
        back_populates="baseline_snapshot",
        primaryjoin=(
            "and_(CreatorMetricSnapshot.id == CampaignParticipation.baseline_snapshot_id, "
            "CreatorMetricSnapshot.profile_id == CampaignParticipation.profile_id)"
        ),
        foreign_keys="[CampaignParticipation.baseline_snapshot_id, CampaignParticipation.profile_id]",
        overlaps="participations,profile",
    )
