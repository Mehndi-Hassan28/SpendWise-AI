"""Idempotent transactional loader for the M2.4 synthetic dataset (M2.5).

Key safety guarantees:
- Refuses production mode (``APP_ENV=production``) and non-synthetic modes.
- Verifies all seven MVP tables already exist (never calls ``create_all``).
- Acquires a transaction-scoped PostgreSQL advisory lock when running on PostgreSQL.
- Runs a full UUID + natural-key provenance conflict preflight before inserting any row.
- Inserts in strict FK dependency order using multi-row ``ON CONFLICT DO NOTHING``.
- Never overwrites existing records and provides no destructive reset/truncate path.
- Never logs database credentials, connection URLs, or bound SQL parameters.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import logging
from typing import Any

from sqlalchemy import Engine, Table, inspect, select, text, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings, get_settings, normalize_database_url
from app.db.models import (
    Brand,
    Campaign,
    CampaignParticipation,
    CampaignResult,
    Creator,
    CreatorMetricSnapshot,
    CreatorPlatformProfile,
)
from app.db.seed.generator import SyntheticDataset, generate_synthetic_dataset
from app.db.session import (
    DatabaseConfigurationError,
    create_engine_from_settings,
    dispose_engine,
)

logger = logging.getLogger(__name__)

DEFAULT_BATCH_SIZE = 500
MAX_REPORTED_CONFLICTS = 25
POSTGRES_MAX_BIND_PARAMS = 65_535
SEED_LOCK_TIMEOUT_MS = 30_000

# Deterministic signed 64-bit key for PostgreSQL pg_advisory_xact_lock.
SEED_ADVISORY_LOCK_KEY = int.from_bytes(
    hashlib.blake2b(b"spendwise-ai:seed:m2.5", digest_size=8).digest(),
    byteorder="big",
    signed=True,
)


class SeedError(RuntimeError):
    """Base error raised by the M2.5 seed loader."""


class SeedGuardError(SeedError):
    """Raised when runtime safety guards refuse to run the seed."""


class SeedConflictError(SeedError):
    """Raised when existing database rows conflict with generated UUIDs/keys/provenance."""

    def __init__(
        self,
        conflicts: Sequence[SeedConflict],
        message: str | None = None,
        *,
        truncated: bool = False,
    ) -> None:
        self.conflicts: tuple[SeedConflict, ...] = tuple(conflicts)
        self.truncated: bool = truncated
        if message is None:
            summary = "; ".join(
                f"{item.table}[{item.constraint}] {item.key}: {item.reason}"
                for item in self.conflicts[:5]
            )
            extra = len(self.conflicts) - 5
            if truncated and extra > 0:
                suffix = f" (+at least {extra} more; truncated at {len(self.conflicts)})"
            elif truncated:
                suffix = f" (truncated at {len(self.conflicts)})"
            elif extra > 0:
                suffix = f" (+{extra} more)"
            else:
                suffix = ""
            message = f"Seed aborted due to conflicting existing records: {summary}{suffix}"
        super().__init__(message)


@dataclass(frozen=True)
class SeedConflict:
    """Non-sensitive description of a single conflicting existing row."""

    table: str
    constraint: str
    key: str
    reason: str


@dataclass(frozen=True)
class TableSeedReport:
    """Per-table row accounting for a seed run (or dry-run projection)."""

    table: str
    generated: int
    inserted: int
    skipped: int


@dataclass(frozen=True)
class SeedRunReport:
    """Structured non-sensitive summary returned by ``seed_database``."""

    dry_run: bool
    dialect: str
    data_source_mode: str
    random_seed: int
    seed_version: str
    dataset_as_of: datetime
    advisory_lock_acquired: bool
    tables: tuple[TableSeedReport, ...]

    @property
    def total_generated(self) -> int:
        return sum(item.generated for item in self.tables)

    @property
    def total_inserted(self) -> int:
        return sum(item.inserted for item in self.tables)

    @property
    def total_skipped(self) -> int:
        return sum(item.skipped for item in self.tables)

    def to_summary_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable, credential-free execution summary."""
        return {
            "dry_run": self.dry_run,
            "dialect": self.dialect,
            "data_source_mode": self.data_source_mode,
            "random_seed": self.random_seed,
            "seed_version": self.seed_version,
            "dataset_as_of": self.dataset_as_of.isoformat(),
            "advisory_lock_acquired": self.advisory_lock_acquired,
            "totals": {
                "generated": self.total_generated,
                "inserted": self.total_inserted,
                "skipped": self.total_skipped,
            },
            "tables": [
                {
                    "table": item.table,
                    "generated": item.generated,
                    "inserted": item.inserted,
                    "skipped": item.skipped,
                }
                for item in self.tables
            ],
        }


