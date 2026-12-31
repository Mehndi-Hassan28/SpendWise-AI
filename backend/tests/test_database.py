"""Unit and regression tests for DB config, lifecycle, concurrency, and Alembic."""

from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings, normalize_database_url
from app.core.errors import ServiceUnavailableError
from app.db.base import NAMING_CONVENTION, Base
from app.db.dependencies import get_db
from app.db.session import (
    DatabaseConfigurationError,
    check_database_connection,
    create_engine_from_settings,
    dispose_engine,
    get_engine,
    get_session_factory,
)


@pytest.fixture
def isolated_sqlite_default_db(monkeypatch: pytest.MonkeyPatch):
    """Configure global settings to use in-memory SQLite and reset caches cleanly."""
    dispose_engine()
    get_settings.cache_clear()
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    try:
        yield
    finally:
        dispose_engine()
        get_settings.cache_clear()


def test_database_url_settings_masking_and_validation() -> None:
    """DATABASE_URL must be masked in repr/safe_summary and validated safely."""
    secret_dsn = "postgresql+psycopg://appuser:super-secret-pw@db:5432/spendwise"
    settings = Settings(_env_file=None, app_env="development", database_url=secret_dsn)

    assert "super-secret-pw" not in repr(settings)
    assert "super-secret-pw" not in str(settings.safe_summary())
    assert settings.safe_summary()["database_configured"] is True

    empty_settings = Settings(_env_file=None, app_env="development")
    assert empty_settings.safe_summary()["database_configured"] is False

    # Unsupported scheme — error must not echo password.
    with pytest.raises(ValidationError) as bad_scheme:
        Settings(_env_file=None, database_url="mysql://user:secret-pw@host/db")
    assert "secret-pw" not in str(bad_scheme.value)

    # Missing host.
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="postgresql+psycopg:///spendwise")

    # Missing database name.
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="postgresql+psycopg://user:pw@db:5432/")

    # Invalid port — must not leak credentials.
    with pytest.raises(ValidationError) as bad_port:
        Settings(_env_file=None, database_url="postgresql+psycopg://user:secret-pw@db:notaport/db")
    assert "secret-pw" not in str(bad_port.value)

    # SQLite forbidden in production.
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", database_url="sqlite:///:memory:")


def test_postgresql_url_normalization_and_percent_encoded_password() -> None:
    """Bare postgresql:// normalizes to Psycopg 3 and preserves percent-encoded passwords."""
    bare_url = "postgresql://spendwise_user:p%40ss@db:5432/spendwise"
    normalized = normalize_database_url(bare_url)
    assert normalized == "postgresql+psycopg://spendwise_user:p%40ss@db:5432/spendwise"

    settings = Settings(_env_file=None, app_env="development", database_url=bare_url)
    stored_url = settings.database_url.get_secret_value()
    assert stored_url == "postgresql+psycopg://spendwise_user:p%40ss@db:5432/spendwise"
    assert "p%40ss" not in repr(settings)
    assert "p@ss" not in repr(settings)

    parsed = make_url(stored_url)
    assert parsed.drivername == "postgresql+psycopg"
    assert parsed.get_dialect().__name__ == "PGDialect_psycopg"
    assert parsed.password == "p@ss"

    # Already-qualified URL remains unchanged.
    explicit_url = "postgresql+psycopg://spendwise_user:p%40ss@db:5432/spendwise"
    assert normalize_database_url(explicit_url) == explicit_url

    # Engine creation also accepts bare postgresql:// and resolves to Psycopg 3 dialect.
    engine = create_engine_from_settings(settings)
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "psycopg"
    finally:
        dispose_engine(engine)


def test_base_metadata_registers_expected_domain_tables() -> None:
    """Declarative base preserves naming conventions and registers the exact 7 M2.1 tables."""
    import app.db.models  # noqa: F401 - ensure deterministic registration when run standalone

    assert Base.metadata.naming_convention == NAMING_CONVENTION
    assert set(Base.metadata.tables.keys()) == {
        "brands",
        "campaigns",
        "creators",
        "creator_platform_profiles",
        "creator_metric_snapshots",
        "campaign_participations",
        "campaign_results",
        "users",
        "refresh_tokens",
    }


def test_get_engine_raises_without_exposing_secrets_when_unconfigured() -> None:
    """Building an engine without DATABASE_URL must fail cleanly."""
    unconfigured = Settings(_env_file=None, app_env="test", database_url="")
    with pytest.raises(DatabaseConfigurationError, match="not configured"):
        get_engine(unconfigured)


def test_caller_owned_engine_dispose_does_not_clear_global_cache(
    isolated_sqlite_default_db: None,
) -> None:
    """Disposing an explicit override engine must leave the global cached engine intact."""
    default_engine = get_engine()
    custom_settings = Settings(_env_file=None, app_env="test", database_url="sqlite:///:memory:")
    custom_engine = get_engine(custom_settings)

    assert custom_engine is not default_engine
    dispose_engine(custom_engine)
    assert get_engine() is default_engine


def test_cold_start_get_session_factory_and_get_db_unmocked(
    isolated_sqlite_default_db: None,
) -> None:
    """Real unmocked cold-start get_session_factory() and get_db() must not deadlock."""
    factory_holder: list[sessionmaker[Session]] = []
    scalar_holder: list[int] = []
    errors: list[BaseException] = []

    def _run_cold_start() -> None:
        try:
            factory = get_session_factory()
            factory_holder.append(factory)
            gen = get_db()
            session = next(gen)
            try:
                value = session.execute(text("SELECT 1")).scalar_one()
                scalar_holder.append(value)
            finally:
                with pytest.raises(StopIteration):
                    next(gen)
        except BaseException as exc:  # pragma: no cover - assertion reports failure
            errors.append(exc)

    worker = threading.Thread(target=_run_cold_start, daemon=True)
    worker.start()
    worker.join(timeout=5.0)

    assert not worker.is_alive(), "Deadlock detected in cold-start get_session_factory/get_db"
    assert errors == []
    assert scalar_holder == [1]
    assert len(factory_holder) == 1
    assert factory_holder[0] is get_session_factory()


