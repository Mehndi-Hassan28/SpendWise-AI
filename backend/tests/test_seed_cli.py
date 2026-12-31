"""Tests for M2.5 idempotent seed loader and CLI (file-backed SQLite + CLI guards)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, event, func, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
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
import app.db.seed as seed_pkg
from app.db.seed import (
    MAX_BATCH_SIZE,
    MAX_REPORTED_CONFLICTS,
    REQUIRED_TABLES,
    SEED_ADVISORY_LOCK_KEY,
    SEED_LOCK_TIMEOUT_MS,
    SeedConflictError,
    SeedGuardError,
    generate_synthetic_dataset,
    seed_database,
)
from app.db.seed.cli import build_parser, main as cli_main
from app.db.seed.loader import _acquire_advisory_lock


def _make_file_sqlite_engine(db_path: Path, *, create_schema: bool = True) -> Engine:
    """Create a file-backed SQLite engine with foreign keys enforced."""
    engine = create_engine(f"sqlite:///{db_path}")

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    if create_schema:
        Base.metadata.create_all(engine)
    return engine


def _make_settings(**overrides) -> Settings:
    defaults = {
        "_env_file": None,
        "app_env": "development",
        "data_source_mode": "synthetic",
        "random_seed": 42,
        "seed_version": "v1.0.0",
        "dataset_as_of": datetime(2026, 12, 30, 0, 0, 0, tzinfo=timezone.utc),
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _table_counts(engine: Engine) -> dict[str, int]:
    models = {
        "brands": Brand,
        "creators": Creator,
        "creator_platform_profiles": CreatorPlatformProfile,
        "campaigns": Campaign,
        "creator_metric_snapshots": CreatorMetricSnapshot,
        "campaign_participations": CampaignParticipation,
        "campaign_results": CampaignResult,
    }
    with Session(engine) as session:
        return {name: session.scalar(select(func.count()).select_from(model)) or 0 for name, model in models.items()}


def test_package_preserves_m24_exports_and_adds_m25_exports() -> None:
    expected = {
        "SPENDWISE_SEED_NAMESPACE",
        "SplitName",
        "SyntheticDataset",
        "deterministic_uuid",
        "generate_synthetic_dataset",
        "DEFAULT_BATCH_SIZE",
        "MAX_BATCH_SIZE",
        "MAX_REPORTED_CONFLICTS",
        "REQUIRED_TABLES",
        "SEED_ADVISORY_LOCK_KEY",
        "SEED_LOCK_TIMEOUT_MS",
        "SeedConflict",
        "SeedConflictError",
        "SeedError",
        "SeedGuardError",
        "SeedRunReport",
        "TableSeedReport",
        "seed_database",
        "validate_seed_settings",
    }
    assert expected <= set(seed_pkg.__all__)
    for name in expected:
        assert hasattr(seed_pkg, name)


def test_insert_and_repeat_execution_are_idempotent_on_sqlite(tmp_path: Path) -> None:
    engine = _make_file_sqlite_engine(tmp_path / "seed_idempotent.db")
    settings = _make_settings()
    try:
        first = seed_database(settings=settings, engine=engine, require_postgresql=False)
        assert first.dry_run is False
        assert first.dialect == "sqlite"
        assert first.advisory_lock_acquired is False
        assert first.total_inserted == first.total_generated
        assert first.total_skipped == 0

        counts_after_first = _table_counts(engine)
        assert counts_after_first["brands"] == 12
        assert counts_after_first["creators"] == 130
        assert counts_after_first["creator_platform_profiles"] == 200
        assert counts_after_first["creator_metric_snapshots"] == 3600
        assert counts_after_first["campaigns"] == 80
        assert counts_after_first["campaign_participations"] == 560
        assert counts_after_first["campaign_results"] == first.tables[-1].generated

        with Session(engine) as session:
            first_brand = session.scalar(select(Brand).order_by(Brand.slug))
            assert first_brand is not None
            original_updated_at = first_brand.updated_at
            original_budget = first_brand.typical_monthly_budget_usd
            assert isinstance(original_budget, Decimal)

            snap_with_audience = session.scalar(
                select(CreatorMetricSnapshot).where(
                    CreatorMetricSnapshot.audience_summary.is_not(None)
                )
            )
            assert snap_with_audience is not None
            assert isinstance(snap_with_audience.audience_summary, dict)

        # Second identical run must insert 0 and skip every generated row without overwriting.
        second = seed_database(settings=settings, engine=engine, require_postgresql=False)
        assert second.total_inserted == 0
        assert second.total_skipped == first.total_generated
        assert _table_counts(engine) == counts_after_first

        with Session(engine) as session:
            brand_after = session.scalar(select(Brand).order_by(Brand.slug))
            assert brand_after is not None
            assert brand_after.updated_at == original_updated_at
            assert brand_after.typical_monthly_budget_usd == original_budget
    finally:
        engine.dispose()


def test_dry_run_reports_projected_counts_without_writing(tmp_path: Path) -> None:
    engine = _make_file_sqlite_engine(tmp_path / "seed_dry_run.db")
    settings = _make_settings()
    try:
        dry_empty = seed_database(
            settings=settings,
            engine=engine,
            dry_run=True,
            require_postgresql=False,
        )
        assert dry_empty.dry_run is True
        assert dry_empty.total_inserted == dry_empty.total_generated
        assert dry_empty.total_skipped == 0
        assert all(count == 0 for count in _table_counts(engine).values())

        # Live seed then dry-run again should project 0 inserts and all skips.
        live = seed_database(settings=settings, engine=engine, require_postgresql=False)
        counts_before = _table_counts(engine)

        dry_seeded = seed_database(
            settings=settings,
            engine=engine,
            dry_run=True,
            require_postgresql=False,
        )
        assert dry_seeded.dry_run is True
        assert dry_seeded.total_inserted == 0
        assert dry_seeded.total_skipped == live.total_generated
        assert _table_counts(engine) == counts_before
    finally:
        engine.dispose()


def test_partial_same_seed_resumes_cleanly_without_overwriting(tmp_path: Path) -> None:
    engine = _make_file_sqlite_engine(tmp_path / "seed_partial.db")
    settings = _make_settings()
    dataset = generate_synthetic_dataset(settings=settings)
    try:
        with sessionmaker(bind=engine, expire_on_commit=False)() as session:
            session.add_all(dataset.brands)
            session.add_all(dataset.creators)
            session.commit()

        # Re-run on fresh dataset instance to avoid session attachment issues.
        report = seed_database(
            settings=settings,
            engine=engine,
            dataset=generate_synthetic_dataset(settings=settings),
            require_postgresql=False,
        )
        by_table = {item.table: item for item in report.tables}
        assert by_table["brands"].inserted == 0
        assert by_table["brands"].skipped == 12
        assert by_table["creators"].inserted == 0
        assert by_table["creators"].skipped == 130
        assert by_table["creator_platform_profiles"].inserted == 200
        assert by_table["campaigns"].inserted == 80
        assert by_table["creator_metric_snapshots"].inserted == 3600
        assert by_table["campaign_participations"].inserted == 560
        assert by_table["campaign_results"].inserted == len(dataset.campaign_results)
    finally:
        engine.dispose()


def test_conflict_on_different_seed_or_version_aborts_without_changes(tmp_path: Path) -> None:
    engine = _make_file_sqlite_engine(tmp_path / "seed_conflict.db")
    base_settings = _make_settings(random_seed=42, seed_version="v1.0.0")
    try:
        seed_database(settings=base_settings, engine=engine, require_postgresql=False)
        counts_before = _table_counts(engine)

        # Different random_seed shares natural keys (brands.slug, creators.external_key, ...).
        with pytest.raises(SeedConflictError) as seed_exc:
            seed_database(
                settings=_make_settings(random_seed=99, seed_version="v1.0.0"),
                engine=engine,
                require_postgresql=False,
            )
        assert any(c.constraint == "uq_brands_slug" for c in seed_exc.value.conflicts)
        assert _table_counts(engine) == counts_before

        # Different seed_version also collides on natural keys with new UUIDs.
        with pytest.raises(SeedConflictError) as ver_exc:
            seed_database(
                settings=_make_settings(random_seed=42, seed_version="v1.1.0"),
                engine=engine,
                require_postgresql=False,
            )
        assert ver_exc.value.conflicts
        assert _table_counts(engine) == counts_before
    finally:
        engine.dispose()


def test_conflict_with_non_synthetic_row_and_pk_collision_abort_atomically(
    tmp_path: Path,
) -> None:
    engine = _make_file_sqlite_engine(tmp_path / "seed_non_synthetic.db")
    settings = _make_settings()
    dataset = generate_synthetic_dataset(settings=settings)
    target_brand = dataset.brands[0]
    try:
        # Insert a manual non-synthetic row sharing the natural slug.
        with Session(engine) as session:
            session.add(
                Brand(
                    name="Real Customer Brand",
                    slug=target_brand.slug,
                    industry=target_brand.industry,
                    primary_region=target_brand.primary_region,
                    brand_safety_tier=target_brand.brand_safety_tier,
                    is_synthetic=False,
                    data_source="manual",
                    seed_version=None,
                )
            )
            session.commit()

        with pytest.raises(SeedConflictError) as exc_info:
            seed_database(
                settings=settings,
                engine=engine,
                dataset=dataset,
                require_postgresql=False,
            )
        assert exc_info.value.conflicts[0].table == "brands"
        # Existing manual row is untouched and no other tables were written.
        assert _table_counts(engine) == {name: (1 if name == "brands" else 0) for name in REQUIRED_TABLES}
        with Session(engine) as session:
            brand = session.scalar(select(Brand).where(Brand.slug == target_brand.slug))
            assert brand is not None
            assert brand.name == "Real Customer Brand"
            assert brand.is_synthetic is False

        # Same UUID mapped to a different natural key must also be rejected.
        engine_pk = _make_file_sqlite_engine(tmp_path / "seed_pk_collision.db")
        try:
            with Session(engine_pk) as session:
                session.add(
                    Brand(
                        id=target_brand.id,
                        name="Different Slug Same ID",
                        slug="different-slug-same-id",
                        industry="beauty",
                        primary_region="US",
                        brand_safety_tier="standard",
                        is_synthetic=True,
                        data_source="synthetic",
                        seed_version="v1.0.0",
                    )
                )
                session.commit()

            with pytest.raises(SeedConflictError) as pk_exc:
                seed_database(
                    settings=settings,
                    engine=engine_pk,
                    dataset=dataset,
                    require_postgresql=False,
                )
            assert any(c.constraint == "pk_brands" for c in pk_exc.value.conflicts)
        finally:
            engine_pk.dispose()
    finally:
        engine.dispose()


def test_conflict_truncation_stops_early_and_reports_cap(tmp_path: Path) -> None:
    engine = _make_file_sqlite_engine(tmp_path / "seed_truncation.db")
    base_settings = _make_settings(random_seed=42, seed_version="v1.0.0")
    try:
        seed_database(settings=base_settings, engine=engine, require_postgresql=False)
        with pytest.raises(SeedConflictError) as exc_info:
            seed_database(
                settings=_make_settings(random_seed=99, seed_version="v1.0.0"),
                engine=engine,
                require_postgresql=False,
            )
        err = exc_info.value
        assert len(err.conflicts) == MAX_REPORTED_CONFLICTS
        assert err.truncated is True
        assert f"truncated at {MAX_REPORTED_CONFLICTS}" in str(err)
        assert "at least 20 more" in str(err)
    finally:
        engine.dispose()


def test_preflight_fk_consistency_checks_for_profiles_campaigns_and_participations(
    tmp_path: Path,
) -> None:
    settings = _make_settings()
    dataset = generate_synthetic_dataset(settings=settings)

    # 1. Profile with matching (id, platform, handle, provenance) but wrong creator_id.
    engine_prof_min = _make_file_sqlite_engine(tmp_path / "fk_profile_min.db")
    try:
        prof = dataset.creator_platform_profiles[0]
        other_creator = next(c for c in dataset.creators if c.id != prof.creator_id)
        with Session(engine_prof_min) as session:
            session.add(other_creator.__class__(
                id=other_creator.id,
                external_key=other_creator.external_key,
                display_name=other_creator.display_name,
                primary_category=other_creator.primary_category,
                country_code=other_creator.country_code,
                primary_language=other_creator.primary_language,
                brand_safety_score=other_creator.brand_safety_score,
                is_active=other_creator.is_active,
                is_synthetic=True,
                data_source="synthetic",
                seed_version="v1.0.0",
                created_at=other_creator.created_at,
                updated_at=other_creator.updated_at,
            ))
            session.add(CreatorPlatformProfile(
                id=prof.id,
                creator_id=other_creator.id,
                platform=prof.platform,
                handle=prof.handle,
                niche=prof.niche,
                tier=prof.tier,
                estimated_fee_usd=prof.estimated_fee_usd,
                currency="USD",
                is_verified_account=prof.is_verified_account,
                is_active=prof.is_active,
                is_synthetic=True,
                data_source="synthetic",
                seed_version="v1.0.0",
                created_at=prof.created_at,
                updated_at=prof.updated_at,
            ))
            session.commit()

        with pytest.raises(SeedConflictError) as exc_prof:
            seed_database(
                settings=settings,
                engine=engine_prof_min,
                dataset=generate_synthetic_dataset(settings=settings),
                require_postgresql=False,
            )
        assert any(
            c.table == "creator_platform_profiles" and "creator_id" in c.reason
            for c in exc_prof.value.conflicts
        )
    finally:
        engine_prof_min.dispose()

    # 2. Campaign with matching (id, external_key, provenance) but wrong brand_id.
    engine_cmp = _make_file_sqlite_engine(tmp_path / "fk_campaign.db")
    try:
        cmp = dataset.campaigns[0]
        other_brand = next(b for b in dataset.brands if b.id != cmp.brand_id)
        with Session(engine_cmp) as session:
            session.add(Brand(
                id=other_brand.id,
                name=other_brand.name,
                slug=other_brand.slug,
                industry=other_brand.industry,
                primary_region=other_brand.primary_region,
                brand_safety_tier=other_brand.brand_safety_tier,
                typical_monthly_budget_usd=other_brand.typical_monthly_budget_usd,
                currency="USD",
                is_synthetic=True,
                data_source="synthetic",
                seed_version="v1.0.0",
                created_at=other_brand.created_at,
                updated_at=other_brand.updated_at,
            ))
            session.add(Campaign(
                id=cmp.id,
                brand_id=other_brand.id,
                external_key=cmp.external_key,
                name=cmp.name,
                objective=cmp.objective,
                status=cmp.status,
                target_category=cmp.target_category,
                target_region=cmp.target_region,
                target_platform=cmp.target_platform,
                budget_usd=cmp.budget_usd,
                risk_ceiling=cmp.risk_ceiling,
                currency="USD",
                start_date=cmp.start_date,
                end_date=cmp.end_date,
                is_synthetic=True,
                data_source="synthetic",
                seed_version="v1.0.0",
                created_at=cmp.created_at,
                updated_at=cmp.updated_at,
            ))
            session.commit()

        with pytest.raises(SeedConflictError) as exc_cmp:
            seed_database(
                settings=settings,
                engine=engine_cmp,
                dataset=generate_synthetic_dataset(settings=settings),
                require_postgresql=False,
            )
        assert any(
            c.table == "campaigns" and "brand_id" in c.reason
            for c in exc_cmp.value.conflicts
        )
    finally:
        engine_cmp.dispose()

    # 3. Participation with matching (id, campaign_id, creator_id, provenance)
    #    but wrong baseline_snapshot_id (NULL vs expected snapshot UUID).
    engine_part = _make_file_sqlite_engine(tmp_path / "fk_participation.db")
    try:
        part = next(p for p in dataset.campaign_participations if p.baseline_snapshot_id is not None)
        cmp = next(c for c in dataset.campaigns if c.id == part.campaign_id)
        brand = next(b for b in dataset.brands if b.id == cmp.brand_id)
        creator = next(c for c in dataset.creators if c.id == part.creator_id)
        profile = next(p for p in dataset.creator_platform_profiles if p.id == part.profile_id)
        with sessionmaker(bind=engine_part, expire_on_commit=False)() as session:
            session.add_all([brand, creator, profile, cmp])
            session.flush()
            session.add(
                CampaignParticipation(
                    id=part.id,
                    campaign_id=part.campaign_id,
                    creator_id=part.creator_id,
                    profile_id=part.profile_id,
                    baseline_snapshot_id=None,
                    status=part.status,
                    agreed_fee_usd=part.agreed_fee_usd,
                    deliverables_count=part.deliverables_count,
                    content_format=part.content_format,
                    is_exclusive=part.is_exclusive,
                    currency="USD",
                    is_synthetic=True,
                    data_source="synthetic",
                    seed_version="v1.0.0",
                    created_at=part.created_at,
                    updated_at=part.updated_at,
                )
            )
            session.commit()

        with pytest.raises(SeedConflictError) as exc_part:
            seed_database(
                settings=settings,
                engine=engine_part,
                dataset=generate_synthetic_dataset(settings=settings),
                require_postgresql=False,
            )
        assert any(
            c.table == "campaign_participations" and "baseline_snapshot_id" in c.reason
            for c in exc_part.value.conflicts
        )
    finally:
        engine_part.dispose()


def test_late_table_conflict_real_write_leaves_partial_db_unchanged(tmp_path: Path) -> None:
    engine = _make_file_sqlite_engine(tmp_path / "seed_late_conflict_live.db")
    settings = _make_settings()
    dataset = generate_synthetic_dataset(settings=settings)
    try:
        # Build a minimal valid parent chain for a single campaign_result with bad seed_version.
        bad_result = dataset.campaign_results[-1]
        part = next(p for p in dataset.campaign_participations if p.id == bad_result.participation_id)
        cmp = next(c for c in dataset.campaigns if c.id == part.campaign_id)
        brand = next(b for b in dataset.brands if b.id == cmp.brand_id)
        creator = next(c for c in dataset.creators if c.id == part.creator_id)
        profile = next(p for p in dataset.creator_platform_profiles if p.id == part.profile_id)
        snapshot = (
            next(s for s in dataset.creator_metric_snapshots if s.id == part.baseline_snapshot_id)
            if part.baseline_snapshot_id is not None
            else None
        )

        with sessionmaker(bind=engine, expire_on_commit=False)() as session:
            session.add_all([brand, creator, profile, cmp])
            if snapshot is not None:
                session.add(snapshot)
            session.flush()
            session.add(part)
            session.flush()
            session.add(
                CampaignResult(
                    id=bad_result.id,
                    participation_id=bad_result.participation_id,
                    measurement_window=bad_result.measurement_window,
                    is_final=bad_result.is_final,
                    measured_at=bad_result.measured_at,
                    attribution_model=bad_result.attribution_model,
                    impressions=bad_result.impressions,
                    reach=bad_result.reach,
                    engagements=bad_result.engagements,
                    clicks=bad_result.clicks,
                    click_through_conversions=bad_result.click_through_conversions,
                    view_through_conversions=bad_result.view_through_conversions,
                    conversions=bad_result.conversions,
                    attributed_revenue_usd=bad_result.attributed_revenue_usd,
                    estimated_emv_usd=bad_result.estimated_emv_usd,
                    currency="USD",
                    is_synthetic=True,
                    data_source="synthetic",
                    seed_version="v0.9.0",
                    created_at=bad_result.created_at,
                    updated_at=bad_result.updated_at,
                )
            )
            session.commit()

        counts_before = _table_counts(engine)
        with pytest.raises(SeedConflictError) as exc_info:
            seed_database(
                settings=settings,
                engine=engine,
                dataset=generate_synthetic_dataset(settings=settings),
                dry_run=False,
                require_postgresql=False,
            )
        assert any(c.table == "campaign_results" for c in exc_info.value.conflicts)
        assert any("seed_version mismatch" in c.reason for c in exc_info.value.conflicts)
        assert _table_counts(engine) == counts_before
    finally:
        engine.dispose()


def test_coexisting_unrelated_m31_style_rows_do_not_conflict(tmp_path: Path) -> None:
    engine = _make_file_sqlite_engine(tmp_path / "seed_coexist.db")
    settings = _make_settings()
    try:
        with Session(engine) as session:
            session.add(
                Brand(
                    name="Synthetic Brand 001",
                    slug="synthetic-brand-001",
                    industry="beauty",
                    primary_region="North America",
                    brand_safety_tier="standard",
                    is_synthetic=True,
                    data_source="synthetic",
                    seed_version="m3.1-synthetic-v1",
                )
            )
            session.add(
                Creator(
                    external_key="synthetic_creator_001",
                    display_name="Synthetic Creator 001",
                    primary_category="beauty",
                    country_code="US",
                    primary_language="en",
                    brand_safety_score=Decimal("0.9300"),
                    is_active=True,
                    is_synthetic=True,
                    data_source="synthetic",
                    seed_version="m3.1-synthetic-v1",
                )
            )
            session.commit()

        report = seed_database(settings=settings, engine=engine, require_postgresql=False)
        assert report.total_inserted == report.total_generated
        counts = _table_counts(engine)
        assert counts["brands"] == 13
        assert counts["creators"] == 131
    finally:
        engine.dispose()


def test_mid_insert_failure_rolls_back_all_tables(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.db.seed.loader as loader_mod

    engine = _make_file_sqlite_engine(tmp_path / "seed_rollback.db")
    settings = _make_settings()
    real_insert = loader_mod._insert_rows_idempotent

    def _boom_on_results(connection, table, rows, *, batch_size):
        if table.name == "campaign_results":
            raise RuntimeError("simulated failure on campaign_results")
        return real_insert(connection, table, rows, batch_size=batch_size)

    monkeypatch.setattr(loader_mod, "_insert_rows_idempotent", _boom_on_results)
    try:
        with pytest.raises(RuntimeError, match="simulated failure"):
            seed_database(settings=settings, engine=engine, require_postgresql=False)
        assert all(count == 0 for count in _table_counts(engine).values())
    finally:
        engine.dispose()


def test_guards_refuse_production_non_synthetic_missing_schema_and_sqlite_cli(
    tmp_path: Path,
) -> None:
    engine_empty = _make_file_sqlite_engine(tmp_path / "seed_no_schema.db", create_schema=False)
    try:
        # Missing schema is refused and never auto-created.
        with pytest.raises(SeedGuardError, match="alembic upgrade head"):
            seed_database(
                settings=_make_settings(),
                engine=engine_empty,
                require_postgresql=False,
            )
        assert inspect(engine_empty).get_table_names() == []

        # Production mode is refused.
        with pytest.raises(SeedGuardError, match="production"):
            seed_database(
                settings=_make_settings(
                    app_env="production",
                    api_auth_enabled=True,
                    app_secret_key="p" * 40,
                    cors_origins=["https://app.spendwise.example"],
                    database_url="postgresql+psycopg://u:pw@db:5432/spendwise",
                ),
                engine=engine_empty,
                require_postgresql=True,
            )

        # Non-synthetic modes are refused.
        for mode in ("manual", "imported", "verified"):
            with pytest.raises(SeedGuardError, match="synthetic"):
                seed_database(
                    settings=_make_settings(data_source_mode=mode),
                    engine=engine_empty,
                    require_postgresql=False,
                )

        # Non-PostgreSQL engine refused when require_postgresql=True.
        with pytest.raises(SeedGuardError, match="PostgreSQL"):
            seed_database(
                settings=_make_settings(),
                engine=engine_empty,
                require_postgresql=True,
            )

        # Unconfigured DATABASE_URL refused cleanly.
        with pytest.raises(SeedGuardError, match="not configured"):
            seed_database(
                settings=_make_settings(database_url=""),
                require_postgresql=True,
            )

        # Invalid batch_size rejected (below 1 or above PostgreSQL bind limit).
        with pytest.raises(ValueError, match="batch_size"):
            seed_database(
                settings=_make_settings(),
                engine=engine_empty,
                batch_size=0,
            )
        with pytest.raises(ValueError, match="batch_size"):
            seed_database(
                settings=_make_settings(),
                engine=engine_empty,
                batch_size=MAX_BATCH_SIZE + 1,
            )
    finally:
        engine_empty.dispose()


def test_advisory_lock_executes_only_on_postgresql() -> None:
    pg_conn = MagicMock()
    pg_conn.dialect.name = "postgresql"
    assert _acquire_advisory_lock(pg_conn) is True
    assert pg_conn.execute.call_count == 2
    timeout_sql = str(pg_conn.execute.call_args_list[0].args[0])
    assert "SET LOCAL lock_timeout" in timeout_sql
    assert f"{SEED_LOCK_TIMEOUT_MS}ms" in timeout_sql
    lock_sql, lock_params = pg_conn.execute.call_args_list[1].args
    assert "pg_advisory_xact_lock" in str(lock_sql)
    assert lock_params == {"lock_key": SEED_ADVISORY_LOCK_KEY}

    sqlite_conn = MagicMock()
    sqlite_conn.dialect.name = "sqlite"
    assert _acquire_advisory_lock(sqlite_conn) is False
    sqlite_conn.execute.assert_not_called()


def test_cli_flags_overrides_security_and_credential_masking(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    parser = build_parser()
    option_strings = {opt for action in parser._actions for opt in action.option_strings}
    assert "--dry-run" in option_strings
    assert "--seed" in option_strings
    assert "--seed-version" in option_strings
    assert "--as-of" in option_strings
    # Explicitly no credential or destructive flags.
    assert "--database-url" not in option_strings
    assert "--reset" not in option_strings
    assert "--truncate" not in option_strings

    captured: dict = {}

    def _fake_seed_database(*, settings, dry_run, require_postgresql):
        captured["settings"] = settings
        captured["dry_run"] = dry_run
        captured["require_postgresql"] = require_postgresql
        from app.db.seed import SeedRunReport, TableSeedReport

        return SeedRunReport(
            dry_run=dry_run,
            dialect="postgresql",
            data_source_mode=settings.data_source_mode,
            random_seed=settings.random_seed,
            seed_version=settings.seed_version,
            dataset_as_of=settings.dataset_as_of,
            advisory_lock_acquired=True,
            tables=(TableSeedReport(table="brands", generated=12, inserted=12, skipped=0),),
        )

    monkeypatch.setattr("app.db.seed.cli.seed_database", _fake_seed_database)
    base = _make_settings(
        db_echo=True,
        database_url="postgresql+psycopg://appuser:top-secret-pw@db:5432/spendwise",
    )

    rc = cli_main(
        ["--dry-run", "--seed", "123", "--seed-version", "v2.0.0", "--as-of", "2026-11-30T12:00:00+02:00"],
        base_settings=base,
    )
    assert rc == 0
    assert captured["dry_run"] is True
    assert captured["require_postgresql"] is True
    assert captured["settings"].db_echo is False
    assert captured["settings"].random_seed == 123
    assert captured["settings"].seed_version == "v2.0.0"
    assert captured["settings"].dataset_as_of == datetime(2026, 11, 30, 10, 0, 0, tzinfo=timezone.utc)
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["advisory_lock_acquired"] is True
    assert "top-secret-pw" not in json.dumps(payload)

    # Invalid naive timestamp exits 2 without leaking password.
    rc_bad = cli_main(["--as-of", "2026-12-30T00:00:00"], base_settings=base)
    assert rc_bad == 2
    bad_err = capsys.readouterr().err
    assert "dataset_as_of" in bad_err
    assert "top-secret-pw" not in bad_err

    # CLI refuses SQLite URL.
    sqlite_base = _make_settings(database_url="sqlite:///tmp/nope.db")
    monkeypatch.setattr("app.db.seed.cli.seed_database", seed_database)
    rc_sqlite = cli_main([], base_settings=sqlite_base)
    assert rc_sqlite == 2
    assert "PostgreSQL" in capsys.readouterr().err

    # Simulated database failure never exposes password or bound SQL parameters.
    def _boom_db(*, settings, dry_run, require_postgresql):
        raise OperationalError(
            "CONNECT",
            params={"password": "leaked-param-value"},
            orig=OSError("connection refused postgresql://appuser:top-secret-pw@db:5432/spendwise"),
        )

    monkeypatch.setattr("app.db.seed.cli.seed_database", _boom_db)
    with caplog.at_level("ERROR"):
        rc_err = cli_main([], base_settings=base)
    assert rc_err == 1
    out_err = capsys.readouterr()
    combined = out_err.out + out_err.err + caplog.text
    assert "top-secret-pw" not in combined
    assert "leaked-param-value" not in combined
    assert "OperationalError" in combined


def test_python_module_help_invocation() -> None:
    backend_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-m", "app.db.seed", "--help"],
        cwd=backend_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "--dry-run" in result.stdout
    assert "--seed-version" in result.stdout
    assert "--database-url" not in result.stdout
    assert "--reset" not in result.stdout