@dataclass(frozen=True)
class _TableSpec:
    name: str
    model: type[Any]
    dataset_attr: str
    natural_key_cols: tuple[str, ...]
    natural_constraint: str
    consistency_cols: tuple[str, ...] = ()


# Strict foreign-key dependency order (including composite FKs on campaign_participations).
_TABLE_SPECS: tuple[_TableSpec, ...] = (
    _TableSpec(
        name="brands",
        model=Brand,
        dataset_attr="brands",
        natural_key_cols=("slug",),
        natural_constraint="uq_brands_slug",
    ),
    _TableSpec(
        name="creators",
        model=Creator,
        dataset_attr="creators",
        natural_key_cols=("external_key",),
        natural_constraint="uq_creators_external_key",
    ),
    _TableSpec(
        name="creator_platform_profiles",
        model=CreatorPlatformProfile,
        dataset_attr="creator_platform_profiles",
        natural_key_cols=("platform", "handle"),
        natural_constraint="uq_creator_platform_profiles_platform_handle",
        consistency_cols=("creator_id",),
    ),
    _TableSpec(
        name="campaigns",
        model=Campaign,
        dataset_attr="campaigns",
        natural_key_cols=("external_key",),
        natural_constraint="uq_campaigns_external_key",
        consistency_cols=("brand_id",),
    ),
    _TableSpec(
        name="creator_metric_snapshots",
        model=CreatorMetricSnapshot,
        dataset_attr="creator_metric_snapshots",
        natural_key_cols=("profile_id", "captured_at"),
        natural_constraint="uq_creator_metric_snapshots_profile_captured_at",
    ),
    _TableSpec(
        name="campaign_participations",
        model=CampaignParticipation,
        dataset_attr="campaign_participations",
        natural_key_cols=("campaign_id", "creator_id"),
        natural_constraint="uq_campaign_participations_campaign_creator",
        consistency_cols=("profile_id", "baseline_snapshot_id"),
    ),
    _TableSpec(
        name="campaign_results",
        model=CampaignResult,
        dataset_attr="campaign_results",
        natural_key_cols=("participation_id", "measurement_window"),
        natural_constraint="uq_campaign_results_participation_window",
    ),
)

REQUIRED_TABLES: tuple[str, ...] = tuple(spec.name for spec in _TABLE_SPECS)
_MAX_TABLE_COLUMNS: int = max(len(spec.model.__table__.columns) for spec in _TABLE_SPECS)
MAX_BATCH_SIZE: int = POSTGRES_MAX_BIND_PARAMS // _MAX_TABLE_COLUMNS


def validate_seed_settings(settings: Settings) -> None:
    """Enforce environment and provenance safety guards before touching any database."""
    if settings.is_production:
        raise SeedGuardError(
            "Refusing to run synthetic seed when APP_ENV is 'production'."
        )
    if settings.data_source_mode != "synthetic":
        raise SeedGuardError(
            "Refusing to run synthetic seed when DATA_SOURCE_MODE is "
            f"{settings.data_source_mode!r}; expected 'synthetic'."
        )


def _validate_postgresql_url(settings: Settings) -> None:
    """Ensure ``settings.database_url`` is configured and points to PostgreSQL."""
    normalized_url = normalize_database_url(settings.database_url.get_secret_value())
    if not normalized_url:
        raise SeedGuardError("Database connection is not configured.")
    scheme_sep = normalized_url.find("://")
    scheme = normalized_url[:scheme_sep].lower() if scheme_sep != -1 else ""
    if not scheme.startswith("postgresql"):
        raise SeedGuardError(
            "Seed CLI only supports PostgreSQL connections; refusing non-PostgreSQL DATABASE_URL."
        )


def _validate_dialect(dialect_name: str, *, require_postgresql: bool) -> None:
    if require_postgresql and dialect_name != "postgresql":
        raise SeedGuardError(
            f"Seed CLI requires PostgreSQL dialect (got {dialect_name!r})."
        )
    if dialect_name not in ("postgresql", "sqlite"):
        raise SeedGuardError(
            f"Unsupported database dialect {dialect_name!r}; expected 'postgresql' or 'sqlite'."
        )


def _verify_required_tables(connection: Connection) -> None:
    """Fail fast if any required MVP table is missing (never auto-create schema)."""
    existing_tables = set(inspect(connection).get_table_names())
    missing = [name for name in REQUIRED_TABLES if name not in existing_tables]
    if missing:
        raise SeedGuardError(
            "Missing required database tables "
            f"({', '.join(missing)}). Run 'alembic upgrade head' before seeding."
        )