def test_concurrent_cold_start_session_factory_and_get_db(
    isolated_sqlite_default_db: None,
) -> None:
    """Concurrent threads hitting unmocked cold-start initialization must share one cache safely."""
    thread_count = 8
    barrier = threading.Barrier(thread_count)
    factories: list[sessionmaker[Session]] = []
    engines: list[object] = []
    results: list[int] = []
    errors: list[BaseException] = []
    results_lock = threading.Lock()

    def _worker() -> None:
        try:
            barrier.wait(timeout=5.0)
            factory = get_session_factory()
            engine = get_engine()
            gen = get_db()
            session = next(gen)
            try:
                value = session.execute(text("SELECT 1")).scalar_one()
            finally:
                with pytest.raises(StopIteration):
                    next(gen)
            with results_lock:
                factories.append(factory)
                engines.append(engine)
                results.append(value)
        except BaseException as exc:  # pragma: no cover - assertion reports failure
            with results_lock:
                errors.append(exc)

    threads = [threading.Thread(target=_worker, daemon=True) for _ in range(thread_count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5.0)

    alive = [t for t in threads if t.is_alive()]
    assert not alive, "Deadlock detected during concurrent cold-start initialization"
    assert errors == []
    assert results == [1] * thread_count
    assert len({id(f) for f in factories}) == 1
    assert len({id(e) for e in engines}) == 1


def test_get_db_dependency_rolls_back_and_closes_on_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """get_db must roll back and close the session when request handling raises."""
    mock_session = MagicMock(spec=Session)
    factory = MagicMock(return_value=mock_session)
    monkeypatch.setattr("app.db.dependencies.get_session_factory", lambda: factory)

    gen = get_db()
    assert next(gen) is mock_session
    with pytest.raises(RuntimeError, match="boom"):
        gen.throw(RuntimeError("boom"))

    mock_session.rollback.assert_called_once()
    mock_session.close.assert_called_once()


def test_get_db_preserves_original_exception_when_rollback_and_close_fail(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Cleanup failures during rollback/close must never mask the original request error."""
    mock_session = MagicMock(spec=Session)
    mock_session.rollback.side_effect = OperationalError(
        "ROLLBACK",
        params={"secret": "leaked-param"},
        orig=OSError("lost connection password=leaked"),
    )
    mock_session.close.side_effect = RuntimeError("close-internal-secret")
    factory = MagicMock(return_value=mock_session)
    monkeypatch.setattr("app.db.dependencies.get_session_factory", lambda: factory)

    with caplog.at_level("WARNING"):
        gen = get_db()
        assert next(gen) is mock_session
        with pytest.raises(ValueError, match="original-request-error"):
            gen.throw(ValueError("original-request-error"))

    mock_session.rollback.assert_called_once()
    mock_session.close.assert_called_once()
    assert "leaked-param" not in caplog.text
    assert "password=leaked" not in caplog.text
    assert "close-internal-secret" not in caplog.text


def test_get_db_dependency_raises_503_when_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """get_db must raise ServiceUnavailableError (503) when DATABASE_URL is unset."""

    def _raise_unconfigured() -> sessionmaker[Session]:
        raise DatabaseConfigurationError("Database connection is not configured.")

    monkeypatch.setattr("app.db.dependencies.get_session_factory", _raise_unconfigured)

    gen = get_db()
    with pytest.raises(ServiceUnavailableError) as exc_info:
        next(gen)
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "DATABASE_NOT_CONFIGURED"


def test_check_database_connection_with_sqlite_in_memory() -> None:
    """Connectivity check should succeed against an isolated in-memory SQLite engine."""
    engine = create_engine("sqlite:///:memory:")
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT 1")).scalar_one() == 1
        ok, db_status = check_database_connection(engine=engine)
        assert ok is True
        assert db_status == "ok"
    finally:
        engine.dispose()


def test_check_database_connection_handles_unconfigured_and_failure() -> None:
    """Connectivity check must safely report not_configured and unavailable without leaking."""
    unconfigured = Settings(_env_file=None, app_env="test", database_url="")
    ok, db_status = check_database_connection(settings=unconfigured)
    assert (ok, db_status) == (False, "not_configured")

    broken_engine = MagicMock()
    broken_engine.connect.side_effect = OperationalError(
        "SELECT 1",
        params={"secret": "leaked-value"},
        orig=OSError("connection refused to secret-db-host password=leaked"),
    )
    ok_fail, status_fail = check_database_connection(engine=broken_engine)
    assert (ok_fail, status_fail) == (False, "unavailable")


def test_dispose_engine_is_safe_when_no_engine_exists() -> None:
    """Calling dispose_engine before any connection should be a clean no-op."""
    dispose_engine()


def test_alembic_config_and_script_directory_are_valid() -> None:
    """Alembic config must load cleanly without hardcoded credentials and contain base revision."""
    backend_root = Path(__file__).resolve().parents[1]
    ini_path = backend_root / "alembic.ini"
    assert ini_path.exists()

    alembic_cfg = Config(str(ini_path))
    assert not (alembic_cfg.get_main_option("sqlalchemy.url") or "").strip()

    scripts = ScriptDirectory.from_config(alembic_cfg)
    initial_revision = scripts.get_revision("c585e17233a6")
    assert initial_revision is not None
    assert initial_revision.down_revision is None
