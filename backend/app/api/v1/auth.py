"""Authentication lifecycle endpoints: register, login, refresh, logout, password change, me."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hmac
import re
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.auth_deps import (
    AuthenticatedPrincipal,
    auth_rate_limit,
    require_authenticated_user,
)
from app.api.v1.dependencies import translate_integrity_error
from app.core.config import Settings
from app.core.errors import BadRequestError, ConflictError, UnauthorizedError
from app.core.security import (
    create_access_token,
    create_refresh_token_with_meta,
    decode_token,
    hash_password,
    hash_token,
    needs_password_rehash,
    validate_signing_key,
    verify_dummy_password,
    verify_password,
)
from app.db.dependencies import get_db
from app.db.models import Brand, RefreshToken, User
from app.schemas.auth import (
    AuthTokenResponse,
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    LogoutResponse,
    RefreshRequest,
    RegisterRequest,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _slugify_brand(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "brand"
    return f"{base[:95]}-{uuid4().hex[:8]}"


def _issue_and_persist_tokens(
    user: User,
    settings: Settings,
    db: Session,
    *,
    family_id: UUID | None = None,
) -> tuple[AuthTokenResponse, str]:
    """Create access + refresh JWTs and stage a hashed RefreshToken row in the transaction."""
    access_token = create_access_token(
        user_id=user.id,
        role=user.role,
        brand_id=user.brand_id,
        settings=settings,
        token_version=user.token_version,
    )
    refresh_token, refresh_jti, refresh_expires_at = create_refresh_token_with_meta(
        user_id=user.id,
        role=user.role,
        brand_id=user.brand_id,
        settings=settings,
        token_version=user.token_version,
    )
    db.add(
        RefreshToken(
            user_id=user.id,
            jti=refresh_jti,
            family_id=family_id if family_id is not None else uuid4(),
            token_hash=hash_token(refresh_token),
            expires_at=refresh_expires_at,
        )
    )
    response = AuthTokenResponse(
        user=UserResponse.model_validate(user),
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in_seconds=settings.jwt_access_token_expire_minutes * 60,
    )
    return response, refresh_jti


def _revoke_family(db: Session, family_id: UUID, now: datetime) -> int:
    result = db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    return int(result.rowcount or 0)


def _revoke_all_user_tokens(db: Session, user_id: UUID, now: datetime) -> int:
    result = db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    return int(result.rowcount or 0)


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(auth_rate_limit("auth_register"))],
    summary="Register a new brand user account",
)
def register_user(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Create a new ``brand`` user, isolated Brand tenant, and refresh session atomically."""
    settings: Settings = request.app.state.settings
    validate_signing_key(settings)

    existing = db.scalar(select(User.id).where(User.email == payload.email))
    if existing is not None:
        raise ConflictError("An account with this email already exists.")

    brand = Brand(
        name=payload.brand_name,
        slug=_slugify_brand(payload.brand_name),
        industry=payload.brand_industry,
        primary_region=payload.brand_primary_region,
        brand_safety_tier=payload.brand_safety_tier,
        currency="USD",
        is_synthetic=False,
        data_source="manual",
        seed_version=None,
    )
    db.add(brand)
    try:
        db.flush()
        user = User(
            email=payload.email,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
            role="brand",
            brand_id=brand.id,
            is_active=True,
            token_version=0,
        )
        db.add(user)
        db.flush()
        tokens, _jti = _issue_and_persist_tokens(user, settings, db)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            unique_message="An account with this email already exists.",
            check_message="Registration details violate integrity constraints.",
        ) from exc

    db.refresh(user)
    return tokens.model_copy(update={"user": UserResponse.model_validate(user)})


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    dependencies=[Depends(auth_rate_limit("auth_login"))],
    summary="Authenticate with email and password",
)
def login_user(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Verify Argon2id credentials, enforce account lockout, rehash if needed, and issue tokens."""
    settings: Settings = request.app.state.settings
    validate_signing_key(settings)
    now = _utcnow()

    user = db.scalar(
        select(User).where(User.email == payload.email).with_for_update()
    )
    if user is None:
        verify_dummy_password(payload.password)
        raise UnauthorizedError("Invalid email or password.")

    locked_until = _as_utc(user.locked_until)
    if locked_until is not None and locked_until > now:
        verify_dummy_password(payload.password)
        raise UnauthorizedError("Invalid email or password.")

    password_ok = verify_password(payload.password, user.password_hash)
    if not password_ok or not user.is_active:
        if not password_ok:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= settings.auth_max_failed_login_attempts:
                user.locked_until = now + timedelta(minutes=settings.auth_lockout_minutes)
            db.commit()
        raise UnauthorizedError("Invalid email or password.")

    user.failed_login_attempts = 0
    user.locked_until = None
    if needs_password_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    tokens, _jti = _issue_and_persist_tokens(user, settings, db)
    db.commit()
    return tokens


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    dependencies=[Depends(auth_rate_limit("auth_refresh"))],
    summary="Rotate access and refresh tokens (single-use with replay detection)",
)
def refresh_tokens(
    payload: RefreshRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Verify a persisted refresh token hash, detect reuse, and rotate atomically."""
    settings: Settings = request.app.state.settings
    claims = decode_token(
        payload.refresh_token,
        expected_type="refresh",
        settings=settings,
    )
    try:
        user_id = UUID(str(claims["sub"]))
        token_jti = str(claims["jti"])
    except (KeyError, ValueError) as exc:
        raise UnauthorizedError("Invalid refresh token subject.") from exc

    now = _utcnow()
    stored = db.scalar(
        select(RefreshToken).where(RefreshToken.jti == token_jti).with_for_update()
    )
    if stored is None:
        raise UnauthorizedError("Refresh token is invalid or revoked.")

    presented_hash = hash_token(payload.refresh_token)
    if not hmac.compare_digest(stored.token_hash, presented_hash):
        raise UnauthorizedError("Refresh token is invalid or revoked.")

    if stored.revoked_at is not None or stored.replaced_by_jti is not None:
        # Replay/reuse detected: revoke every active token in this session family.
        _revoke_family(db, stored.family_id, now)
        db.commit()
        raise UnauthorizedError("Refresh token reuse detected. Session revoked.")

    expires_at = _as_utc(stored.expires_at)
    if expires_at is None or expires_at <= now:
        stored.revoked_at = now
        db.commit()
        raise UnauthorizedError("Refresh token has expired.")

    user = db.get(User, user_id)
    if user is None or not user.is_active or stored.user_id != user.id:
        stored.revoked_at = now
        db.commit()
        raise UnauthorizedError("User account is unavailable or inactive.")

    if claims.get("tv") != user.token_version:
        _revoke_family(db, stored.family_id, now)
        db.commit()
        raise UnauthorizedError("Session has been revoked.")

    access_token = create_access_token(
        user_id=user.id,
        role=user.role,
        brand_id=user.brand_id,
        settings=settings,
        token_version=user.token_version,
    )
    new_refresh_token, new_jti, new_expires_at = create_refresh_token_with_meta(
        user_id=user.id,
        role=user.role,
        brand_id=user.brand_id,
        settings=settings,
        token_version=user.token_version,
    )
    # Atomic compare-and-swap prevents dual rotation even on engines without FOR UPDATE (e.g. SQLite).
    claim = db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.id == stored.id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.replaced_by_jti.is_(None),
        )
        .values(revoked_at=now, replaced_by_jti=new_jti)
    )
    if int(claim.rowcount or 0) != 1:
        db.rollback()
        _revoke_family(db, stored.family_id, now)
        db.commit()
        raise UnauthorizedError("Refresh token reuse detected. Session revoked.")

    db.add(
        RefreshToken(
            user_id=user.id,
            jti=new_jti,
            family_id=stored.family_id,
            token_hash=hash_token(new_refresh_token),
            expires_at=new_expires_at,
        )
    )
    db.commit()
    return AuthTokenResponse(
        user=UserResponse.model_validate(user),
        access_token=access_token,
        refresh_token=new_refresh_token,
        expires_in_seconds=settings.jwt_access_token_expire_minutes * 60,
    )


