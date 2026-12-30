"""SQLAlchemy models for brands and campaigns."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models.mixins import (
    BRAND_SAFETY_TIERS,
    CAMPAIGN_OBJECTIVES,
    CAMPAIGN_STATUSES,
    PLATFORMS,
    ProvenanceMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    currency_usd_check,
    provenance_check_constraints,
    sql_in_clause,
)

if TYPE_CHECKING:
    from app.db.models.participation import CampaignParticipation


class Brand(UUIDPrimaryKeyMixin, ProvenanceMixin, TimestampMixin, Base):
    """Brand entity owning one or more influencer marketing campaigns."""

    __tablename__ = "brands"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_brands_slug"),
        currency_usd_check(),
        CheckConstraint(
            sql_in_clause("brand_safety_tier", BRAND_SAFETY_TIERS),
            name="brand_safety_tier_valid",
        ),
        CheckConstraint(
            "typical_monthly_budget_usd IS NULL OR typical_monthly_budget_usd > 0",
            name="typical_monthly_budget_positive",
        ),
        *provenance_check_constraints(),
        Index("ix_brands_industry", "industry"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    industry: Mapped[str] = mapped_column(String(64), nullable=False)
    primary_region: Mapped[str] = mapped_column(String(64), nullable=False)
    brand_safety_tier: Mapped[str] = mapped_column(String(24), nullable=False)
    typical_monthly_budget_usd: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")

    campaigns: Mapped[list["Campaign"]] = relationship(back_populates="brand")


class Campaign(UUIDPrimaryKeyMixin, ProvenanceMixin, TimestampMixin, Base):
    """Campaign configuration and target metadata for evaluation and optimization."""

    __tablename__ = "campaigns"
    __table_args__ = (
        UniqueConstraint("external_key", name="uq_campaigns_external_key"),
        currency_usd_check(),
        CheckConstraint("budget_usd > 0", name="budget_positive"),
        CheckConstraint("end_date >= start_date", name="date_range_valid"),
        CheckConstraint("risk_ceiling >= 0 AND risk_ceiling <= 1", name="risk_ceiling_bounds"),
        CheckConstraint(sql_in_clause("objective", CAMPAIGN_OBJECTIVES), name="objective_valid"),
        CheckConstraint(sql_in_clause("status", CAMPAIGN_STATUSES), name="status_valid"),
        CheckConstraint(
            f"target_platform IS NULL OR {sql_in_clause('target_platform', PLATFORMS)}",
            name="target_platform_valid",
        ),
        *provenance_check_constraints(),
        Index("ix_campaigns_brand_id", "brand_id"),
        Index("ix_campaigns_status", "status"),
        Index("ix_campaigns_start_date", "start_date"),
        Index("ix_campaigns_target_category_region", "target_category", "target_region"),
    )

    brand_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("brands.id", ondelete="RESTRICT"),
        nullable=False,
    )
    external_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    objective: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    target_category: Mapped[str] = mapped_column(String(64), nullable=False)
    target_region: Mapped[str] = mapped_column(String(64), nullable=False)
    target_platform: Mapped[str | None] = mapped_column(String(32), nullable=True)
    budget_usd: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    risk_ceiling: Mapped[Decimal] = mapped_column(
        Numeric(6, 4),
        nullable=False,
        default=Decimal("0.3500"),
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    brand: Mapped["Brand"] = relationship(back_populates="campaigns")
    participations: Mapped[list["CampaignParticipation"]] = relationship(
        back_populates="campaign",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
