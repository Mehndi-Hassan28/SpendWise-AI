"""Tests for M2.2 dataset config and seven-table SQLAlchemy ORM invariants."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint, create_engine, event
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401 - register all seven MVP tables
from app.core.config import Settings
from app.db.base import Base
from app.db.models import (
    Brand,
    Campaign,
    CampaignParticipation,
    CampaignResult,
    Creator,
    CreatorMetricSnapshot,
    CreatorPlatformProfile,
)

EXPECTED_TABLES = {
    "brands",
    "campaigns",
    "creators",
    "creator_platform_profiles",
    "creator_metric_snapshots",
    "campaign_participations",
    "campaign_results",
}

MONEY_TABLES = {
    "brands",
    "campaigns",
    "creator_platform_profiles",
    "campaign_participations",
    "campaign_results",
}


@pytest.fixture
def db_session():
    """Create an isolated SQLite in-memory database with foreign keys enforced."""
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _make_base_graph(session: Session):
    """Persist a valid minimal brand, campaign, two creators, profiles, and snapshots."""
    brand = Brand(
        name="Apex Skincare",
        slug="apex-skincare",
        industry="beauty",
        primary_region="US",
        brand_safety_tier="strict",
        typical_monthly_budget_usd=Decimal("50000.00"),
    )
    campaign = Campaign(
        brand=brand,
        external_key="cmp-0001",
        name="Winter Serum Launch",
        objective="conversions",
        status="completed",
        target_category="beauty",
        target_region="US",
        budget_usd=Decimal("25000.00"),
        risk_ceiling=Decimal("0.3500"),
        start_date=date(2026, 10, 5),
        end_date=date(2026, 10, 25),
    )
    creator_a = Creator(
        external_key="crt-0001",
        display_name="Maya Lin",
        primary_category="beauty",
        country_code="US",
        primary_language="en",
        brand_safety_score=Decimal("0.9200"),
    )
    creator_b = Creator(
        external_key="crt-0002",
        display_name="Liam Cole",
        primary_category="beauty",
        country_code="US",
        primary_language="en",
        brand_safety_score=Decimal("0.8800"),
    )
    profile_a_ig = CreatorPlatformProfile(
        creator=creator_a,
        platform="instagram",
        handle="mayalin.beauty",
        niche="skincare",
        tier="micro",
        estimated_fee_usd=Decimal("2500.00"),
        min_fee_usd=Decimal("2000.00"),
        max_fee_usd=Decimal("3200.00"),
    )
    profile_a_yt = CreatorPlatformProfile(
        creator=creator_a,
        platform="youtube",
        handle="mayalinyt",
        niche="skincare",
        tier="micro",
        estimated_fee_usd=Decimal("4000.00"),
    )
    profile_b_tt = CreatorPlatformProfile(
        creator=creator_b,
        platform="tiktok",
        handle="liamcole",
        niche="skincare",
        tier="mid",
        estimated_fee_usd=Decimal("5000.00"),
    )
    snap_a_ig = CreatorMetricSnapshot(
        profile=profile_a_ig,
        captured_at=datetime(2026, 10, 1, 0, 0, 0, tzinfo=timezone.utc),
        followers_count=45000,
        avg_views=12000,
        avg_likes=1800,
        avg_comments=95,
        engagement_rate=Decimal("0.0421"),
        posts_last_30d=12,
        audience_summary={"top_countries": {"US": 0.62}, "age_brackets": {"25_34": 0.44}},
    )
    snap_b_tt = CreatorMetricSnapshot(
        profile=profile_b_tt,
        captured_at=datetime(2026, 10, 1, 0, 0, 0, tzinfo=timezone.utc),
        followers_count=180000,
        avg_views=64000,
        avg_likes=6200,
        avg_comments=210,
        engagement_rate=Decimal("0.0365"),
        posts_last_30d=18,
    )
    session.add_all(
        [brand, campaign, creator_a, creator_b, profile_a_ig, profile_a_yt, profile_b_tt, snap_a_ig, snap_b_tt]
    )
    session.commit()
    return brand, campaign, creator_a, creator_b, profile_a_ig, profile_a_yt, profile_b_tt, snap_a_ig, snap_b_tt


def test_dataset_settings_defaults_and_validation() -> None:
    """Dataset configuration exposes validated defaults and rejects naive timestamps."""
    settings = Settings(_env_file=None)
    assert settings.data_source_mode == "synthetic"
    assert settings.random_seed == 42
    assert settings.seed_version == "v1.0.0"
    assert settings.dataset_as_of == datetime(2026, 12, 30, 0, 0, 0, tzinfo=timezone.utc)
    assert settings.safe_summary()["data_source_mode"] == "synthetic"
    assert settings.safe_summary()["random_seed"] == 42
    assert settings.safe_summary()["seed_version"] == "v1.0.0"
    assert settings.safe_summary()["dataset_as_of"] == "2026-12-30T00:00:00+00:00"

    # Offset timestamp normalized to UTC.
    offset_settings = Settings(_env_file=None, dataset_as_of="2026-12-30T05:30:00+05:30")
    assert offset_settings.dataset_as_of == datetime(2026, 12, 30, 0, 0, 0, tzinfo=timezone.utc)

    # Naive timestamp rejected.
    with pytest.raises(ValidationError):
        Settings(_env_file=None, dataset_as_of="2026-12-30T00:00:00")

    # Invalid mode, blank seed version, negative seed rejected.
    with pytest.raises(ValidationError):
        Settings(_env_file=None, data_source_mode="scraped")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, seed_version="   ")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, random_seed=-1)


def test_exactly_seven_tables_and_postgresql_column_variants() -> None:
    """Metadata contains the 7 M2.1 domain tables plus M7/P1 auth tables with UUID/JSONB types."""
    assert set(Base.metadata.tables.keys()) == EXPECTED_TABLES | {"users", "refresh_tokens"}

    for table_name in EXPECTED_TABLES:
        table = Base.metadata.tables[table_name]
        id_col = table.c.id
        assert id_col.primary_key
        assert id_col.type.compile(dialect=postgresql.dialect()) == "UUID"
        assert "is_synthetic" in table.c
        assert "data_source" in table.c
        assert "seed_version" in table.c

    audience_col = Base.metadata.tables["creator_metric_snapshots"].c.audience_summary
    assert audience_col.nullable is True
    assert audience_col.type.compile(dialect=postgresql.dialect()) == "JSONB"


def test_named_constraints_and_indexes_exist() -> None:
    """Verify critical UNIQUE, composite FK, CHECK, and index definitions across metadata."""
    profiles = Base.metadata.tables["creator_platform_profiles"]
    profile_uqs = {c.name for c in profiles.constraints if isinstance(c, UniqueConstraint)}
    assert "uq_creator_platform_profiles_id_creator_id" in profile_uqs
    assert "uq_creator_platform_profiles_platform_handle" in profile_uqs

    snapshots = Base.metadata.tables["creator_metric_snapshots"]
    snapshot_uqs = {c.name for c in snapshots.constraints if isinstance(c, UniqueConstraint)}
    assert "uq_creator_metric_snapshots_id_profile_id" in snapshot_uqs
    assert "uq_creator_metric_snapshots_profile_captured_at" in snapshot_uqs

    parts = Base.metadata.tables["campaign_participations"]
    part_uqs = {c.name for c in parts.constraints if isinstance(c, UniqueConstraint)}
    part_fks = {c.name for c in parts.constraints if isinstance(c, ForeignKeyConstraint)}
    assert "uq_campaign_participations_campaign_creator" in part_uqs
    assert "fk_campaign_participations_profile_creator" in part_fks
    assert "fk_campaign_participations_baseline_snapshot_profile" in part_fks

    results = Base.metadata.tables["campaign_results"]
    result_checks = {c.name for c in results.constraints if isinstance(c, CheckConstraint)}
    assert "ck_campaign_results_conversions_sum_matches" in result_checks
    assert "ck_campaign_results_measurement_window_final_consistency" in result_checks
    # Ensure removed invalid upper-bound constraints are absent.
    joined_checks = " ".join(
        str(c.sqltext) for c in results.constraints if isinstance(c, CheckConstraint)
    )
    assert "click_through_conversions <= clicks" not in joined_checks
    assert "view_through_conversions <= impressions" not in joined_checks
    assert "conversions <= impressions" not in joined_checks

    # USD-only check present on all five money tables.
    for table_name in MONEY_TABLES:
        check_names = {
            c.name
            for c in Base.metadata.tables[table_name].constraints
            if isinstance(c, CheckConstraint)
        }
        assert f"ck_{table_name}_currency_usd_only" in check_names

    # Provenance checks present on all seven tables.
    for table_name in EXPECTED_TABLES:
        check_names = {
            c.name
            for c in Base.metadata.tables[table_name].constraints
            if isinstance(c, CheckConstraint)
        }
        assert f"ck_{table_name}_data_source_valid" in check_names
        assert f"ck_{table_name}_provenance_synthetic_match" in check_names
        assert f"ck_{table_name}_seed_version_consistency" in check_names

    # Key indexes exist.
    assert "ix_campaigns_target_category_region" in {
        idx.name for idx in Base.metadata.tables["campaigns"].indexes
    }
    assert "ix_creator_metric_snapshots_profile_captured" in {
        idx.name for idx in snapshots.indexes
    }
    assert "ix_campaign_results_measurement_window_final" in {
        idx.name for idx in results.indexes
    }


def test_provenance_and_usd_constraints_enforced(db_session: Session) -> None:
    """Provenance consistency and USD-only checks reject invalid rows."""
    # synthetic requires is_synthetic=True and non-empty seed_version.
    db_session.add(
        Brand(
            name="Bad Synthetic",
            slug="bad-synthetic",
            industry="tech",
            primary_region="US",
            brand_safety_tier="standard",
            is_synthetic=False,
            data_source="synthetic",
            seed_version="v1.0.0",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    db_session.add(
        Brand(
            name="Missing Seed Version",
            slug="missing-seed",
            industry="tech",
            primary_region="US",
            brand_safety_tier="standard",
            is_synthetic=True,
            data_source="synthetic",
            seed_version=None,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Non-USD currency rejected.
    db_session.add(
        Brand(
            name="Euro Brand",
            slug="euro-brand",
            industry="fashion",
            primary_region="DE",
            brand_safety_tier="standard",
            currency="EUR",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Valid synthetic brand succeeds.
    valid = Brand(
        name="Valid Synthetic",
        slug="valid-synthetic",
        industry="tech",
        primary_region="US",
        brand_safety_tier="standard",
        is_synthetic=True,
        data_source="synthetic",
        seed_version="v1.0.0",
    )
    db_session.add(valid)
    db_session.commit()
    assert valid.id is not None


def test_duplicate_creator_allocation_across_profiles_rejected(db_session: Session) -> None:
    """One creator cannot join the same campaign through two different platform profiles."""
    _, campaign, creator_a, _, profile_a_ig, profile_a_yt, _, snap_a_ig, _ = _make_base_graph(
        db_session
    )
    db_session.add(
        CampaignParticipation(
            campaign_id=campaign.id,
            creator_id=creator_a.id,
            profile_id=profile_a_ig.id,
            baseline_snapshot_id=snap_a_ig.id,
            status="completed",
            agreed_fee_usd=Decimal("2500.00"),
            deliverables_count=2,
            content_format="reel",
        )
    )
    db_session.commit()

    # Same creator via YouTube profile must fail UNIQUE(campaign_id, creator_id).
    db_session.add(
        CampaignParticipation(
            campaign_id=campaign.id,
            creator_id=creator_a.id,
            profile_id=profile_a_yt.id,
            baseline_snapshot_id=None,
            status="shortlisted",
            agreed_fee_usd=Decimal("4000.00"),
            deliverables_count=1,
            content_format="video",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_composite_fks_and_nullable_baseline_snapshot(db_session: Session) -> None:
    """Composite FKs reject mismatched profile/creator and baseline/profile; NULL baseline works."""
    _, campaign, creator_a, creator_b, profile_a_ig, _, profile_b_tt, _, snap_b_tt = (
        _make_base_graph(db_session)
    )

    # Profile owned by creator_b paired with creator_a must fail composite FK.
    db_session.add(
        CampaignParticipation(
            campaign_id=campaign.id,
            creator_id=creator_a.id,
            profile_id=profile_b_tt.id,
            status="shortlisted",
            agreed_fee_usd=Decimal("5000.00"),
            deliverables_count=1,
            content_format="video",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Snapshot belonging to profile_b_tt paired with profile_a_ig must fail composite FK.
    db_session.add(
        CampaignParticipation(
            campaign_id=campaign.id,
            creator_id=creator_a.id,
            profile_id=profile_a_ig.id,
            baseline_snapshot_id=snap_b_tt.id,
            status="shortlisted",
            agreed_fee_usd=Decimal("2500.00"),
            deliverables_count=1,
            content_format="reel",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Nullable baseline snapshot is allowed cleanly (even with SQLite foreign_keys=ON).
    nullable_part = CampaignParticipation(
        campaign_id=campaign.id,
        creator_id=creator_b.id,
        profile_id=profile_b_tt.id,
        baseline_snapshot_id=None,
        status="shortlisted",
        agreed_fee_usd=Decimal("5000.00"),
        deliverables_count=1,
        content_format="video",
    )
    db_session.add(nullable_part)
    db_session.commit()
    assert nullable_part.baseline_snapshot_id is None


def test_conversion_attribution_and_measurement_window_constraints(db_session: Session) -> None:
    """Validate event-based conversions, attribution rules, and interim/final coexistence."""
    _, campaign, creator_a, _, profile_a_ig, _, _, snap_a_ig, _ = _make_base_graph(db_session)
    participation = CampaignParticipation(
        id=uuid4(),
        campaign_id=campaign.id,
        creator_id=creator_a.id,
        profile_id=profile_a_ig.id,
        baseline_snapshot_id=snap_a_ig.id,
        status="completed",
        agreed_fee_usd=Decimal("2500.00"),
        deliverables_count=2,
        content_format="reel",
    )
    db_session.add(participation)
    db_session.commit()

    # Interim 7d and final coexist cleanly; repeat conversion events may exceed clicks.
    interim = CampaignResult(
        participation_id=participation.id,
        measurement_window="7d",
        is_final=False,
        measured_at=datetime(2026, 10, 12, 0, 0, 0, tzinfo=timezone.utc),
        attribution_model="click_and_view",
        impressions=1000,
        reach=800,
        engagements=120,
        clicks=20,
        click_through_conversions=25,  # > clicks allowed (total conversion events)
        view_through_conversions=10,
        conversions=35,
        attributed_revenue_usd=Decimal("4200.00"),
    )
    final = CampaignResult(
        participation_id=participation.id,
        measurement_window="final",
        is_final=True,
        measured_at=datetime(2026, 10, 30, 0, 0, 0, tzinfo=timezone.utc),
        attribution_model="click_through",
        impressions=2500,
        reach=1900,
        engagements=310,
        clicks=80,
        click_through_conversions=50,
        view_through_conversions=0,
        conversions=50,
        attributed_revenue_usd=Decimal("6800.00"),
    )
    db_session.add_all([interim, final])
    db_session.commit()

    # Duplicate measurement_window rejected.
    db_session.add(
        CampaignResult(
            participation_id=participation.id,
            measurement_window="7d",
            is_final=False,
            measured_at=datetime(2026, 10, 13, 0, 0, 0, tzinfo=timezone.utc),
            attribution_model="click_through",
            impressions=1100,
            reach=850,
            engagements=130,
            clicks=25,
            click_through_conversions=10,
            view_through_conversions=0,
            conversions=10,
            attributed_revenue_usd=Decimal("1200.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Mismatched is_final vs measurement_window rejected.
    db_session.add(
        CampaignResult(
            participation_id=participation.id,
            measurement_window="14d",
            is_final=True,
            measured_at=datetime(2026, 10, 19, 0, 0, 0, tzinfo=timezone.utc),
            attribution_model="click_and_view",
            impressions=1500,
            reach=1100,
            engagements=180,
            clicks=40,
            click_through_conversions=15,
            view_through_conversions=5,
            conversions=20,
            attributed_revenue_usd=Decimal("2400.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Wrong conversion sum rejected.
    db_session.add(
        CampaignResult(
            participation_id=participation.id,
            measurement_window="30d",
            is_final=False,
            measured_at=datetime(2026, 11, 4, 0, 0, 0, tzinfo=timezone.utc),
            attribution_model="click_and_view",
            impressions=1800,
            reach=1300,
            engagements=210,
            clicks=55,
            click_through_conversions=12,
            view_through_conversions=8,
            conversions=99,
            attributed_revenue_usd=Decimal("3000.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # view_through attribution with click_through_conversions > 0 rejected.
    db_session.add(
        CampaignResult(
            participation_id=participation.id,
            measurement_window="30d",
            is_final=False,
            measured_at=datetime(2026, 11, 4, 0, 0, 0, tzinfo=timezone.utc),
            attribution_model="view_through",
            impressions=1800,
            reach=1300,
            engagements=210,
            clicks=55,
            click_through_conversions=1,
            view_through_conversions=8,
            conversions=9,
            attributed_revenue_usd=Decimal("1000.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # reach > impressions rejected.
    db_session.add(
        CampaignResult(
            participation_id=participation.id,
            measurement_window="30d",
            is_final=False,
            measured_at=datetime(2026, 11, 4, 0, 0, 0, tzinfo=timezone.utc),
            attribution_model="view_through",
            impressions=100,
            reach=150,
            engagements=10,
            clicks=5,
            click_through_conversions=0,
            view_through_conversions=2,
            conversions=2,
            attributed_revenue_usd=Decimal("200.00"),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
