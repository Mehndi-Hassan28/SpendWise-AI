"""Deterministic synthetic dataset generator (M2.4) and idempotent seed CLI (M2.5)."""

from app.db.seed.generator import (
    SPENDWISE_SEED_NAMESPACE,
    SplitName,
    SyntheticDataset,
    deterministic_uuid,
    generate_synthetic_dataset,
)
from app.db.seed.loader import (
    DEFAULT_BATCH_SIZE,
    MAX_BATCH_SIZE,
    MAX_REPORTED_CONFLICTS,
    REQUIRED_TABLES,
    SEED_ADVISORY_LOCK_KEY,
    SEED_LOCK_TIMEOUT_MS,
    SeedConflict,
    SeedConflictError,
    SeedError,
    SeedGuardError,
    SeedRunReport,
    TableSeedReport,
    seed_database,
    validate_seed_settings,
)

__all__ = [
    "DEFAULT_BATCH_SIZE",
    "MAX_BATCH_SIZE",
    "MAX_REPORTED_CONFLICTS",
    "REQUIRED_TABLES",
    "SEED_ADVISORY_LOCK_KEY",
    "SEED_LOCK_TIMEOUT_MS",
    "SPENDWISE_SEED_NAMESPACE",
    "SeedConflict",
    "SeedConflictError",
    "SeedError",
    "SeedGuardError",
    "SeedRunReport",
    "SplitName",
    "SyntheticDataset",
    "TableSeedReport",
    "deterministic_uuid",
    "generate_synthetic_dataset",
    "seed_database",
    "validate_seed_settings",
]
