"""Command-line interface for the M2.5 idempotent PostgreSQL seed loader.

Usage:
    python -m app.db.seed [--dry-run] [--seed INT] [--seed-version STR] [--as-of ISO8601]

Security notes:
- Intentionally provides no ``--database-url`` option (always reads ``DATABASE_URL``
  from environment/``.env`` via ``Settings``) to prevent credential leakage in shell
  history or process lists.
- Intentionally provides no reset/truncate/overwrite options.
- Never prints or logs connection strings, secrets, or SQL bind parameters.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
import logging
import sys
from typing import Any

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings, get_settings
from app.core.logging import LOG_FORMAT
from app.db.seed.loader import SeedConflictError, SeedError, SeedGuardError, seed_database

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser for ``python -m app.db.seed``."""
    parser = argparse.ArgumentParser(
        prog="python -m app.db.seed",
        description=(
            "Idempotently seed SpendWise-AI PostgreSQL tables with the deterministic "
            "M2.4 synthetic dataset. Reads DATABASE_URL from Settings; never creates "
            "tables, overwrites rows, or truncates data."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run all guards and conflict checks and report projected counts without inserting rows.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Override RANDOM_SEED (integer in [0, 2^32 - 1]).",
    )
    parser.add_argument(
        "--seed-version",
        type=str,
        default=None,
        help="Override SEED_VERSION (non-empty string, max 32 chars).",
    )
    parser.add_argument(
        "--as-of",
        type=str,
        default=None,
        help="Override DATASET_AS_OF with a timezone-aware ISO-8601 timestamp (e.g. 2026-12-30T00:00:00Z).",
    )
    return parser


def _configure_cli_logging(level: str = "INFO") -> None:
    """Route CLI logs to stderr so stdout remains strictly valid JSON."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    formatter = logging.Formatter(LOG_FORMAT)

    if not root_logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(formatter)
        root_logger.addHandler(handler)
    else:
        for handler in root_logger.handlers:
            if isinstance(handler, logging.StreamHandler) and not isinstance(
                handler, logging.FileHandler
            ):
                handler.setStream(sys.stderr)
            handler.setFormatter(formatter)

    root_logger.setLevel(numeric_level)


def _build_effective_settings(
    base_settings: Settings,
    *,
    random_seed: int | None,
    seed_version: str | None,
    dataset_as_of: str | None,
) -> Settings:
    """Return a validated ``Settings`` instance with optional CLI overrides applied.

    Forces ``db_echo=False`` so SQL statement echoing cannot corrupt stdout JSON.
    """
    overrides: dict[str, Any] = {}
    if random_seed is not None:
        overrides["random_seed"] = random_seed
    if seed_version is not None:
        overrides["seed_version"] = seed_version
    if dataset_as_of is not None:
        overrides["dataset_as_of"] = dataset_as_of
    if base_settings.db_echo:
        overrides["db_echo"] = False
    if not overrides:
        return base_settings

    # Re-validate through Pydantic so constraints match environment loading exactly.
    payload = base_settings.model_dump()
    payload.update(overrides)
    return Settings(_env_file=None, **payload)


def _format_validation_error(exc: ValidationError) -> str:
    """Format Pydantic validation errors without leaking any sensitive field values."""
    messages = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", ())) or "settings"
        msg = err.get("msg", "invalid value")
        messages.append(f"{loc}: {msg}")
    return "; ".join(messages)


def main(
    argv: Sequence[str] | None = None,
    *,
    base_settings: Settings | None = None,
) -> int:
    """Execute the seed CLI and return a POSIX exit code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        resolved_base = base_settings if base_settings is not None else get_settings()
        settings = _build_effective_settings(
            resolved_base,
            random_seed=args.seed,
            seed_version=args.seed_version,
            dataset_as_of=args.as_of,
        )
    except ValidationError as exc:
        print(f"ERROR: Invalid seed configuration: {_format_validation_error(exc)}", file=sys.stderr)
        return 2

    if base_settings is None:
        _configure_cli_logging(settings.log_level)

    try:
        report = seed_database(
            settings=settings,
            dry_run=args.dry_run,
            require_postgresql=True,
        )
    except (SeedGuardError, SeedConflictError) as exc:
        logger.error("Seed refused: %s", exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except SeedError as exc:
        logger.error("Seed failed: %s", exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except (SQLAlchemyError, OSError) as exc:
        error_type = type(exc).__name__
        logger.error("Seed database operation failed error_type=%s", error_type)
        print(f"ERROR: Seed database operation failed ({error_type}).", file=sys.stderr)
        return 1

    print(json.dumps(report.to_summary_dict(), indent=2))
    return 0
