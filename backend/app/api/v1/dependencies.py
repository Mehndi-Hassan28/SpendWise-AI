"""Shared API v1 dependencies and safe database error translation helpers."""

from __future__ import annotations

import logging

from fastapi import Query
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError, BadRequestError, ConflictError
from app.schemas.common import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, PaginationParams

logger = logging.getLogger(__name__)


def get_pagination(
    limit: int = Query(
        default=DEFAULT_PAGE_LIMIT,
        ge=1,
        le=MAX_PAGE_LIMIT,
        description="Maximum number of items to return (1-100).",
    ),
    offset: int = Query(
        default=0,
        ge=0,
        description="Number of items to skip before returning results.",
    ),
) -> PaginationParams:
    """Parse and validate standard offset pagination query parameters."""
    return PaginationParams(limit=limit, offset=offset)


def translate_integrity_error(
    exc: IntegrityError,
    *,
    unique_message: str = "A record with the same unique value already exists.",
    foreign_key_message: str = "The operation violates a related resource constraint.",
    check_message: str = "The submitted values violate data integrity constraints.",
    fallback_message: str = "The request conflicts with existing data integrity constraints.",
) -> AppError:
    """Map SQLAlchemy ``IntegrityError`` to a safe ``AppError`` without leaking SQL/params."""
    orig = exc.orig
    sqlstate = getattr(orig, "sqlstate", None)
    if sqlstate == "23505":
        logger.warning("Database unique constraint violation sqlstate=23505")
        return ConflictError(unique_message)
    if sqlstate == "23503":
        logger.warning("Database foreign key violation sqlstate=23503")
        return ConflictError(foreign_key_message)
    if sqlstate in ("23514", "23502"):
        logger.warning("Database constraint violation sqlstate=%s", sqlstate)
        return BadRequestError(check_message)

    orig_lower = str(orig).lower() if orig is not None else ""
    if "unique constraint failed" in orig_lower:
        logger.warning("Database unique constraint violation dialect=sqlite")
        return ConflictError(unique_message)
    if "foreign key constraint failed" in orig_lower:
        logger.warning("Database foreign key violation dialect=sqlite")
        return ConflictError(foreign_key_message)
    if "check constraint failed" in orig_lower or "not null constraint failed" in orig_lower:
        logger.warning("Database constraint violation dialect=sqlite")
        return BadRequestError(check_message)

    logger.warning("Database integrity error error_type=%s", type(exc).__name__)
    return ConflictError(fallback_message)
