"""Authentication endpoints: register, login, refresh, and current user (M7)."""

from __future__ import annotations

import re
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.auth_deps import (
    AuthenticatedPrincipal,
    auth_rate_limit,
    require_authenticated_user,
)
from app.api.v1.dependencies import translate_integrity_error
from app.core.config import Settings
from app.core.errors import ConflictError, UnauthorizedError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    validate_signing_key,
    verify_dummy_password,
    verify_password,
)
from app.db.dependencies import get_db
from app.db.models import Brand, User
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _slugify_brand(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "brand"
    return f"{base[:95]}-{uuid4().hex[:8]}"


def _issue_tokens(user: User, settings: Settings) -> AuthTokenResponse:
    access_token = create_access_token(
        user_id=user.id,
        role=user.role,
        brand_id=user.brand_id,
        settings=settings,
    )
    refresh_token = create_refresh_token(
        user_id=user.id,
        role=user.role,
        brand_id=user.brand_id,
        settings=settings,
    )
    return AuthTokenResponse(
        user=UserResponse.model_validate(user),
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in_seconds=settings.jwt_access_token_expire_minutes * 60,
    )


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
    """Create a new ``brand`` user and an isolated Brand tenant atomically.

    Self-registration never allows choosing ``role`` or attaching to an existing ``brand_id``.
    """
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
        )
        db.add(user)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            unique_message="An account with this email already exists.",
            check_message="Registration details violate integrity constraints.",
        ) from exc

    db.refresh(user)
    return _issue_tokens(user, settings)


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
    """Verify Argon2id credentials and issue short-lived access + refresh JWTs."""
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None:
        verify_dummy_password(payload.password)
        raise UnauthorizedError("Invalid email or password.")

    if not verify_password(payload.password, user.password_hash) or not user.is_active:
        raise UnauthorizedError("Invalid email or password.")

    return _issue_tokens(user, request.app.state.settings)


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    dependencies=[Depends(auth_rate_limit("auth_refresh"))],
    summary="Rotate access and refresh tokens",
)
def refresh_tokens(
    payload: RefreshRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Verify a refresh JWT and issue a fresh token pair for an active user."""
    settings: Settings = request.app.state.settings
    claims = decode_token(
        payload.refresh_token,
        expected_type="refresh",
        settings=settings,
    )
    try:
        user_id = UUID(str(claims["sub"]))
    except (KeyError, ValueError) as exc:
        raise UnauthorizedError("Invalid refresh token subject.") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("User account is unavailable or inactive.")

    return _issue_tokens(user, settings)


@router.get(
    "/me",
    response_model=UserResponse,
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
