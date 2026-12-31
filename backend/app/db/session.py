"""Lazy SQLAlchemy 2.x engine, session factory, and connectivity check."""

from __future__ import annotations

import logging
import threading
from typing import Any, Literal

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings, normalize_database_url

logger = logging.getLogger(__name__)

DatabaseCheckStatus = Literal["ok", "unavailable", "not_configured"]

_engine_lock = threading.Lock()
_cached_engine: Engine | None = None
_cached_session_factory: sessionmaker[Session] | None = None


class DatabaseConfigurationError(RuntimeError):
    """Raised when ``DATABASE_URL`` is missing or invalid (never contains credentials)."""


def create_engine_from_settings(settings: Settings) -> Engine:
    """Create a caller-owned SQLAlchemy ``Engine`` without exposing credentials.

    Callers that invoke this directly (or pass ``settings`` to ``get_engine``)
    own the returned engine and are responsible for calling ``engine.dispose()``.
    """
    normalized_url = normalize_database_url(settings.database_url.get_secret_value())
    if not normalized_url:
        raise DatabaseConfigurationError("Database connection is not configured.")

    try:
        parsed_url = make_url(normalized_url)
    except ArgumentError as exc:
        raise DatabaseConfigurationError("Database URL configuration is invalid.") from exc

    kwargs: dict[str, Any] = {
        "echo": settings.db_echo,
        "pool_pre_ping": True,
        "hide_parameters": True,
    }
    if parsed_url.drivername.startswith("postgresql"):
        connect_args: dict[str, Any] = {
            "connect_timeout": settings.db_connect_timeout_seconds
        }
        pg_options: list[str] = []
        if settings.db_statement_timeout_ms > 0:
            pg_options.append(f"-c statement_timeout={settings.db_statement_timeout_ms}")
        if settings.db_lock_timeout_ms > 0:
            pg_options.append(f"-c lock_timeout={settings.db_lock_timeout_ms}")
        if pg_options:
            connect_args["options"] = " ".join(pg_options)
        kwargs.update(
            {
                "pool_size": settings.db_pool_size,
                "max_overflow": settings.db_max_overflow,
                "pool_timeout": settings.db_pool_timeout_seconds,
                "pool_recycle": settings.db_pool_recycle_seconds,
                "connect_args": connect_args,
            }
        )
    elif parsed_url.drivername.startswith("sqlite"):
        # Close each SQLite connection on the same thread that opened it to avoid
        # cross-thread ProgrammingError and leaked ResourceWarning during dispose().
        kwargs["poolclass"] = NullPool

    return create_engine(parsed_url, **kwargs)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a SQLAlchemy 2.x session factory bound to ``engine``."""
    return sessionmaker(
        bind=engine,
        class_=Session,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def _get_or_create_engine_unlocked() -> Engine:
    """Return or initialize the cached engine. Caller MUST hold ``_engine_lock``."""
    global _cached_engine
    if _cached_engine is None:
        _cached_engine = create_engine_from_settings(get_settings())
    return _cached_engine


def _get_or_create_session_factory_unlocked() -> sessionmaker[Session]:
    """Return or initialize the cached session factory. Caller MUST hold ``_engine_lock``."""
    global _cached_session_factory
    if _cached_session_factory is None:
        _cached_session_factory = create_session_factory(_get_or_create_engine_unlocked())
    return _cached_session_factory


def get_engine(settings: Settings | None = None) -> Engine:
    """Return the cached default engine, or a new caller-owned engine for overrides."""
    if settings is not None:
        return create_engine_from_settings(settings)

    with _engine_lock:
        return _get_or_create_engine_unlocked()


def get_session_factory() -> sessionmaker[Session]:
    """Return the lazily initialized session factory bound to the default cached engine."""
    with _engine_lock:
        return _get_or_create_session_factory_unlocked()


def dispose_engine(engine: Engine | None = None) -> None:
    """Dispose a caller-owned engine, or clear and dispose the default cached engine."""
    if engine is not None:
        engine.dispose()
        return

    global _cached_engine, _cached_session_factory
    with _engine_lock:
        if _cached_engine is not None:
            _cached_engine.dispose()
        _cached_engine = None
        _cached_session_factory = None


def check_database_connection(
    *,
    engine: Engine | None = None,
    settings: Settings | None = None,
) -> tuple[bool, DatabaseCheckStatus]:
    """Run a lightweight ``SELECT 1`` probe without leaking credentials or SQL internals."""
    owns_engine = False
    target_engine = engine
    try:
        if target_engine is None:
            if settings is not None:
                target_engine = create_engine_from_settings(settings)
                owns_engine = True
            else:
                target_engine = get_engine()

        with target_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True, "ok"
    except DatabaseConfigurationError:
        logger.warning("Database readiness check skipped: database is not configured.")
        return False, "not_configured"
    except (SQLAlchemyError, OSError) as exc:
        logger.error("Database readiness check failed error_type=%s", type(exc).__name__)
        return False, "unavailable"
    finally:
        if owns_engine and target_engine is not None:
            target_engine.dispose()
