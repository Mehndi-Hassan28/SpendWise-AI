"""Alembic migration environment using SpendWise-AI application settings and metadata."""

from __future__ import annotations

import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import create_engine, pool

# Ensure `backend/` is importable regardless of current working directory.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import app.db.models  # noqa: F401, E402
from app.core.config import get_settings, normalize_database_url  # noqa: E402
from app.db.base import Base  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Declarative metadata used for Alembic autogeneration (7 MVP tables registered).
target_metadata = Base.metadata


def _get_database_url() -> str:
    """Resolve and normalize DATABASE_URL safely from settings without hardcoded secrets."""
    raw_url = get_settings().database_url.get_secret_value()
    normalized_url = normalize_database_url(raw_url)
    if not normalized_url:
        raise RuntimeError(
            "DATABASE_URL must be configured before running Alembic migrations."
        )
    return normalized_url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode using the configured database URL."""
    context.configure(
        url=_get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode with a non-pooled engine."""
    connectable = create_engine(
        _get_database_url(),
        poolclass=pool.NullPool,
        hide_parameters=True,
    )

    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                compare_server_default=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
