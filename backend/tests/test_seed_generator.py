"""Focused unit and integrity tests for the M2.4 deterministic synthetic generator."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import create_engine, event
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
from app.db.seed import (
    SPENDWISE_SEED_NAMESPACE,
    deterministic_uuid,
    generate_synthetic_dataset,
)

AS_OF_UTC = datetime(2026, 12, 30, 0, 0, 0, tzinfo=timezone.utc)
AS_OF_DATE = date(2026, 12, 30)


@pytest.fixture(scope="module")
def default_dataset():
    """Generate the default seed=42 dataset once for read-only assertions."""
    return generate_synthetic_dataset(
        settings=Settings(_env_file=None, random_seed=42, seed_version="v1.0.0")
    )


def _snapshot_signature(dataset) -> dict[str, list[tuple]]:
    return {
        "brands": [
            (b.id, b.slug, b.industry, b.typical_monthly_budget_usd, b.created_at)
            for b in dataset.brands
        ],
        "creators": [
            (c.id, c.external_key, c.display_name, c.brand_safety_score, c.created_at)
            for c in dataset.creators
        ],
        "profiles": [
            (p.id, p.creator_id, p.platform, p.handle, p.tier, p.estimated_fee_usd)
            for p in dataset.creator_platform_profiles
        ],
        "snapshots": [
            (
                s.id,
                s.profile_id,
                s.captured_at,
                s.followers_count,
                s.follower_growth_rate_30d,
                s.engagement_rate,
                s.suspicious_spike_flag,
                s.audience_summary,
            )
            for s in dataset.creator_metric_snapshots
        ],
        "campaigns": [
            (
                c.id,
                c.external_key,
                c.brand_id,
                c.status,
                c.start_date,
                c.end_date,
                c.budget_usd,
            )
            for c in dataset.campaigns
        ],
        "participations": [
            (
                p.id,
                p.campaign_id,
                p.creator_id,
                p.profile_id,
                p.baseline_snapshot_id,
                p.status,
                p.agreed_fee_usd,
            )
            for p in dataset.campaign_participations
        ],
        "results": [
            (
                r.id,
                r.participation_id,
                r.measurement_window,
                r.is_final,
                r.measured_at,
                r.attribution_model,
                r.impressions,
                r.reach,
                r.engagements,
                r.clicks,
                r.click_through_conversions,
                r.view_through_conversions,
                r.conversions,
                r.attributed_revenue_usd,
                r.estimated_emv_usd,
            )
            for r in dataset.campaign_results
        ],
    }


def test_exact_and_bounded_dataset_counts(default_dataset) -> None:
    counts = default_dataset.counts
    assert counts["brands"] == 12
    assert counts["creators"] == 130
    assert counts["creator_platform_profiles"] == 200
    assert counts["creator_metric_snapshots"] == 3600
    assert counts["campaigns"] == 80
    assert counts["campaign_participations"] == 560
    assert 600 <= counts["campaign_results"] <= 690
    assert default_dataset.total_rows == sum(counts.values())

    # Exact creator profile multiplicity: 75x1 + 40x2 + 15x3 = 200.
    profiles_per_creator = Counter(p.creator_id for p in default_dataset.creator_platform_profiles)
    multiplicity = Counter(profiles_per_creator.values())
    assert multiplicity == {1: 75, 2: 40, 3: 15}


def test_generation_is_deterministic_with_uuid5_ids(default_dataset) -> None:
    rerun = generate_synthetic_dataset(
        settings=Settings(_env_file=None, random_seed=42, seed_version="v1.0.0")
    )
    assert _snapshot_signature(default_dataset) == _snapshot_signature(rerun)

    # Every generated ID must be a valid version-5 UUID matching the helper.
    for row in (
        *default_dataset.brands,
        *default_dataset.creators,
        *default_dataset.creator_platform_profiles,
        *default_dataset.creator_metric_snapshots,
        *default_dataset.campaigns,
        *default_dataset.campaign_participations,
        *default_dataset.campaign_results,
    ):
        assert isinstance(row.id, UUID)
        assert row.id.version == 5

    expected_brand_id = deterministic_uuid(
        "brand",
        default_dataset.brands[0].slug,
        random_seed=42,
        seed_version="v1.0.0",
        namespace=SPENDWISE_SEED_NAMESPACE,
    )
    assert default_dataset.brands[0].id == expected_brand_id


def test_different_seed_or_version_changes_ids_and_validates_inputs(default_dataset) -> None:
    other_seed = generate_synthetic_dataset(
        settings=Settings(_env_file=None, random_seed=99, seed_version="v1.0.0")
    )
    other_version = generate_synthetic_dataset(
        settings=Settings(_env_file=None, random_seed=42, seed_version="v1.1.0")
    )

    assert default_dataset.brands[0].id != other_seed.brands[0].id
    assert default_dataset.brands[0].id != other_version.brands[0].id
    assert all(b.seed_version == "v1.1.0" for b in other_version.brands)

    with pytest.raises(ValueError, match="timezone-aware"):
        generate_synthetic_dataset(dataset_as_of=datetime(2026, 12, 30, 0, 0, 0))

    with pytest.raises(ValueError, match="non-empty"):
        generate_synthetic_dataset(seed_version="   ")


def test_all_provenance_and_usd_currency_invariants(default_dataset) -> None:
    all_rows = (
        *default_dataset.brands,
        *default_dataset.creators,
        *default_dataset.creator_platform_profiles,
        *default_dataset.creator_metric_snapshots,
        *default_dataset.campaigns,
        *default_dataset.campaign_participations,
        *default_dataset.campaign_results,
    )
    for row in all_rows:
        assert row.is_synthetic is True
        assert row.data_source == "synthetic"
        assert row.seed_version == "v1.0.0"

    money_rows = (
        *default_dataset.brands,
        *default_dataset.campaigns,
        *default_dataset.creator_platform_profiles,
        *default_dataset.campaign_participations,
        *default_dataset.campaign_results,
    )
    for row in money_rows:
        assert row.currency == "USD"


def test_chronological_splits_statuses_and_no_temporal_leakage(default_dataset) -> None:
    # 18 exact monthly snapshots per profile: 2025-07-01 .. 2026-12-01 UTC.
    expected_dates = [
        datetime(2025, m, 1, tzinfo=timezone.utc) for m in range(7, 13)
    ] + [datetime(2026, m, 1, tzinfo=timezone.utc) for m in range(1, 13)]
    assert len(expected_dates) == 18

    snaps_by_profile: dict[UUID, list[CreatorMetricSnapshot]] = defaultdict(list)
    for snap in default_dataset.creator_metric_snapshots:
        snaps_by_profile[snap.profile_id].append(snap)
        assert snap.captured_at <= AS_OF_UTC

    for profile_snaps in snaps_by_profile.values():
        ordered = sorted(profile_snaps, key=lambda s: s.captured_at)
        assert [s.captured_at for s in ordered] == expected_dates
        assert ordered[0].follower_growth_rate_30d is None
        assert all(s.follower_growth_rate_30d is not None for s in ordered[1:])

    split_counts = Counter(default_dataset.campaign_splits.values())
    assert split_counts == {
        "train": 50,
        "validation": 14,
        "test": 10,
        "active": 3,
        "upcoming": 3,
    }

    campaigns_by_id = {c.id: c for c in default_dataset.campaigns}
    parts_by_id = {p.id: p for p in default_dataset.campaign_participations}
    results_by_campaign: dict[UUID, list[CampaignResult]] = defaultdict(list)
    for res in default_dataset.campaign_results:
        assert res.measured_at <= AS_OF_UTC
        part = parts_by_id[res.participation_id]
        results_by_campaign[part.campaign_id].append(res)

    train_final_dates = []
    val_start_dates = []
    val_final_dates = []
    test_start_dates = []

    for campaign in default_dataset.campaigns:
        split = default_dataset.campaign_splits[campaign.id]
        cmp_results = results_by_campaign[campaign.id]

        if split in ("train", "validation", "test"):
            assert campaign.status == "completed"
            assert campaign.end_date < AS_OF_DATE
            finals = [r for r in cmp_results if r.is_final]
            assert finals
            for r in finals:
                assert r.measured_at >= datetime.combine(campaign.end_date, time.min, tzinfo=timezone.utc)
            if split == "train":
                train_final_dates.extend(r.measured_at for r in finals)
            elif split == "validation":
                val_start_dates.append(campaign.start_date)
                val_final_dates.extend(r.measured_at for r in finals)
            else:
                test_start_dates.append(campaign.start_date)
        elif split == "active":
            assert campaign.status == "active"
            assert campaign.start_date <= AS_OF_DATE < campaign.end_date
            assert cmp_results
            assert all(not r.is_final and r.measurement_window == "7d" for r in cmp_results)
        else:
            assert split == "upcoming"
            assert campaign.status in ("planned", "draft")
            assert campaign.start_date > AS_OF_DATE
            assert cmp_results == []

    # Strictly non-overlapping leak-free boundaries.
    assert max(train_final_dates) <= datetime(2026, 6, 1, tzinfo=timezone.utc)
    assert min(val_start_dates) >= date(2026, 6, 5)
    assert max(val_final_dates) <= datetime(2026, 9, 1, tzinfo=timezone.utc)
    assert min(test_start_dates) >= date(2026, 9, 5)

    assert len(campaigns_by_id) == 80


def test_baseline_snapshots_match_profile_and_precede_campaign_start(default_dataset) -> None:
    campaigns_by_id = {c.id: c for c in default_dataset.campaigns}
    profiles_by_id = {p.id: p for p in default_dataset.creator_platform_profiles}
    snaps_by_id = {s.id: s for s in default_dataset.creator_metric_snapshots}
    snaps_by_profile: dict[UUID, list[CreatorMetricSnapshot]] = defaultdict(list)
    for s in default_dataset.creator_metric_snapshots:
        snaps_by_profile[s.profile_id].append(s)

    seen_campaign_creator: set[tuple[UUID, UUID]] = set()
    for part in default_dataset.campaign_participations:
        pair = (part.campaign_id, part.creator_id)
        assert pair not in seen_campaign_creator
        seen_campaign_creator.add(pair)

        profile = profiles_by_id[part.profile_id]
        assert profile.creator_id == part.creator_id

        campaign = campaigns_by_id[part.campaign_id]
        start_utc = datetime.combine(campaign.start_date, time.min, tzinfo=timezone.utc)

        assert part.baseline_snapshot_id is not None
        baseline = snaps_by_id[part.baseline_snapshot_id]
        assert baseline.profile_id == part.profile_id
        assert baseline.captured_at <= start_utc

        # Must be the latest eligible snapshot and within 45 days of campaign start.
        latest_eligible = max(
            (s.captured_at for s in snaps_by_profile[part.profile_id] if s.captured_at <= start_utc)
        )
        assert baseline.captured_at == latest_eligible
        assert (start_utc - baseline.captured_at) <= timedelta(days=45)


def test_cumulative_window_monotonicity_and_attribution_rules(default_dataset) -> None:
    parts_by_id = {p.id: p for p in default_dataset.campaign_participations}
    campaigns_by_id = {c.id: c for c in default_dataset.campaigns}
    results_by_part: dict[UUID, dict[str, CampaignResult]] = defaultdict(dict)
    attribution_models = set()

    for res in default_dataset.campaign_results:
        window_map = results_by_part[res.participation_id]
        assert res.measurement_window not in window_map
        window_map[res.measurement_window] = res
        attribution_models.add(res.attribution_model)

        assert res.is_final == (res.measurement_window == "final")
        assert res.reach <= res.impressions
        assert res.clicks <= res.impressions
        assert res.conversions == res.click_through_conversions + res.view_through_conversions
        if res.attribution_model == "click_through":
            assert res.view_through_conversions == 0
        elif res.attribution_model == "view_through":
            assert res.click_through_conversions == 0

    assert attribution_models == {"click_and_view", "click_through", "view_through"}

    dual_window_count = 0
    for part_id, window_map in results_by_part.items():
        part = parts_by_id[part_id]
        campaign = campaigns_by_id[part.campaign_id]
        t0_utc = datetime.combine(campaign.start_date, time.min, tzinfo=timezone.utc)

        if "7d" in window_map:
            assert window_map["7d"].measured_at >= t0_utc + timedelta(days=7)

        if "7d" in window_map and "final" in window_map:
            dual_window_count += 1
            interim = window_map["7d"]
            final = window_map["final"]
            assert interim.measured_at < final.measured_at
            assert interim.impressions <= final.impressions
            assert interim.reach <= final.reach
            assert interim.engagements <= final.engagements
            assert interim.clicks <= final.clicks
            assert interim.click_through_conversions <= final.click_through_conversions
            assert interim.view_through_conversions <= final.view_through_conversions
            assert interim.conversions <= final.conversions
            assert interim.attributed_revenue_usd <= final.attributed_revenue_usd
            if interim.estimated_emv_usd is not None and final.estimated_emv_usd is not None:
                assert interim.estimated_emv_usd <= final.estimated_emv_usd

    assert dual_window_count > 0

    # Exercises realistic anomalies and nullable columns.
    assert any(s.suspicious_spike_flag for s in default_dataset.creator_metric_snapshots)
    assert any(s.audience_summary is None for s in default_dataset.creator_metric_snapshots)
    assert any(s.audience_summary is not None for s in default_dataset.creator_metric_snapshots)
    assert any(r.estimated_emv_usd is None for r in default_dataset.campaign_results)


def test_generated_dataset_persists_cleanly_with_sqlite_fk_checks(default_dataset) -> None:
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)

    # Re-generate fresh ORM instances so we do not mutate the module fixture's session state.
    fresh = generate_synthetic_dataset(
        settings=Settings(_env_file=None, random_seed=42, seed_version="v1.0.0")
    )
    session = factory()
    try:
        session.add_all(fresh.brands)
        session.add_all(fresh.creators)
        session.flush()
        session.add_all(fresh.creator_platform_profiles)
        session.add_all(fresh.campaigns)
        session.flush()
        session.add_all(fresh.creator_metric_snapshots)
        session.flush()
        session.add_all(fresh.campaign_participations)
        session.flush()
        session.add_all(fresh.campaign_results)
        session.commit()

        assert session.query(Brand).count() == 12
        assert session.query(Creator).count() == 130
        assert session.query(CreatorPlatformProfile).count() == 200
        assert session.query(CreatorMetricSnapshot).count() == 3600
        assert session.query(Campaign).count() == 80
        assert session.query(CampaignParticipation).count() == 560
        assert session.query(CampaignResult).count() == len(default_dataset.campaign_results)
        assert isinstance(session.query(Campaign).first().budget_usd, Decimal)
    finally:
        session.close()
        engine.dispose()
