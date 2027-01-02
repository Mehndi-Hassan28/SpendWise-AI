"""Regression tests for leakage-safe creator history aggregation and snapshot selection."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

import app.db.models  # noqa: F401 - register domain tables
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
from app.ml.creator_history import (
    HISTORICAL_CREATOR_FEATURES,
    aggregate_creator_history,
    enrich_creator_inputs,
    missing_creator_history,
    resolve_campaign_start,
    _target_cutoff,
)
from app.ml.feature_engineering import load_generator_training_dataset


def _record(
    *,
    campaign_id: str = "past",
    end_date: str = "2026-02-28",
    is_final: bool = True,
    measured_at: str = "2026-02-28T10:00:00Z",
    created_at: str = "2026-02-28T11:00:00Z",
    impressions: int = 1000,
    engagements: int = 100,
    clicks: int = 100,
    conversions: int = 10,
    revenue: float = 400,
    fee: float = 100,
) -> dict[str, object]:
    return {
        "campaign_id": campaign_id,
        "campaign_end_date": end_date,
        "is_final": is_final,
        "measured_at": measured_at,
        "created_at": created_at,
        "impressions": impressions,
        "engagements": engagements,
        "clicks": clicks,
        "conversions": conversions,
        "attributed_revenue_usd": revenue,
        "agreed_fee_usd": fee,
    }


def test_target_cutoff_normalizes_supported_date_values_to_utc() -> None:
    expected = datetime(2026, 3, 1, tzinfo=timezone.utc)
    offset = timezone(timedelta(hours=5, minutes=30))

    assert _target_cutoff(date(2026, 3, 1)) == expected
    assert _target_cutoff("2026-03-01") == expected
    assert _target_cutoff(datetime(2026, 3, 1)) == expected
    assert _target_cutoff(datetime(2026, 3, 1, 5, 30, tzinfo=offset)) == expected
    assert _target_cutoff("2026-03-01T05:30:00+05:30") == expected
    assert _target_cutoff("not-a-date") is None


def test_history_enforces_strict_campaign_measurement_and_creation_cutoffs() -> None:
    cutoff = date(2026, 3, 1)
    records = [
        _record(),
        _record(campaign_id="end-boundary", end_date="2026-03-01"),
        _record(campaign_id="measured-boundary", measured_at="2026-03-01T00:00:00Z"),
        _record(campaign_id="created-boundary", created_at="2026-03-01T00:00:00Z"),
        _record(campaign_id="interim", is_final=False),
        _record(campaign_id="target", end_date="2026-02-01"),
    ]

    result = aggregate_creator_history(records, cutoff, target_campaign_id="target")

    assert result == {
        "historical_campaign_count": 1,
        "historical_avg_engagement_rate": 0.1,
        "historical_avg_ctr": 0.1,
        "historical_avg_conversion_rate": 0.1,
        "historical_avg_roas": 4.0,
    }


def test_history_averages_each_final_result_equally_and_keeps_real_zeroes() -> None:
    result = aggregate_creator_history(
        [
            _record(),
            _record(
                campaign_id="second",
                engagements=300,
                clicks=200,
                conversions=40,
                revenue=200,
            ),
            _record(
                campaign_id="zero",
                impressions=100,
                engagements=0,
                clicks=0,
                conversions=0,
                revenue=0,
            ),
        ],
        date(2026, 3, 1),
    )

    assert result["historical_campaign_count"] == 3
    assert result["historical_avg_engagement_rate"] == (0.1 + 0.3 + 0.0) / 3
    assert result["historical_avg_ctr"] == (0.1 + 0.2 + 0.0) / 3
    assert result["historical_avg_conversion_rate"] == (0.1 + 0.2) / 2
    assert result["historical_avg_roas"] == (4.0 + 2.0 + 0.0) / 3
    undefined_conversion_rate = aggregate_creator_history(
        [_record(clicks=0, conversions=0)],
        date(2026, 3, 1),
    )
    assert undefined_conversion_rate["historical_avg_conversion_rate"] is None
    measured_zero_conversion_rate = aggregate_creator_history(
        [_record(clicks=100, conversions=0)],
        date(2026, 3, 1),
    )
    assert measured_zero_conversion_rate["historical_avg_conversion_rate"] == 0.0


def test_known_empty_history_is_zero_count_but_unavailable_history_stays_missing() -> None:
    assert aggregate_creator_history([], date(2026, 3, 1)) == {
        "historical_campaign_count": 0,
        "historical_avg_engagement_rate": None,
        "historical_avg_ctr": None,
        "historical_avg_conversion_rate": None,
        "historical_avg_roas": None,
    }
    assert aggregate_creator_history([_record(created_at=None)], date(2026, 3, 1)) == missing_creator_history()
    assert aggregate_creator_history([_record()], None) == missing_creator_history()


def test_unavailable_database_and_unknown_creator_do_not_become_zero_history() -> None:
    rows = enrich_creator_inputs(
        None,
        [{
            "creator_id": "unknown",
            "platform": "instagram",
            "followers": 5000,
            "avg_views": 1000,
            "snapshot_captured_at": "2026-02-28T12:00:00Z",
            "historical_campaign_count": 17,
        }],
        target_start=date(2026, 3, 1),
    )

    assert {name: rows[0][name] for name in HISTORICAL_CREATOR_FEATURES} == missing_creator_history()
    assert rows[0]["historical_campaign_count"] is None
    assert rows[0]["followers"] == 5000
    assert rows[0]["avg_views"] == 1000
    assert rows[0]["brand_safety_score"] is None
    assert rows[0]["trust_score"] is None


def test_unavailable_database_rejects_future_snapshot_inputs() -> None:
    row = enrich_creator_inputs(
        None,
        [{
            "creator_id": "unknown",
            "platform": "instagram",
            "followers": 9000,
            "avg_views": 3000,
            "snapshot_captured_at": "2026-03-02T00:00:00Z",
        }],
        target_start=date(2026, 3, 1),
    )[0]

    assert row["followers"] is None
    assert row["avg_views"] is None
    assert row["snapshot_captured_at"] is None


def test_unavailable_database_rejects_snapshot_without_capture_timestamp() -> None:
    row = enrich_creator_inputs(
        None,
        [{"creator_id": "unknown", "platform": "instagram", "followers": 9000, "avg_views": 3000}],
        target_start=date(2026, 3, 1),
    )[0]

    assert row["followers"] is None
    assert row["avg_views"] is None
    assert row["snapshot_captured_at"] is None


def test_generator_training_extraction_retains_result_creation_timestamps() -> None:
    dataset = load_generator_training_dataset()

    assert dataset["campaign_results"]
    assert all(result.get("created_at") is not None for result in dataset["campaign_results"])


def test_missing_cutoff_does_not_use_a_snapshot_even_if_caller_supplies_one() -> None:
    row = enrich_creator_inputs(
        None,
        [{
            "creator_id": "creator-history",
            "platform": "instagram",
            "followers": 9000,
            "snapshot_captured_at": "2026-01-01T00:00:00Z",
        }],
        target_start=None,
    )[0]

    assert row["followers"] is None
    assert row["snapshot_captured_at"] is None


def test_db_enrichment_uses_baseline_snapshot_and_excludes_target_results(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'creator-history.db'}")

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, class_=Session, expire_on_commit=False)
    now = datetime(2026, 2, 1, tzinfo=timezone.utc)

    with factory() as session:
        brand = Brand(
            name="History Brand", slug="history-brand", industry="beauty", primary_region="US",
            brand_safety_tier="standard", currency="USD", is_synthetic=False,
            data_source="manual", seed_version=None,
        )
        creator = Creator(
            external_key="creator-history", display_name="History Creator", primary_category="beauty",
            country_code="US", primary_language="en", brand_safety_score=Decimal("0.80"),
            is_active=True, is_synthetic=False,
            data_source="manual", seed_version=None,
        )
        empty_creator = Creator(
            external_key="creator-empty-history", display_name="Empty History Creator",
            primary_category="beauty", country_code="US", primary_language="en",
            is_active=True, is_synthetic=False, data_source="manual", seed_version=None,
        )
        session.add_all([brand, creator, empty_creator])
        session.flush()
        profile = CreatorPlatformProfile(
            creator_id=creator.id, platform="instagram", handle="history", niche="beauty",
            tier="micro", estimated_fee_usd=Decimal("100.00"), currency="USD",
            is_verified_account=False, is_active=True, is_synthetic=False,
            data_source="manual", seed_version=None,
        )
        future_only_profile = CreatorPlatformProfile(
            creator_id=creator.id, platform="tiktok", handle="history-short-video", niche="beauty",
            tier="micro", estimated_fee_usd=Decimal("100.00"), currency="USD",
            is_verified_account=False, is_active=True, is_synthetic=False,
            data_source="manual", seed_version=None,
        )
        prior = Campaign(
            brand_id=brand.id, external_key="prior", name="Prior", objective="awareness",
            status="completed", target_category="beauty", target_region="US", target_platform="instagram",
            budget_usd=Decimal("1000.00"), risk_ceiling=Decimal("0.35"), currency="USD",
            start_date=date(2026, 1, 1), end_date=date(2026, 1, 31), is_synthetic=False,
            data_source="manual", seed_version=None,
        )
        target = Campaign(
            brand_id=brand.id, external_key="target", name="Target", objective="awareness",
            status="planned", target_category="beauty", target_region="US", target_platform="instagram",
            budget_usd=Decimal("1000.00"), risk_ceiling=Decimal("0.35"), currency="USD",
            start_date=date(2026, 3, 1), end_date=date(2026, 3, 31), is_synthetic=False,
            data_source="manual", seed_version=None,
        )
        session.add_all([profile, future_only_profile, prior, target])
        session.flush()
        baseline = CreatorMetricSnapshot(
            profile_id=profile.id, captured_at=now, followers_count=5000,
            avg_views=1000, avg_likes=100, avg_comments=10, avg_shares=0,
            engagement_rate=Decimal("0.0200"), posts_last_30d=4,
            audience_authenticity_score=Decimal("0.7000"),
            suspicious_spike_flag=False, is_synthetic=False, data_source="manual", seed_version=None,
        )
        future = CreatorMetricSnapshot(
            profile_id=profile.id, captured_at=datetime(2026, 3, 2, tzinfo=timezone.utc),
            followers_count=9000, avg_views=3000, avg_likes=300, avg_comments=30, avg_shares=0,
            engagement_rate=Decimal("0.0400"), posts_last_30d=4,
            suspicious_spike_flag=False, is_synthetic=False, data_source="manual", seed_version=None,
        )
        future_only = CreatorMetricSnapshot(
            profile_id=future_only_profile.id,
            captured_at=datetime(2026, 3, 2, tzinfo=timezone.utc),
            followers_count=7000, avg_views=2000, avg_likes=200, avg_comments=20, avg_shares=0,
            engagement_rate=Decimal("0.0300"), posts_last_30d=4,
            suspicious_spike_flag=False, is_synthetic=False, data_source="manual", seed_version=None,
        )
        at_cutoff = CreatorMetricSnapshot(
            profile_id=future_only_profile.id,
            captured_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
            followers_count=6500, avg_views=1500, avg_likes=150, avg_comments=15, avg_shares=0,
            engagement_rate=Decimal("0.0250"), posts_last_30d=4,
            suspicious_spike_flag=False, is_synthetic=False, data_source="manual", seed_version=None,
        )
        session.add_all([baseline, future, future_only, at_cutoff])
        session.flush()
        past_participation = CampaignParticipation(
            campaign_id=prior.id, creator_id=creator.id, profile_id=profile.id,
            baseline_snapshot_id=baseline.id, status="completed", agreed_fee_usd=Decimal("100.00"),
            deliverables_count=1, content_format="post", is_exclusive=False, currency="USD",
            is_synthetic=False, data_source="manual", seed_version=None,
        )
        target_participation = CampaignParticipation(
            campaign_id=target.id, creator_id=creator.id, profile_id=profile.id,
            baseline_snapshot_id=baseline.id, status="shortlisted", agreed_fee_usd=Decimal("100.00"),
            deliverables_count=1, content_format="post", is_exclusive=False, currency="USD",
            is_synthetic=False, data_source="manual", seed_version=None,
        )
        session.add_all([past_participation, target_participation])
        session.flush()
        session.add_all([
            CampaignResult(
                participation_id=past_participation.id, measurement_window="final", is_final=True,
                measured_at=datetime(2026, 1, 31, 20, tzinfo=timezone.utc), attribution_model="click_and_view",
                impressions=1000, reach=800, engagements=100, clicks=50, click_through_conversions=2,
                view_through_conversions=3, conversions=5, attributed_revenue_usd=Decimal("400.00"),
                currency="USD", is_synthetic=False, data_source="manual", seed_version=None,
                created_at=datetime(2026, 2, 1, tzinfo=timezone.utc),
            ),
            CampaignResult(
                participation_id=target_participation.id, measurement_window="final", is_final=True,
                measured_at=datetime(2026, 3, 1, 2, tzinfo=timezone.utc), attribution_model="click_and_view",
                impressions=1000, reach=800, engagements=900, clicks=900, click_through_conversions=1,
                view_through_conversions=0, conversions=1, attributed_revenue_usd=Decimal("9999.00"),
                currency="USD", is_synthetic=False, data_source="manual", seed_version=None,
                created_at=datetime(2026, 3, 1, 3, tzinfo=timezone.utc),
            ),
        ])
        session.commit()

        assert resolve_campaign_start(
            session,
            explicit_start=date(2026, 1, 1),
            campaign_id="target",
        ) == date(2026, 3, 1)

        result = enrich_creator_inputs(
            session,
            [{"creator_id": "creator-history", "platform": "instagram"}],
            target_start=date(2026, 3, 1),
            target_campaign_id="target",
        )[0]

        assert result["historical_campaign_count"] == 1
        assert result["historical_avg_engagement_rate"] == 0.1
        assert result["historical_avg_ctr"] == 0.05
        assert result["historical_avg_conversion_rate"] == 0.1
        assert result["historical_avg_roas"] == 4.0
        assert result["followers"] == 5000
        assert result["avg_views"] == 1000
        assert result["snapshot_captured_at"] == now
        assert result["trust_score"] == 0.75

        future_only_result = enrich_creator_inputs(
            session,
            [{"creator_id": "creator-history", "platform": "tiktok"}],
            target_start=date(2026, 3, 1),
            target_campaign_id="target",
        )[0]
        assert future_only_result["followers"] == 6500
        assert future_only_result["snapshot_captured_at"] == datetime(2026, 3, 1, tzinfo=timezone.utc)

        empty_history_result = enrich_creator_inputs(
            session,
            [{"creator_id": "creator-empty-history", "platform": "instagram"}],
            target_start=date(2026, 3, 1),
            target_campaign_id="target",
        )[0]
        assert empty_history_result["historical_campaign_count"] == 0
        assert all(
            empty_history_result[name] is None
            for name in HISTORICAL_CREATOR_FEATURES[1:]
        )

    engine.dispose()
