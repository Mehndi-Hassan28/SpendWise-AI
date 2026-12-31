"""FastAPI authentication, RBAC, tenant isolation, and rate-limit dependencies (M7)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.rate_limit import rate_limit_dependency
from app.core.security import decode_token
from app.db.dependencies import get_db
from app.db.models.user import User

_bearer_scheme = HTTPBearer(auto_error=False)


@contextmanager
def _lazy_db_session(request: Request) -> Iterator[Session]:
    """Open a DB session only when auth actually needs to look up a user.

    Avoids triggering ``DATABASE_NOT_CONFIGURED`` on DB-free routes (ML, OR-Tools,
    LangGraph) when ``API_AUTH_ENABLED=false``, and avoids hitting the DB pool
    when a request has no valid Bearer token. Honors ``dependency_overrides[get_db]``.
    """
    provider = request.app.dependency_overrides.get(get_db, get_db)
    gen = provider()
    try:
        session = next(gen)
    except StopIteration as exc:  # pragma: no cover - defensive
        raise UnauthorizedError("Authentication database dependency is unavailable.") from exc
    try:
        yield session
    except BaseException as exc:
        try:
            gen.throw(exc)
        except StopIteration:
            return
        raise
    else:
        try:
            next(gen)
        except StopIteration:
            pass
    finally:
        gen.close()


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """Verified caller identity used for RBAC and brand-tenant isolation."""

    user_id: UUID | None
    email: str
    role: Literal["admin", "brand"]
    brand_id: UUID | None
    auth_enforced: bool


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def auth_rate_limit(scope: str):
    """Rate limit dependency for authentication endpoints."""
    return rate_limit_dependency(
        scope,
        lambda req: int(getattr(req.app.state.settings, "auth_rate_limit_per_minute", 20)),
    )


def compute_rate_limit(scope: str):
    """Rate limit dependency for ML, OR-Tools, and LangGraph endpoints."""
    return rate_limit_dependency(
        scope,
        lambda req: int(getattr(req.app.state.settings, "compute_rate_limit_per_minute", 30)),
    )


def _resolve_jwt_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
    settings: Settings,
) -> AuthenticatedPrincipal:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise UnauthorizedError("Authentication required. Provide a Bearer access token.")

    claims = decode_token(
        credentials.credentials,
        expected_type="access",
        settings=settings,
    )
    try:
        user_id = UUID(str(claims["sub"]))
    except (KeyError, ValueError) as exc:
        raise UnauthorizedError("Invalid authentication token subject.") from exc

    with _lazy_db_session(request) as db:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("User account is unavailable or inactive.")
        if claims.get("tv") != user.token_version:
            raise UnauthorizedError("Authentication token has been revoked.")
        return AuthenticatedPrincipal(
            user_id=user.id,
            email=user.email,
            role="admin" if user.role == "admin" else "brand",
            brand_id=user.brand_id,
            auth_enforced=True,
        )


def get_current_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthenticatedPrincipal:
    """Authenticate caller via JWT when ``API_AUTH_ENABLED=true``.

    NOTE: ``API_ACCESS_KEY`` is never accepted as a substitute for user JWT auth.
    When ``API_AUTH_ENABLED=false`` (development/test default only), requests run
    in non-enforced mode for backwards compatibility with existing test suites.
    """
    settings = _get_settings(request)
    if not settings.api_auth_enabled:
        return AuthenticatedPrincipal(
            user_id=None,
            email="dev-bypass@local",
            role="admin",
            brand_id=None,
            auth_enforced=False,
        )
    return _resolve_jwt_user(request, credentials, settings)


def require_authenticated_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthenticatedPrincipal:
    """Always require a valid JWT access token (used by ``/auth/me``)."""
    return _resolve_jwt_user(request, credentials, _get_settings(request))


def require_admin(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> AuthenticatedPrincipal:
    """Restrict mutating shared catalog routes to admins when auth is enforced."""
    if principal.auth_enforced and principal.role != "admin":
        raise ForbiddenError("Administrator privileges are required for this action.")
    return principal


def assert_brand_access(principal: AuthenticatedPrincipal, brand_id: UUID) -> None:
    """Block cross-brand access for ``brand``-role principals."""
    if principal.auth_enforced and principal.role == "brand" and principal.brand_id != brand_id:
        raise ForbiddenError("You do not have access to this brand's resources.")