def _acquire_advisory_lock(connection: Connection) -> bool:
    """Acquire a transaction-scoped advisory lock on PostgreSQL with bounded timeout."""
    if connection.dialect.name != "postgresql":
        return False
    connection.execute(text(f"SET LOCAL lock_timeout = '{SEED_LOCK_TIMEOUT_MS}ms'"))
    connection.execute(
        text("SELECT pg_advisory_xact_lock(:lock_key)"),
        {"lock_key": SEED_ADVISORY_LOCK_KEY},
    )
    return True


def _chunked(items: Sequence[Any], batch_size: int) -> Iterator[Sequence[Any]]:
    for idx in range(0, len(items), batch_size):
        yield items[idx : idx + batch_size]


def _row_to_dict(table: Table, instance: Any) -> dict[str, Any]:
    return {column.name: getattr(instance, column.name) for column in table.columns}


def _normalize_key_value(value: Any) -> Any:
    """Normalize datetimes to UTC so SQLite tz-naive round-trips match UTC keys."""
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    return value


def _extract_natural_key(row: dict[str, Any], key_cols: tuple[str, ...]) -> tuple[Any, ...]:
    return tuple(_normalize_key_value(row[col]) for col in key_cols)


def _format_key(key_cols: tuple[str, ...], key_values: tuple[Any, ...]) -> str:
    parts = []
    for col, value in zip(key_cols, key_values):
        rendered = value.isoformat() if isinstance(value, datetime) else str(value)
        parts.append(f"{col}={rendered}")
    return ", ".join(parts)


def _check_provenance_reason(
    *,
    is_synthetic: bool,
    data_source: str,
    existing_seed_version: str | None,
    expected_seed_version: str,
) -> str | None:
    if not is_synthetic or data_source != "synthetic":
        return f"existing row has non-synthetic provenance (data_source={data_source!r})"
    if existing_seed_version != expected_seed_version:
        return (
            f"seed_version mismatch (existing={existing_seed_version!r}, "
            f"expected={expected_seed_version!r})"
        )
    return None


def _check_consistency_reason(
    existing: Any,
    expected: dict[str, Any],
    consistency_cols: tuple[str, ...],
) -> str | None:
    for col in consistency_cols:
        if existing[col] != expected[col]:
            return f"existing row has mismatched foreign-key reference {col}"
    return None


