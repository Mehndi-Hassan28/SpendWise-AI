"""SQLAlchemy models for campaign participations and observed campaign results."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import (
    ATTRIBUTION_MODELS,
    CONTENT_FORMATS,
    MEASUREMENT_WINDOWS,
    PARTICIPATION_STATUSES,
    ProvenanceMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    currency_usd_check,
    provenance_check_constraints,
    sql_in_clause,
)

if TYPE_CHECKING:
    from app.db.models.brand import Campaign
    from app.db.models.creator import Creator, CreatorMetricSnapshot, CreatorPlatformProfile


class CampaignParticipation(UUIDPrimaryKeyMixin, ProvenanceMixin, TimestampMixin, Base):
    """Links one canonical creator (via one platform profile) to a campaign."""

    __tablename__ = "campaign_participations"
    __table_args__ = (
        UniqueConstraint(
            "campaign_id",
            "creator_id",
            name="uq_campaign_participations_campaign_creator",
        ),
        ForeignKeyConstraint(
            ["profile_id", "creator_id"],
            ["creator_platform_profiles.id", "creator_platform_profiles.creator_id"],
            ondelete="RESTRICT",
            name="fk_campaign_participations_profile_creator",
        ),
        ForeignKeyConstraint(
            ["baseline_snapshot_id", "profile_id"],
            ["creator_metric_snapshots.id", "creator_metric_snapshots.profile_id"],
            ondelete="RESTRICT",
            name="fk_campaign_participations_baseline_snapshot_profile",
        ),
        currency_usd_check(),
        CheckConstraint("agreed_fee_usd > 0", name="agreed_fee_positive"),
        CheckConstraint("deliverables_count >= 1", name="deliverables_count_positive"),
        CheckConstraint(sql_in_clause("status", PARTICIPATION_STATUSES), name="status_valid"),
        CheckConstraint(
            sql_in_clause("content_format", CONTENT_FORMATS),
            name="content_format_valid",
        ),
        *provenance_check_constraints(),
        Index("ix_campaign_participations_campaign_id", "campaign_id"),
        Index("ix_campaign_participations_creator_id", "creator_id"),
        Index("ix_campaign_participations_profile_id", "profile_id"),
        Index("ix_campaign_participations_baseline_snapshot_id", "baseline_snapshot_id"),
        Index("ix_campaign_participations_status", "status"),
    )

    campaign_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campaigns.id", ondelete="CASCADE"),
        nullable=False,
    )
    creator_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("creators.id", ondelete="RESTRICT"),
        nullable=False,
    )
    profile_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    baseline_snapshot_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    agreed_fee_usd: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    deliverables_count: Mapped[int] = mapped_column(Integer, nullable=False)
    content_format: Mapped[str] = mapped_column(String(32), nullable=False)
    is_exclusive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")

    campaign: Mapped["Campaign"] = relationship(back_populates="participations")
    creator: Mapped["Creator"] = relationship(
        back_populates="participations",
        foreign_keys=[creator_id],
    )
    profile: Mapped["CreatorPlatformProfile"] = relationship(
        back_populates="participations",
        primaryjoin=(
            "and_(CampaignParticipation.profile_id == CreatorPlatformProfile.id, "
            "CampaignParticipation.creator_id == CreatorPlatformProfile.creator_id)"
        ),
        foreign_keys=[profile_id, creator_id],
        overlaps="creator,participations",
    )
    baseline_snapshot: Mapped["CreatorMetricSnapshot | None"] = relationship(
        back_populates="baseline_for_participations",
        primaryjoin=(
            "and_(CampaignParticipation.baseline_snapshot_id == CreatorMetricSnapshot.id, "
            "CampaignParticipation.profile_id == CreatorMetricSnapshot.profile_id)"
        ),
        foreign_keys=[baseline_snapshot_id, profile_id],
        overlaps="participations,profile",
    )
    results: Mapped[list["CampaignResult"]] = relationship(
        back_populates="participation",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class CampaignResult(UUIDPrimaryKeyMixin, ProvenanceMixin, TimestampMixin, Base):
    """Cumulative observed performance outcomes for a participation and measurement window."""

    __tablename__ = "campaign_results"
    __table_args__ = (
        UniqueConstraint(
            "participation_id",
            "measurement_window",
            name="uq_campaign_results_participation_window",
        ),
        currency_usd_check(),
        CheckConstraint(
            sql_in_clause("measurement_window", MEASUREMENT_WINDOWS),
            name="measurement_window_valid",
        ),
        CheckConstraint(
            "(measurement_window = 'final' AND is_final = true) "
            "OR (measurement_window <> 'final' AND is_final = false)",
            name="measurement_window_final_consistency",
        ),
        CheckConstraint(
            sql_in_clause("attribution_model", ATTRIBUTION_MODELS),
            name="attribution_model_valid",
        ),
        CheckConstraint(
            "impressions >= 0 AND reach >= 0 AND engagements >= 0 AND clicks >= 0",
            name="delivery_counts_non_negative",
        ),
        CheckConstraint(
            "click_through_conversions >= 0 AND view_through_conversions >= 0 "
            "AND conversions >= 0",
            name="conversion_counts_non_negative",
        ),
        CheckConstraint("reach <= impressions AND clicks <= impressions", name="funnel_bounds_valid"),
        CheckConstraint(
            "conversions = click_through_conversions + view_through_conversions",
            name="conversions_sum_matches",
        ),
        CheckConstraint(
            "attribution_model <> 'click_through' OR view_through_conversions = 0",
            name="click_through_attribution_valid",
        ),
        CheckConstraint(
            "attribution_model <> 'view_through' OR click_through_conversions = 0",
            name="view_through_attribution_valid",
        ),
        CheckConstraint("attributed_revenue_usd >= 0", name="attributed_revenue_non_negative"),
        CheckConstraint(
            "estimated_emv_usd IS NULL OR estimated_emv_usd >= 0",
            name="estimated_emv_non_negative",
        ),
        *provenance_check_constraints(),
        Index("ix_campaign_results_participation_id", "participation_id"),
        Index(
            "ix_campaign_results_measurement_window_final",
            "measurement_window",
            "is_final",
        ),
        Index("ix_campaign_results_measured_at", "measured_at"),
    )

    participation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("campaign_participations.id", ondelete="CASCADE"),
        nullable=False,
    )
    measurement_window: Mapped[str] = mapped_column(String(24), nullable=False)
    is_final: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attribution_model: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="click_and_view",
    )
    impressions: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reach: Mapped[int] = mapped_column(BigInteger, nullable=False)
    engagements: Mapped[int] = mapped_column(BigInteger, nullable=False)
    clicks: Mapped[int] = mapped_column(BigInteger, nullable=False)
    click_through_conversions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    view_through_conversions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    conversions: Mapped[int] = mapped_column(Integer, nullable=False)
    attributed_revenue_usd: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    estimated_emv_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")

    participation: Mapped["CampaignParticipation"] = relationship(back_populates="results")


@event.listens_for(CampaignResult, "before_update")
def _prevent_campaign_result_update(_mapper, _connection, _target) -> None:
    """Enforce ORM-level immutability for CampaignResult rows."""
    raise ValueError("CampaignResult rows are immutable and cannot be updated.")


@event.listens_for(CampaignResult, "before_delete")
def _prevent_campaign_result_delete(_mapper, _connection, _target) -> None:
    """Enforce ORM-level immutability against deleting CampaignResult rows."""
    raise ValueError("CampaignResult rows are immutable and cannot be deleted.")
