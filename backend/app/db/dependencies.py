"""FastAPI dependency providers for database sessions."""

from __future__ import annotations

import logging
from collections.abc import Generator

from sqlalchemy.orm import Session

from app.core.errors import ServiceUnavailableError
from app.db.session import DatabaseConfigurationError, get_session_factory

logger = logging.getLogger(__name__)


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy session with safe rollback and guaranteed cleanup."""
    try:
        session_factory = get_session_factory()
    except DatabaseConfigurationError as exc:
        raise ServiceUnavailableError(
            "Database service is not configured.",
            code="DATABASE_NOT_CONFIGURED",
        ) from exc

    session = session_factory()
    active_error = False
    try:
        yield session
    except Exception:
        active_error = True
        try:
            session.rollback()
        except Exception as rollback_exc:
            logger.warning(
                "Database session rollback failed error_type=%s",
                type(rollback_exc).__name__,
            )
        raise
    finally:
        try:
            session.close()
        except Exception as close_exc:
            logger.warning(
                "Database session close failed error_type=%s",
                type(close_exc).__name__,
            )
            if not active_error:
                raise
