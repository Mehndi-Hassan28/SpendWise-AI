"""Live PostgreSQL 16 integration and reproducibility tests (M2.6).

These tests are opt-in and safely skipped unless ``TEST_POSTGRES_URL`` is set to a
disposable PostgreSQL database whose name contains ``"test"`` (e.g.
``postgresql+psycopg://user:pass@host:5432/spendwise_test``). They never touch
the application's ``DATABASE_URL`` unless explicitly pointed at a test DB.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any
from uuid import UUID

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, func, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session

from app.core.config import Settings, normalize_database_url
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
    REQUIRED_TABLES,
    SEED_ADVISORY_LOCK_KEY,
    generate_synthetic_dataset,
    seed_database,
)
from app.db.session import create_engine_from_settings, dispose_engine

logger = logging.getLogger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"
DEFAULT_SEED = 42
DEFAULT_SEED_VERSION = "v1.0.0"
DEFAULT_AS_OF = datetime(2026, 12, 30, 0, 0, 0, tzinfo=timezone.utc)
_SUBPROCESS_TIMEOUT_SECONDS = 120
_ADVISORY_LOCK_WAITER_TIMEOUT_SECONDS = 20.0
_ADVISORY_LOCK_HOLDER_TIMEOUT_SECONDS = 25.0

_TABLE_MODELS: tuple[tuple[str, type[Any]], ...] = (
    ("brands", Brand),
    ("creators", Creator),
    ("creator_platform_profiles", CreatorPlatformProfile),
    ("campaigns", Campaign),
    ("creator_metric_snapshots", CreatorMetricSnapshot),
    ("campaign_participations", CampaignParticipation),
    ("campaign_results", CampaignResult),
)


def _is_explicit_test_db_name(db_name: str) -> bool:
    return db_name == "test" or db_name.startswith("test_") or db_name.endswith("_test")


def _safe_parse_url(raw_url: str, *, env_var_name: str):
    normalized = normalize_database_url(raw_url)
    try:
        parsed = make_url(normalized)
    except (ArgumentError, ValueError):
        pytest.fail(f"{env_var_name} is not a valid database URL.")
    return normalized, parsed


def _url_identity(parsed_url: Any) -> tuple[str, str, int, str]:
    return (
        parsed_url.drivername.lower(),
        (parsed_url.host or "").lower(),
        parsed_url.port or 5432,
        (parsed_url.database or "").lower(),
    )


def _resolve_test_postgres_url() -> str:
    raw = os.getenv("TEST_POSTGRES_URL", "").strip()
    if not raw:
        pytest.skip("TEST_POSTGRES_URL is not set; skipping PostgreSQL 16 integration tests.")

    normalized, parsed = _safe_parse_url(raw, env_var_name="TEST_POSTGRES_URL")
    if not parsed.drivername.startswith("postgresql"):
        pytest.fail("TEST_POSTGRES_URL must point to a PostgreSQL database.")

    db_name = (parsed.database or "").lower()
    if not _is_explicit_test_db_name(db_name):
        pytest.fail(
            "Refusing to run destructive PostgreSQL integration tests unless the "
            "database name is 'test', starts with 'test_', or ends with '_test'."
        )

    raw_app_db_url = os.getenv("DATABASE_URL", "").strip()
    if raw_app_db_url:
        app_normalized, app_parsed = _safe_parse_url(raw_app_db_url, env_var_name="DATABASE_URL")
        if app_normalized == normalized or _url_identity(app_parsed) == _url_identity(parsed):
            pytest.fail(
                "Refusing to run destructive PostgreSQL integration tests because "
                "TEST_POSTGRES_URL matches configured DATABASE_URL."
            )
    return normalized


def _make_pg_settings(db_url: str, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "app_env": "test",
        "log_level": "INFO",
        "database_url": db_url,
        "data_source_mode": "synthetic",
        "random_seed": DEFAULT_SEED,
        "seed_version": DEFAULT_SEED_VERSION,
        "dataset_as_of": DEFAULT_AS_OF,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _run_alembic(db_url: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["APP_ENV"] = "test"
    env["DATABASE_URL"] = db_url
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ALEMBIC_INI), *args],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=_SUBPROCESS_TIMEOUT_SECONDS,
    )


def _run_seed_cli(db_url: str, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["APP_ENV"] = "test"
    env["LOG_LEVEL"] = "INFO"
    env["DATA_SOURCE_MODE"] = "synthetic"
    env["RANDOM_SEED"] = str(DEFAULT_SEED)
    env["SEED_VERSION"] = DEFAULT_SEED_VERSION
    env["DATASET_AS_OF"] = "2026-12-30T00:00:00Z"
    env["DATABASE_URL"] = db_url
    return subprocess.run(
        [sys.executable, "-m", "app.db.seed", *args],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=_SUBPROCESS_TIMEOUT_SECONDS,
    )


def _reset_schema(db_url: str) -> None:
    down = _run_alembic(db_url, "downgrade", "base")
    assert down.returncode == 0, f"alembic downgrade failed: {down.stderr}"
    up = _run_alembic(db_url, "upgrade", "head")
    assert up.returncode == 0, f"alembic upgrade failed: {up.stderr}"


def _table_counts(engine: Engine) -> dict[str, int]:
    with Session(engine) as session:
        return {
            name: int(session.scalar(select(func.count()).select_from(model)) or 0)
            for name, model in _TABLE_MODELS
        }


def _canonicalize_value(value: Any) -> dict[str, Any]:
    """Serialize column values with explicit type tags for strict digest comparison."""
    if value is None:
        return {"t": "null", "v": None}
    if isinstance(value, bool):
        return {"t": "bool", "v": value}
    if isinstance(value, int):
        return {"t": "int", "v": value}
    if isinstance(value, float):
        return {"t": "float", "v": repr(value)}
    if isinstance(value, Decimal):
        return {"t": "decimal", "v": str(value)}
    if isinstance(value, UUID):
        return {"t": "uuid", "v": str(value)}
    if isinstance(value, datetime):
        normalized = value.astimezone(timezone.utc) if value.tzinfo else value
        return {"t": "datetime", "v": normalized.isoformat()}
    if isinstance(value, date):
        return {"t": "date", "v": value.isoformat()}
    if isinstance(value, str):
        return {"t": "str", "v": value}
    if isinstance(value, dict):
        return {
            "t": "dict",
            "v": {
                str(k): _canonicalize_value(v)
                for k, v in sorted(value.items(), key=lambda item: str(item[0]))
            },
        }
    if isinstance(value, (list, tuple)):
        return {
            "t": type(value).__name__,
            "v": [_canonicalize_value(v) for v in value],
        }
    raise TypeError(f"Unsupported column value type in canonical digest: {type(value).__name__}")


def _compute_canonical_table_digests(engine: Engine) -> tuple[dict[str, int], dict[str, str]]:
    counts: dict[str, int] = {}
    digests: dict[str, str] = {}
    with engine.connect() as connection:
        for name, model in _TABLE_MODELS:
            table = model.__table__
            cols = [table.c[col.name] for col in table.columns]
            rows = connection.execute(select(*cols).order_by(table.c.id)).mappings().all()
            hasher = hashlib.sha256()
            for row in rows:
                encoded = json.dumps(
                    {
                        col.name: _canonicalize_value(row[col.name])
                        for col in table.columns
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
                hasher.update(encoded)
                hasher.update(b"\n")
            counts[name] = len(rows)
            digests[name] = hasher.hexdigest()
    return counts, digests


@pytest.fixture(scope="module")
def pg_url() -> str:
    return _resolve_test_postgres_url()


@pytest.fixture(scope="module")
def pg_engine(pg_url: str):
    settings = _make_pg_settings(pg_url)
    engine = create_engine_from_settings(settings)
    try:
        with engine.connect() as conn:
            version_num = conn.execute(text("SHOW server_version_num")).scalar_one()
            assert int(version_num) >= 160000, f"Expected PostgreSQL 16+, got {version_num}"
        yield engine
    finally:
        try:
            _reset_schema(pg_url)
        except Exception as cleanup_exc:
            logger.warning(
                "PostgreSQL integration teardown reset failed error_type=%s",
                type(cleanup_exc).__name__,
            )
        dispose_engine(engine)


def test_alembic_upgrade_downgrade_upgrade_round_trip(pg_url: str, pg_engine: Engine) -> None:
    expected_head = ScriptDirectory.from_config(Config(str(ALEMBIC_INI))).get_current_head()
    assert expected_head is not None

    up_first = _run_alembic(pg_url, "upgrade", "head")
    assert up_first.returncode == 0, up_first.stderr
    with pg_engine.connect() as conn:
        assert set(REQUIRED_TABLES) <= set(inspect(conn).get_table_names())
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == expected_head

    down = _run_alembic(pg_url, "downgrade", "base")
    assert down.returncode == 0, down.stderr
    with pg_engine.connect() as conn:
        remaining = set(inspect(conn).get_table_names())
        assert not (set(REQUIRED_TABLES) & remaining)

    up_second = _run_alembic(pg_url, "upgrade", "head")
    assert up_second.returncode == 0, up_second.stderr
    with pg_engine.connect() as conn:
        assert set(REQUIRED_TABLES) <= set(inspect(conn).get_table_names())
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == expected_head


def test_seed_cli_double_run_idempotency_and_conflict_refusal(
    pg_url: str,
    pg_engine: Engine,
) -> None:
    _reset_schema(pg_url)
    password = make_url(pg_url).password or ""

    # Dry-run produces pure JSON on stdout, logs on stderr, and writes zero rows.
    dry = _run_seed_cli(pg_url, "--dry-run")
    assert dry.returncode == 0, dry.stderr
    dry_payload = json.loads(dry.stdout)
    assert dry_payload["dry_run"] is True
    assert dry_payload["dialect"] == "postgresql"
    assert dry_payload["advisory_lock_acquired"] is True
    assert dry_payload["totals"]["inserted"] == dry_payload["totals"]["generated"]
    assert dry_payload["totals"]["skipped"] == 0
    assert "Seed completed" in dry.stderr
    assert all(count == 0 for count in _table_counts(pg_engine).values())

    # First live seed.
    run1 = _run_seed_cli(pg_url)
    assert run1.returncode == 0, run1.stderr
    payload1 = json.loads(run1.stdout)
    total = payload1["totals"]["generated"]
    assert payload1["dry_run"] is False
    assert payload1["advisory_lock_acquired"] is True
    assert payload1["totals"] == {"generated": total, "inserted": total, "skipped": 0}
    counts_after_1 = _table_counts(pg_engine)
    assert sum(counts_after_1.values()) == total

    with pg_engine.connect() as conn:
        updated_at_before = list(
            conn.execute(text("SELECT id, updated_at FROM brands ORDER BY id")).all()
        )

    # Second identical live seed: 0 inserted, all skipped, timestamps unchanged.
    run2 = _run_seed_cli(pg_url)
    assert run2.returncode == 0, run2.stderr
    payload2 = json.loads(run2.stdout)
    assert payload2["totals"] == {"generated": total, "inserted": 0, "skipped": total}
    assert _table_counts(pg_engine) == counts_after_1

    with pg_engine.connect() as conn:
        updated_at_after = list(
            conn.execute(text("SELECT id, updated_at FROM brands ORDER BY id")).all()
        )
    assert updated_at_before == updated_at_after

    # Conflicting random seed refused without modifying data.
    conflict_seed = _run_seed_cli(pg_url, "--seed", "99")
    assert conflict_seed.returncode == 2
    assert "truncated at 25" in conflict_seed.stderr
    assert _table_counts(pg_engine) == counts_after_1

    # Conflicting seed version refused without modifying data.
    conflict_ver = _run_seed_cli(pg_url, "--seed-version", "v1.1.0")
    assert conflict_ver.returncode == 2
    assert _table_counts(pg_engine) == counts_after_1

    if password:
        combined = "".join(
            proc.stdout + proc.stderr
            for proc in (dry, run1, run2, conflict_seed, conflict_ver)
        )
        assert password not in combined


def test_concurrent_seed_execution_and_advisory_lock_serialization(
    pg_url: str,
    pg_engine: Engine,
) -> None:
    settings = _make_pg_settings(pg_url)

    # 1. Explicit blocking proof: second seed waits on pg_advisory_xact_lock until released.
    _reset_schema(pg_url)
    lock_held = threading.Event()
    release_lock = threading.Event()
    seed_finished = threading.Event()
    expected_classid = (SEED_ADVISORY_LOCK_KEY >> 32) & 0xFFFFFFFF
    expected_objid = SEED_ADVISORY_LOCK_KEY & 0xFFFFFFFF

    def _hold_lock() -> None:
        holder_engine = create_engine_from_settings(settings)
        try:
            with holder_engine.connect() as conn:
                txn = conn.begin()
                conn.execute(
                    text("SELECT pg_advisory_xact_lock(:lock_key)"),
                    {"lock_key": SEED_ADVISORY_LOCK_KEY},
                )
                lock_held.set()
                release_lock.wait(timeout=_ADVISORY_LOCK_HOLDER_TIMEOUT_SECONDS)
                txn.rollback()
        finally:
            dispose_engine(holder_engine)

    def _run_blocked_seed():
        try:
            return seed_database(settings=settings, require_postgresql=True)
        finally:
            seed_finished.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        holder_future = pool.submit(_hold_lock)
        seed_future = None
        try:
            assert lock_held.wait(timeout=10.0), "Lock holder failed to acquire advisory lock."

            seed_future = pool.submit(_run_blocked_seed)
            saw_waiter = False
            deadline = time.monotonic() + _ADVISORY_LOCK_WAITER_TIMEOUT_SECONDS
            while time.monotonic() < deadline:
                with pg_engine.connect() as conn:
                    waiters = int(
                        conn.execute(
                            text(
                                "SELECT count(*) FROM pg_locks "
                                "WHERE locktype = 'advisory' "
                                "AND NOT granted "
                                "AND database = (SELECT oid FROM pg_database WHERE datname = current_database()) "
                                "AND classid::bigint = :classid "
                                "AND objid::bigint = :objid "
                                "AND objsubid = 1"
                            ),
                            {"classid": expected_classid, "objid": expected_objid},
                        ).scalar_one()
                    )
                if waiters >= 1:
                    saw_waiter = True
                    break
                time.sleep(0.05)

            assert saw_waiter is True, "Expected concurrent seed to wait on SEED_ADVISORY_LOCK_KEY."
            assert not seed_finished.is_set(), "Seed completed while advisory lock was still held."
        finally:
            release_lock.set()

        holder_future.result(timeout=10.0)
        assert seed_future is not None
        blocked_report = seed_future.result(timeout=35.0)

    assert blocked_report.advisory_lock_acquired is True
    assert blocked_report.total_inserted == blocked_report.total_generated
    assert blocked_report.total_skipped == 0

    # 2. Simultaneous race of two seed_database() calls on an empty DB.
    _reset_schema(pg_url)
    barrier = threading.Barrier(2)

    def _race_seed():
        barrier.wait(timeout=10.0)
        return seed_database(settings=settings, require_postgresql=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_race_seed)
        f2 = pool.submit(_race_seed)
        r1 = f1.result(timeout=60.0)
        r2 = f2.result(timeout=60.0)

    assert r1.advisory_lock_acquired is True
    assert r2.advisory_lock_acquired is True
    total = r1.total_generated
    assert r1.total_generated == r2.total_generated
    assert sorted([r1.total_inserted, r2.total_inserted]) == [0, total]
    assert sorted([r1.total_skipped, r2.total_skipped]) == [0, total]
    assert sum(_table_counts(pg_engine).values()) == total


def test_jsonb_none_storage_behavior(pg_url: str, pg_engine: Engine) -> None:
    _reset_schema(pg_url)
    settings = _make_pg_settings(pg_url)
    dataset = generate_synthetic_dataset(settings=settings)
    expected_none_count = sum(
        1 for snapshot in dataset.creator_metric_snapshots if snapshot.audience_summary is None
    )
    assert expected_none_count > 0

    seed_database(settings=settings, dataset=dataset, require_postgresql=True)

    with pg_engine.connect() as conn:
        col_type = conn.execute(
            text(
                "SELECT pg_typeof(audience_summary)::text "
                "FROM creator_metric_snapshots LIMIT 1"
            )
        ).scalar_one()
        assert col_type == "jsonb"

        sql_null_count = int(
            conn.execute(
                text(
                    "SELECT count(*) FROM creator_metric_snapshots "
                    "WHERE audience_summary IS NULL"
                )
            ).scalar_one()
        )
        json_null_count = int(
            conn.execute(
                text(
                    "SELECT count(*) FROM creator_metric_snapshots "
                    "WHERE audience_summary = 'null'::jsonb"
                )
            ).scalar_one()
        )

    # Current M2.1 ORM uses JSON().with_variant(JSONB(), "postgresql") with default
    # none_as_null=False, so Python None is persisted as JSON literal 'null' (not SQL NULL).
    assert sql_null_count == 0
    assert json_null_count == expected_none_count

    with Session(pg_engine) as session:
        orm_none_count = int(
            sum(
                1
                for val in session.scalars(select(CreatorMetricSnapshot.audience_summary))
                if val is None
            )
        )
    assert orm_none_count == expected_none_count


def test_reproducibility_across_fresh_database_rebuild(
    pg_url: str,
    pg_engine: Engine,
) -> None:
    _reset_schema(pg_url)
    run_a = _run_seed_cli(pg_url)
    assert run_a.returncode == 0, run_a.stderr
    counts_a, digests_a = _compute_canonical_table_digests(pg_engine)

    # Completely rebuild the disposable database schema and re-seed from scratch.
    _reset_schema(pg_url)
    assert all(count == 0 for count in _table_counts(pg_engine).values())
    run_b = _run_seed_cli(pg_url)
    assert run_b.returncode == 0, run_b.stderr
    counts_b, digests_b = _compute_canonical_table_digests(pg_engine)

    assert counts_a == counts_b
    assert digests_a == digests_b


def test_campaign_delete_concurrent_participation_safety(
    pg_url: str,
    pg_engine: Engine,
) -> None:
    """Verify delete_campaign's FOR UPDATE lock prevents cascade-deleting a concurrent participation."""
    from datetime import date
    from decimal import Decimal
    from app.api.v1.campaigns import delete_campaign
    from app.core.errors import ConflictError

    _reset_schema(pg_url)
    settings = _make_pg_settings(pg_url)
    lock_acquired = threading.Event()
    release_holder = threading.Event()
    delete_finished = threading.Event()

    with Session(pg_engine) as session:
        brand = Brand(
            name="Race Brand",
            slug="race-brand",
            industry="beauty",
            primary_region="US",
            brand_safety_tier="standard",
            currency="USD",
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        creator = Creator(
            external_key="crt-race",
            display_name="Race Creator",
            primary_category="beauty",
            country_code="US",
            primary_language="en",
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add_all([brand, creator])
        session.flush()
        profile = CreatorPlatformProfile(
            creator_id=creator.id,
            platform="instagram",
            handle="race_creator",
            niche="beauty",
            tier="micro",
            estimated_fee_usd=Decimal("1000.00"),
            currency="USD",
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        campaign = Campaign(
            brand_id=brand.id,
            external_key="cmp-race-001",
            name="Race Campaign",
            objective="awareness",
            status="draft",
            target_category="beauty",
            target_region="US",
            budget_usd=Decimal("5000.00"),
            risk_ceiling=Decimal("0.3500"),
            currency="USD",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 15),
            is_synthetic=False,
            data_source="manual",
            seed_version=None,
        )
        session.add_all([profile, campaign])
        session.commit()
        campaign_id = campaign.id
        creator_id = creator.id
        profile_id = profile.id

    def _insert_and_hold() -> None:
        holder_engine = create_engine_from_settings(settings)
        try:
            with Session(holder_engine) as holder_session:
                holder_session.add(
                    CampaignParticipation(
                        campaign_id=campaign_id,
                        creator_id=creator_id,
                        profile_id=profile_id,
                        baseline_snapshot_id=None,
                        status="shortlisted",
                        agreed_fee_usd=Decimal("1000.00"),
                        deliverables_count=1,
                        content_format="reel",
                        is_exclusive=False,
                        currency="USD",
                        is_synthetic=False,
                        data_source="manual",
                        seed_version=None,
                    )
                )
                holder_session.flush()
                lock_acquired.set()
                release_holder.wait(timeout=15.0)
                holder_session.commit()
        finally:
            dispose_engine(holder_engine)

    def _attempt_delete() -> Exception | None:
        deleter_engine = create_engine_from_settings(settings)
        try:
            with Session(deleter_engine) as deleter_session:
                try:
                    delete_campaign(campaign_id=campaign_id, db=deleter_session)
                    return None
                except ConflictError as exc:
                    return exc
        finally:
            delete_finished.set()
            dispose_engine(deleter_engine)

    with ThreadPoolExecutor(max_workers=2) as pool:
        holder_future = pool.submit(_insert_and_hold)
        delete_future = None
        try:
            assert lock_acquired.wait(timeout=10.0)
            delete_future = pool.submit(_attempt_delete)
            # Wait briefly to confirm delete_campaign is blocked on the row lock.
            saw_blocked = not delete_finished.wait(timeout=0.5)
            assert saw_blocked is True, "delete_campaign should block behind concurrent participation insert."
        finally:
            release_holder.set()

        holder_future.result(timeout=10.0)
        assert delete_future is not None
        result_exc = delete_future.result(timeout=20.0)

    assert isinstance(result_exc, ConflictError)
    with Session(pg_engine) as session:
        assert session.get(Campaign, campaign_id) is not None
        part_count = int(
            session.scalar(
                select(func.count())
                .select_from(CampaignParticipation)
                .where(CampaignParticipation.campaign_id == campaign_id)
            )
            or 0
        )
        assert part_count == 1
