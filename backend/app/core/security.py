"""Argon2id password hashing and HS256 JWT access/refresh token helpers (M7)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import Settings
from app.core.errors import UnauthorizedError

TokenType = Literal["access", "refresh"]
_JWT_ALGORITHM = "HS256"
_MIN_SECRET_KEY_LENGTH = 16
_password_hasher = PasswordHasher()

# Dummy Argon2id hash generated lazily for timing-equalized unknown-user login checks.
_DUMMY_HASH: str | None = None


def _get_dummy_hash() -> str:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = _password_hasher.hash("dummy-timing-guard-password")
    return _DUMMY_HASH


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash without raising."""
    try:
        return bool(_password_hasher.verify(password_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Burn comparable Argon2id time when an email does not exist."""
    verify_password(plain_password, _get_dummy_hash())


def _resolve_signing_key(settings: Settings) -> str:
    secret = settings.app_secret_key.get_secret_value().strip()
    if not secret or len(secret) < _MIN_SECRET_KEY_LENGTH:
        raise UnauthorizedError("Authentication signing secret is not securely configured.")
    return secret


def validate_signing_key(settings: Settings) -> None:
    """Validate that the JWT signing secret is configured before mutating DB state."""
    _resolve_signing_key(settings)


def _create_token(
    *,
    user_id: UUID,
    role: str,
    brand_id: UUID | None,
    token_type: TokenType,
    expires_delta: timedelta,
    settings: Settings,
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "brand_id": str(brand_id) if brand_id is not None else None,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "jti": uuid4().hex,
    }
    return jwt.encode(payload, _resolve_signing_key(settings), algorithm=_JWT_ALGORITHM)


def create_access_token(
    *,
    user_id: UUID,
    role: str,
    brand_id: UUID | None,
    settings: Settings,
) -> str:
    """Issue a short-lived signed JWT access token."""
    return _create_token(
        user_id=user_id,
        role=role,
        brand_id=brand_id,
        token_type="access",
        expires_delta=timedelta(minutes=settings.jwt_access_token_expire_minutes),
        settings=settings,
    )


def create_refresh_token(
    *,
    user_id: UUID,
    role: str,
    brand_id: UUID | None,
    settings: Settings,
) -> str:
    """Issue a longer-lived signed JWT refresh token (cannot authenticate protected routes)."""
    return _create_token(
        user_id=user_id,
        role=role,
        brand_id=brand_id,
        token_type="refresh",
        expires_delta=timedelta(days=settings.jwt_refresh_token_expire_days),
        settings=settings,
    )


def decode_token(
    token: str,
    *,
    expected_type: TokenType,
    settings: Settings,
) -> dict[str, Any]:
    """Decode and strictly verify signature, expiry, and token type."""
    signing_key = _resolve_signing_key(settings)
    try:
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=[_JWT_ALGORITHM],
            options={"require": ["sub", "type", "exp", "iat", "jti"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Authentication token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Invalid authentication token.") from exc

    if claims.get("type") != expected_type:
        raise UnauthorizedError(f"Expected a {expected_type} token.")
    return claims