def _preflight_table_conflicts(
    connection: Connection,
    spec: _TableSpec,
    rows: Sequence[dict[str, Any]],
    *,
    expected_seed_version: str,
    batch_size: int,
    max_conflicts: int,
) -> tuple[list[SeedConflict], int, bool]:
    """Inspect existing rows matching generated IDs or natural keys.

    Stops scanning immediately once ``max_conflicts`` is reached.
    Returns ``(conflicts, existing_matching_id_count, truncated)``.
    """
    table: Table = spec.model.__table__
    key_cols = spec.natural_key_cols
    extra_cols = tuple(col for col in spec.consistency_cols if col not in key_cols)
    select_cols = [
        table.c.id,
        table.c.is_synthetic,
        table.c.data_source,
        table.c.seed_version,
        *(table.c[col] for col in key_cols),
        *(table.c[col] for col in extra_cols),
    ]

    expected_by_id = {row["id"]: row for row in rows}
    expected_by_key = {_extract_natural_key(row, key_cols): row for row in rows}

    conflicts: list[SeedConflict] = []
    matched_ids: set[Any] = set()
    truncated = False

    def _record(constraint: str, key_str: str, reason: str) -> bool:
        nonlocal truncated
        if len(conflicts) >= max_conflicts:
            truncated = True
            return False
        conflicts.append(
            SeedConflict(
                table=spec.name,
                constraint=constraint,
                key=key_str,
                reason=reason,
            )
        )
        return True

    # 1. Check existing rows matching generated UUID primary keys.
    all_ids = list(expected_by_id.keys())
    for id_chunk in _chunked(all_ids, batch_size):
        if truncated:
            break
        stmt = select(*select_cols).where(table.c.id.in_(id_chunk))
        for existing in connection.execute(stmt).mappings():
            existing_id = existing["id"]
            expected = expected_by_id[existing_id]
            matched_ids.add(existing_id)

            expected_key = _extract_natural_key(expected, key_cols)
            existing_key = tuple(_normalize_key_value(existing[col]) for col in key_cols)
            if existing_key != expected_key:
                if not _record(
                    f"pk_{spec.name}",
                    f"id={existing_id}",
                    "existing primary key maps to a different natural key",
                ):
                    break
                continue

            prov_reason = _check_provenance_reason(
                is_synthetic=bool(existing["is_synthetic"]),
                data_source=str(existing["data_source"]),
                existing_seed_version=existing["seed_version"],
                expected_seed_version=expected_seed_version,
            )
            if prov_reason is not None:
                if not _record(f"pk_{spec.name}", f"id={existing_id}", prov_reason):
                    break
                continue

            fk_reason = _check_consistency_reason(existing, expected, spec.consistency_cols)
            if fk_reason is not None:
                if not _record(f"pk_{spec.name}", f"id={existing_id}", fk_reason):
                    break

    # 2. Check existing rows matching generated natural UNIQUE keys.
    if not truncated:
        all_keys = list(expected_by_key.keys())
        for key_chunk in _chunked(all_keys, batch_size):
            if truncated:
                break
            if len(key_cols) == 1:
                col = table.c[key_cols[0]]
                stmt = select(*select_cols).where(col.in_([k[0] for k in key_chunk]))
            else:
                key_expr = tuple_(*(table.c[col] for col in key_cols))
                stmt = select(*select_cols).where(key_expr.in_(key_chunk))

            for existing in connection.execute(stmt).mappings():
                existing_key = tuple(_normalize_key_value(existing[col]) for col in key_cols)
                expected = expected_by_key[existing_key]
                key_str = _format_key(key_cols, existing_key)

                if existing["id"] != expected["id"]:
                    if not _record(
                        spec.natural_constraint,
                        key_str,
                        "existing row has a different UUID for the same natural key "
                        "(possible random_seed or seed_version mismatch)",
                    ):
                        break
                    continue

                if existing["id"] in matched_ids:
                    # Already validated in pass 1 (exact ID + natural key + FK consistency).
                    continue

                prov_reason = _check_provenance_reason(
                    is_synthetic=bool(existing["is_synthetic"]),
                    data_source=str(existing["data_source"]),
                    existing_seed_version=existing["seed_version"],
                    expected_seed_version=expected_seed_version,
                )
                if prov_reason is not None:
                    if not _record(spec.natural_constraint, key_str, prov_reason):
                        break
                    continue

                fk_reason = _check_consistency_reason(existing, expected, spec.consistency_cols)
                if fk_reason is not None:
                    if not _record(spec.natural_constraint, key_str, fk_reason):
                        break

    return conflicts, len(matched_ids), truncated


def _insert_rows_idempotent(
    connection: Connection,
    table: Table,
    rows: Sequence[dict[str, Any]],
    *,
    batch_size: int,
) -> tuple[int, int]:
    """Insert rows in multi-row chunks using ``ON CONFLICT DO NOTHING``.

    Returns ``(inserted_count, skipped_count)``.
    """
    if not rows:
        return 0, 0

    dialect_name = connection.dialect.name
    insert_fn = pg_insert if dialect_name == "postgresql" else sqlite_insert

    inserted = 0
    for chunk in _chunked(rows, batch_size):
        stmt = (
            insert_fn(table)
            .values(list(chunk))
            .on_conflict_do_nothing()
            .returning(table.c.id)
        )
        inserted_ids = connection.execute(stmt).scalars().all()
        inserted += len(inserted_ids)

    skipped = len(rows) - inserted
    return inserted, skipped


def _prepare_dataset_rows(dataset: SyntheticDataset) -> list[tuple[_TableSpec, list[dict[str, Any]]]]:
    prepared: list[tuple[_TableSpec, list[dict[str, Any]]]] = []
    for spec in _TABLE_SPECS:
        table: Table = spec.model.__table__
        instances: Iterable[Any] = getattr(dataset, spec.dataset_attr)
        prepared.append((spec, [_row_to_dict(table, obj) for obj in instances]))
    return prepared