@router.post(
    "/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(auth_rate_limit("auth_logout"))],
    summary="Revoke a single refresh-token session (idempotent)",
)
def logout_user(
    payload: LogoutRequest,
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Revoke the session family identified by the supplied refresh token."""
    if not payload.refresh_token:
        return LogoutResponse(status="ok", revoked_sessions=0)

    token_hash = hash_token(payload.refresh_token)
    stored = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    )
    if stored is None:
        return LogoutResponse(status="ok", revoked_sessions=0)

    revoked = _revoke_family(db, stored.family_id, _utcnow())
    db.commit()
    return LogoutResponse(status="ok", revoked_sessions=revoked)


@router.post(
    "/logout-all",
    response_model=LogoutResponse,
    dependencies=[Depends(auth_rate_limit("auth_logout_all"))],
    summary="Revoke all sessions and invalidate all active access tokens",
)
def logout_all_sessions(
    principal: AuthenticatedPrincipal = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Increment token_version and revoke every active refresh session for the caller."""
    assert principal.user_id is not None
    user = db.scalar(select(User).where(User.id == principal.user_id).with_for_update())
    if user is None or not user.is_active:
        raise UnauthorizedError("User account is unavailable or inactive.")

    user.token_version += 1
    revoked = _revoke_all_user_tokens(db, user.id, _utcnow())
    db.commit()
    return LogoutResponse(status="ok", revoked_sessions=revoked)


@router.post(
    "/change-password",
    response_model=AuthTokenResponse,
    dependencies=[Depends(auth_rate_limit("auth_change_password"))],
    summary="Change password, revoke all existing sessions, and issue fresh tokens",
)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Verify current password, enforce policy, bump token_version, and rotate sessions."""
    settings: Settings = request.app.state.settings
    validate_signing_key(settings)
    assert principal.user_id is not None

    user = db.scalar(select(User).where(User.id == principal.user_id).with_for_update())
    if user is None or not user.is_active:
        raise UnauthorizedError("User account is unavailable or inactive.")

    if not verify_password(payload.current_password, user.password_hash):
        raise UnauthorizedError("Current password is incorrect.")

    if verify_password(payload.new_password, user.password_hash):
        raise BadRequestError("New password must differ from the current password.")

    now = _utcnow()
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = now
    user.token_version += 1
    user.failed_login_attempts = 0
    user.locked_until = None
    _revoke_all_user_tokens(db, user.id, now)
    tokens, _jti = _issue_and_persist_tokens(user, settings, db)
    db.commit()
    db.refresh(user)
    return tokens.model_copy(update={"user": UserResponse.model_validate(user)})


@router.get(
    "/me",
    response_model=UserResponse,
    dependencies=[Depends(auth_rate_limit("auth_me"))],
    summary="Get the currently authenticated user",
)
def get_me(
    principal: AuthenticatedPrincipal = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    """Return the authenticated caller's sanitized profile (always requires Bearer JWT)."""
    assert principal.user_id is not None
    user = db.get(User, principal.user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("User account is unavailable or inactive.")
    return UserResponse.model_validate(user)
