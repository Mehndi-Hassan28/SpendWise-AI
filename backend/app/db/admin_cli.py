"""Production-compatible CLI for bootstrapping an initial administrator account.

Usage (interactive password prompt — never pass passwords as CLI arguments):
    python -m app.db.admin_cli --email admin@example.com --full-name "Admin User"

Optional non-interactive password source:
    ADMIN_BOOTSTRAP_PASSWORD env var (never echoed or logged).
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, validate_password_strength
from app.db.models import User
from app.db.session import get_session_factory
from app.schemas.auth import normalize_email


def create_admin_user(
    session: Session,
    *,
    email: str,
    full_name: str,
    password: str,
) -> User:
    """Create an active admin user atomically after validating email, uniqueness, and strength."""
    normalized_email = normalize_email(email)
    cleaned_name = full_name.strip()
    if not cleaned_name or len(cleaned_name) > 120:
        raise ValueError("full_name must be between 1 and 120 characters.")
    validate_password_strength(password)

    existing = session.scalar(select(User.id).where(User.email == normalized_email))
    if existing is not None:
        raise ValueError("An account with this email already exists.")

    admin = User(
        email=normalized_email,
        full_name=cleaned_name,
        password_hash=hash_password(password),
        role="admin",
        brand_id=None,
        is_active=True,
        token_version=0,
    )
    session.add(admin)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ValueError("An account with this email already exists.") from exc
    session.refresh(admin)
    return admin


def _read_password() -> str:
    env_password = os.environ.get("ADMIN_BOOTSTRAP_PASSWORD")
    if env_password is not None:
        if not env_password:
            raise ValueError("ADMIN_BOOTSTRAP_PASSWORD must not be empty.")
        return env_password

    if not sys.stdin.isatty():
        raise ValueError(
            "Interactive TTY required for password prompt (or set ADMIN_BOOTSTRAP_PASSWORD)."
        )
    first = getpass.getpass("Admin password: ")
    second = getpass.getpass("Confirm admin password: ")
    if first != second:
        raise ValueError("Passwords do not match.")
    return first


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.db.admin_cli",
        description="Bootstrap an initial SpendWise-AI admin user (reads password via getpass).",
    )
    parser.add_argument("--email", required=True, help="Admin email address.")
    parser.add_argument("--full-name", required=True, help="Admin display name.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        password = _read_password()
        session_factory = get_session_factory()
        with session_factory() as session:
            admin = create_admin_user(
                session,
                email=args.email,
                full_name=args.full_name,
                password=password,
            )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error: Admin bootstrap failed ({type(exc).__name__}).", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "status": "created",
                "id": str(admin.id),
                "email": admin.email,
                "role": admin.role,
                "is_active": admin.is_active,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