def seed_database(
    *,
    settings: Settings | None = None,
    engine: Engine | None = None,
    dataset: SyntheticDataset | None = None,
    dry_run: bool = False,
    require_postgresql: bool = False,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> SeedRunReport:
    """Safely and idempotently seed the seven M2.1 MVP tables inside one transaction.

    Parameters
    ----------
    settings:
        Application settings providing guards and default generator parameters.
        Defaults to ``get_settings()``.
    engine:
        Optional caller-owned SQLAlchemy ``Engine`` (for tests). When omitted, a
        temporary caller-owned engine is created via ``create_engine_from_settings``
        and always disposed before returning.
    dataset:
        Optional pre-generated ``SyntheticDataset`` (primarily for unit tests).
        When omitted, ``generate_synthetic_dataset(settings=cfg)`` is called.
    dry_run:
        When True, executes all guards, schema verification, advisory lock, and
        conflict preflight checks, returning projected insert/skip counts without
        executing any ``INSERT`` statements.
    require_postgresql:
        When True (used by the CLI), refuses any non-PostgreSQL database URL or engine.
    batch_size:
        Number of rows per multi-row ``INSERT`` / preflight ``IN`` chunk.
    """
    if batch_size < 1 or batch_size > MAX_BATCH_SIZE:
        raise ValueError(
            f"batch_size must be between 1 and {MAX_BATCH_SIZE} "
            f"(PostgreSQL {POSTGRES_MAX_BIND_PARAMS} bind-parameter limit)."
        )

    cfg = settings if settings is not None else get_settings()
    validate_seed_settings(cfg)

    owns_engine = engine is None
    target_engine = engine
    if owns_engine:
        if require_postgresql:
            _validate_postgresql_url(cfg)
        try:
            target_engine = create_engine_from_settings(cfg)
        except DatabaseConfigurationError as exc:
            raise SeedGuardError(str(exc)) from exc

    assert target_engine is not None
    try:
        dialect_name = target_engine.dialect.name
        _validate_dialect(dialect_name, require_postgresql=require_postgresql)

        resolved_dataset = (
            dataset if dataset is not None else generate_synthetic_dataset(settings=cfg)
        )
        prepared_tables = _prepare_dataset_rows(resolved_dataset)

        with target_engine.connect() as connection:
            transaction = connection.begin()
            committed = False
            try:
                _verify_required_tables(connection)
                lock_acquired = _acquire_advisory_lock(connection)

                all_conflicts: list[SeedConflict] = []
                conflicts_truncated = False
                existing_counts: dict[str, int] = {}
                for spec, rows in prepared_tables:
                    remaining = MAX_REPORTED_CONFLICTS - len(all_conflicts)
                    if remaining <= 0:
                        conflicts_truncated = True
                        break
                    conflicts, matched_count, truncated = _preflight_table_conflicts(
                        connection,
                        spec,
                        rows,
                        expected_seed_version=resolved_dataset.seed_version,
                        batch_size=batch_size,
                        max_conflicts=remaining,
                    )
                    all_conflicts.extend(conflicts)
                    existing_counts[spec.name] = matched_count
                    if truncated:
                        conflicts_truncated = True
                        break

                if all_conflicts:
                    raise SeedConflictError(all_conflicts, truncated=conflicts_truncated)

                table_reports: list[TableSeedReport] = []
                if dry_run:
                    for spec, rows in prepared_tables:
                        skipped = existing_counts[spec.name]
                        inserted = len(rows) - skipped
                        table_reports.append(
                            TableSeedReport(
                                table=spec.name,
                                generated=len(rows),
                                inserted=inserted,
                                skipped=skipped,
                            )
                        )
                    transaction.rollback()
                else:
                    for spec, rows in prepared_tables:
                        inserted, skipped = _insert_rows_idempotent(
                            connection,
                            spec.model.__table__,
                            rows,
                            batch_size=batch_size,
                        )
                        table_reports.append(
                            TableSeedReport(
                                table=spec.name,
                                generated=len(rows),
                                inserted=inserted,
                                skipped=skipped,
                            )
                        )
                    transaction.commit()
                    committed = True
            except BaseException:
                if not committed and transaction.is_active:
                    try:
                        transaction.rollback()
                    except SQLAlchemyError as rollback_exc:
                        logger.warning(
                            "Seed transaction rollback failed error_type=%s",
                            type(rollback_exc).__name__,
                        )
                raise

        report = SeedRunReport(
            dry_run=dry_run,
            dialect=dialect_name,
            data_source_mode=cfg.data_source_mode,
            random_seed=resolved_dataset.random_seed,
            seed_version=resolved_dataset.seed_version,
            dataset_as_of=resolved_dataset.dataset_as_of,
            advisory_lock_acquired=lock_acquired,
            tables=tuple(table_reports),
        )
        logger.info(
            "Seed completed dry_run=%s dialect=%s seed=%s version=%s generated=%d inserted=%d skipped=%d",
            report.dry_run,
            report.dialect,
            report.random_seed,
            report.seed_version,
            report.total_generated,
            report.total_inserted,
            report.total_skipped,
        )
        return report
    finally:
        if owns_engine:
            dispose_engine(target_engine)
