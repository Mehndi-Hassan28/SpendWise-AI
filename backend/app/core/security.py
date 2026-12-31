"""Argon2id password hashing and HS256 JWT access/refresh token helpers (M7 + P1)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import threading
from typing import Any, Literal
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import Settings
from app.core.errors import ServiceUnavailableError, UnauthorizedError

TokenType = Literal["access", "refresh"]
_JWT_ALGORITHM = "HS256"
_MIN_SECRET_KEY_LENGTH = 16
_COMMON_WEAK_PASSWORDS = frozenset(
    {
        "password",
        "password1",
        "password123",
        "password123!",
        "12345678",
        "123456789",
        "1234567890",
        "qwerty123",
        "qwerty123!",
        "admin123",
        "admin123!",
        "letmein123",
        "welcome123",
        "spendwise123",
        "spendwise123!",
    }
)
_password_hasher = PasswordHasher()

# Dummy Argon2id hash initialized lazily behind a lock for timing-equalized login checks.
_DUMMY_HASH_LOCK = threading.Lock()
_DUMMY_HASH: str | None = None


def _get_dummy_hash() -> str:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        with _DUMMY_HASH_LOCK:
            if _DUMMY_HASH is None:
                _DUMMY_HASH = _password_hasher.hash("dummy-timing-guard-password")
    return _DUMMY_HASH


def validate_password_strength(password: str) -> str:
    """Enforce baseline password complexity without stripping whitespace."""
    if len(password) < 8 or len(password) > 128:
        raise ValueError("Password must be between 8 and 128 characters long.")
    if password.strip().lower() in _COMMON_WEAK_PASSWORDS:
        raise ValueError("Password is too common. Choose a stronger password.")
    if not any(ch.isupper() for ch in password):
        raise ValueError("Password must include at least one uppercase letter.")
    if not any(ch.islower() for ch in password):
        raise ValueError("Password must include at least one lowercase letter.")
    if not any(ch.isdigit() for ch in password):
        raise ValueError("Password must include at least one digit.")
    if not any(not ch.isalnum() for ch in password):
        raise ValueError("Password must include at least one special character.")
    return password


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash without raising."""
    try:
        return bool(_password_hasher.verify(password_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError):
        return False


def needs_password_rehash(password_hash: str) -> bool:
    """Return True if an existing Argon2id hash should be upgraded on login."""
    try:
        return bool(_password_hasher.check_needs_rehash(password_hash))
    except InvalidHashError:
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Burn comparable Argon2id time when an email does not exist or is locked."""
    verify_password(plain_password, _get_dummy_hash())


def hash_token(raw_token: str) -> str:
    """Compute a SHA-256 hex digest for storing refresh tokens without plaintext."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _resolve_signing_key(settings: Settings) -> str:
    secret = settings.app_secret_key.get_secret_value().strip()
    if not secret or len(secret) < _MIN_SECRET_KEY_LENGTH:
        raise ServiceUnavailableError(
            "Authentication signing secret is not securely configured.",
            code="AUTH_CONFIG_ERROR",
        )
    return secret


def validate_signing_key(settings: Settings) -> None:
    """Validate that the JWT signing secret is configured before mutating DB state."""
    _resolve_signing_key(settings)


def _create_token_with_meta(
    *,
    user_id: UUID,
    role: str,
    brand_id: UUID | None,
    token_version: int,
    token_type: TokenType,
    expires_delta: timedelta,
    settings: Settings,
) -> tuple[str, str, datetime]:
    now = datetime.now(timezone.utc)
    expires_at = now + expires_delta
    jti = uuid4().hex
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "brand_id": str(brand_id) if brand_id is not None else None,
        "type": token_type,
        "tv": int(token_version),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": jti,
    }
    encoded = jwt.encode(payload, _resolve_signing_key(settings), algorithm=_JWT_ALGORITHM)
    return encoded, jti, expires_at


def create_access_token(
    *,
    user_id: UUID,
    role: str,
    brand_id: UUID | None,
    settings: Settings,
    token_version: int = 0,
) -> str:
    """Issue a short-lived signed JWT access token."""
    encoded, _jti, _exp = _create_token_with_meta(
        user_id=user_id,
        role=role,
        brand_id=brand_id,
        token_version=token_version,
        token_type="access",
        expires_delta=timedelta(minutes=settings.jwt_access_token_expire_minutes),
        settings=settings,
    )
    return encoded


def create_refresh_token_with_meta(
    *,
    user_id: UUID,
    role: str,
    brand_id: UUID | None,
    settings: Settings,
    token_version: int = 0,
) -> tuple[str, str, datetime]:
    """Issue a refresh JWT alongside its ``jti`` and UTC ``expires_at`` for DB persistence."""
    return _create_token_with_meta(
        user_id=user_id,
        role=role,
        brand_id=brand_id,
        token_version=token_version,
        token_type="refresh",
        expires_delta=timedelta(days=settings.jwt_refresh_token_expire_days),
        settings=settings,
    )


def create_refresh_token(
    *,
    user_id: UUID,
    role: str,
    brand_id: UUID | None,
    settings: Settings,
    token_version: int = 0,
) -> str:
    """Issue a longer-lived signed JWT refresh token (cannot authenticate protected routes)."""
    encoded, _jti, _exp = create_refresh_token_with_meta(
        user_id=user_id,
        role=role,
        brand_id=brand_id,
        settings=settings,
        token_version=token_version,
    )
    return encoded


def decode_token(
    token: str,
    *,
    expected_type: TokenType,
    settings: Settings,
) -> dict[str, Any]:
    """Decode and strictly verify signature, expiry, issuer, audience, and token type."""
    signing_key = _resolve_signing_key(settings)
    try:
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=[_JWT_ALGORITHM],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": ["sub", "type", "exp", "iat", "jti", "iss", "aud", "tv"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Authentication token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Invalid authentication token.") from exc

    if claims.get("type") != expected_type:
        raise UnauthorizedError(f"Expected a {expected_type} token.")
    token_version = claims.get("tv")
    if isinstance(token_version, bool) or not isinstance(token_version, int) or token_version < 0:
        raise UnauthorizedError("Invalid authentication token version.")
    return claims
