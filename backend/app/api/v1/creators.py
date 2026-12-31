"""Creator and CreatorPlatformProfile domain API endpoints (M2.7 Stage 2)."""

from __future__ import annotations

from decimal import Decimal
import re
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.exceptions import RequestValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.v1.auth_deps import (
    AuthenticatedPrincipal,
    get_current_principal,
    require_admin,
)
from app.api.v1.dependencies import (
    escape_like,
    get_pagination,
    require_non_blank,
    translate_integrity_error,
)
from app.core.errors import NotFoundError
from app.db.dependencies import get_db
from app.db.models import Creator, CreatorPlatformProfile
from app.schemas.common import PageResponse, PaginationParams
from app.schemas.domain import (
    CreatorCreate,
    CreatorDetailResponse,
    CreatorPlatformProfileCreate,
    CreatorPlatformProfileResponse,
    CreatorPlatformProfileUpdate,
    CreatorResponse,
    CreatorSortBy,
    CreatorTierLiteral,
    CreatorUpdate,
    PlatformLiteral,
    ProfileSortBy,
    SortOrder,
)

router = APIRouter(
    prefix="/creators",
    tags=["creators"],
    dependencies=[Depends(get_current_principal)],
)
profiles_router = APIRouter(
    prefix="/creator-profiles",
    tags=["creator-profiles"],
    dependencies=[Depends(get_current_principal)],
)

_COUNTRY_CODE_PATTERN = re.compile(r"^[A-Z]{2}$")
_CREATOR_SORT_COLUMNS = {
    "display_name": Creator.display_name,
    "external_key": Creator.external_key,
    "created_at": Creator.created_at,
    "id": Creator.id,
}
_PROFILE_SORT_COLUMNS = {
    "platform": CreatorPlatformProfile.platform,
    "handle": CreatorPlatformProfile.handle,
    "estimated_fee_usd": CreatorPlatformProfile.estimated_fee_usd,
    "created_at": CreatorPlatformProfile.created_at,
    "id": CreatorPlatformProfile.id,
}


# ------------------------------------------------------------------------------
# Creators (/api/v1/creators)
# ------------------------------------------------------------------------------


@router.get(
    "",
    response_model=PageResponse[CreatorResponse],
    summary="List creators",
    description="Return a deterministically ordered, paginated list of creators with optional filters.",
)
def list_creators(
    primary_category: str | None = Query(default=None, min_length=1, max_length=64),
    country_code: str | None = Query(default=None, min_length=2, max_length=2),
    primary_language: str | None = Query(default=None, min_length=1, max_length=16),
    is_active: bool | None = Query(default=None),
    is_synthetic: bool | None = Query(default=None),
    min_brand_safety_score: Decimal | None = Query(default=None, ge=0, le=1),
    search: str | None = Query(default=None, min_length=1, max_length=120),
    sort_by: CreatorSortBy = Query(default="display_name"),
    sort_order: SortOrder = Query(default="asc"),
    pagination: PaginationParams = Depends(get_pagination),
    db: Session = Depends(get_db),
) -> PageResponse[CreatorResponse]:
    """List canonical creators with filtering, deterministic sorting, and pagination."""
    category_val = require_non_blank("primary_category", primary_category)
    language_val = require_non_blank("primary_language", primary_language)
    search_val = require_non_blank("search", search)
    country_val = require_non_blank("country_code", country_code)

    filters = []
    if category_val is not None:
        filters.append(Creator.primary_category == category_val)
    if country_val is not None:
        normalized_country = country_val.upper()
        if not _COUNTRY_CODE_PATTERN.fullmatch(normalized_country):
            raise RequestValidationError(
                [
                    {
                        "loc": ("query", "country_code"),
                        "msg": "country_code must be a 2-letter ASCII ISO-3166 alpha-2 code.",
                        "type": "value_error",
                    }
                ]
            )
        filters.append(Creator.country_code == normalized_country)
    if language_val is not None:
        filters.append(Creator.primary_language == language_val)
    if is_active is not None:
        filters.append(Creator.is_active.is_(is_active))
    if is_synthetic is not None:
        filters.append(Creator.is_synthetic.is_(is_synthetic))
    if min_brand_safety_score is not None:
        filters.append(Creator.brand_safety_score >= min_brand_safety_score)
    if search_val is not None:
        escaped = f"%{escape_like(search_val)}%"
        filters.append(
            or_(
                Creator.display_name.ilike(escaped, escape="\\"),
                Creator.external_key.ilike(escaped, escape="\\"),
            )
        )

    total_stmt = select(func.count()).select_from(Creator)
    items_stmt = select(Creator)
    if filters:
        total_stmt = total_stmt.where(*filters)
        items_stmt = items_stmt.where(*filters)

    sort_col = _CREATOR_SORT_COLUMNS[sort_by]
    order_clauses = (
        (sort_col.asc(), Creator.id.asc())
        if sort_order == "asc"
        else (sort_col.desc(), Creator.id.desc())
    )
    if sort_by == "id":
        order_clauses = (sort_col.asc(),) if sort_order == "asc" else (sort_col.desc(),)

    total = int(db.scalar(total_stmt) or 0)
    rows = db.scalars(
        items_stmt.order_by(*order_clauses).offset(pagination.offset).limit(pagination.limit)
    ).all()

    return PageResponse[CreatorResponse](
        items=[CreatorResponse.model_validate(row) for row in rows],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get(
    "/{creator_id}",
    response_model=CreatorDetailResponse,
    summary="Get creator by ID",
)
def get_creator(
    creator_id: UUID,
    db: Session = Depends(get_db),
) -> CreatorDetailResponse:
    """Return a single creator with its linked platform profiles, or 404."""
    creator = db.scalar(
        select(Creator)
        .options(selectinload(Creator.profiles))
        .where(Creator.id == creator_id)
    )
    if creator is None:
        raise NotFoundError("Creator not found.")

    sorted_profiles = sorted(
        creator.profiles,
        key=lambda p: (p.platform, p.handle, str(p.id)),
    )
    payload = CreatorResponse.model_validate(creator).model_dump()
    payload["profiles"] = [
        CreatorPlatformProfileResponse.model_validate(profile) for profile in sorted_profiles
    ]
    return CreatorDetailResponse(**payload)


@router.post(
    "",
    response_model=CreatorResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a creator",
)
def create_creator(
    payload: CreatorCreate,
    db: Session = Depends(get_db),
    _admin: AuthenticatedPrincipal = Depends(require_admin),
) -> CreatorResponse:
    """Create a manual (non-synthetic) creator with server-owned ID and provenance."""
    creator = Creator(
        external_key=payload.external_key,
        display_name=payload.display_name,
        primary_category=payload.primary_category,
        country_code=payload.country_code,
        primary_language=payload.primary_language,
        brand_safety_score=payload.brand_safety_score,
        is_active=payload.is_active,
        is_synthetic=False,
        data_source="manual",
        seed_version=None,
    )
    db.add(creator)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            check_message="Creator values violate data integrity constraints.",
        ) from exc

    db.refresh(creator)
    return CreatorResponse.model_validate(creator)


@router.patch(
    "/{creator_id}",
    response_model=CreatorResponse,
    summary="Update a creator",
)
def update_creator(
    creator_id: UUID,
    payload: CreatorUpdate,
    db: Session = Depends(get_db),
    _admin: AuthenticatedPrincipal = Depends(require_admin),
) -> CreatorResponse:
    """Partially update mutable creator fields without changing external_key or provenance."""
    creator = db.get(Creator, creator_id)
    if creator is None:
        raise NotFoundError("Creator not found.")

    for field_name in payload.model_fields_set:
        setattr(creator, field_name, getattr(payload, field_name))

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            check_message="Creator values violate data integrity constraints.",
        ) from exc

    db.refresh(creator)
    return CreatorResponse.model_validate(creator)


@router.post(
    "/{creator_id}/deactivate",
    response_model=CreatorResponse,
    summary="Deactivate a creator",
)
def deactivate_creator(
    creator_id: UUID,
    db: Session = Depends(get_db),
    _admin: AuthenticatedPrincipal = Depends(require_admin),
) -> CreatorResponse:
    """Safely deactivate a creator (is_active=false) without deleting historical data."""
    creator = db.get(Creator, creator_id)
    if creator is None:
        raise NotFoundError("Creator not found.")

    if creator.is_active:
        creator.is_active = False
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise translate_integrity_error(exc) from exc
        db.refresh(creator)
    return CreatorResponse.model_validate(creator)


# ------------------------------------------------------------------------------
# CreatorPlatformProfiles (/api/v1/creators/{creator_id}/profiles & /creator-profiles)
# ------------------------------------------------------------------------------


@router.get(
    "/{creator_id}/profiles",
    response_model=PageResponse[CreatorPlatformProfileResponse],
    summary="List platform profiles for a creator",
)
def list_creator_profiles(
    creator_id: UUID,
    platform: PlatformLiteral | None = Query(default=None),
    niche: str | None = Query(default=None, min_length=1, max_length=64),
    tier: CreatorTierLiteral | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    is_verified_account: bool | None = Query(default=None),
    is_synthetic: bool | None = Query(default=None),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    sort_by: ProfileSortBy = Query(default="platform"),
    sort_order: SortOrder = Query(default="asc"),
    pagination: PaginationParams = Depends(get_pagination),
    db: Session = Depends(get_db),
) -> PageResponse[CreatorPlatformProfileResponse]:
    """List platform profiles belonging to a specific creator."""
    if db.scalar(select(Creator.id).where(Creator.id == creator_id)) is None:
        raise NotFoundError("Creator not found.")

    niche_val = require_non_blank("niche", niche)
    search_val = require_non_blank("search", search)

    filters = [CreatorPlatformProfile.creator_id == creator_id]
    if platform is not None:
        filters.append(CreatorPlatformProfile.platform == platform)
    if niche_val is not None:
        filters.append(CreatorPlatformProfile.niche == niche_val)
    if tier is not None:
        filters.append(CreatorPlatformProfile.tier == tier)
    if is_active is not None:
        filters.append(CreatorPlatformProfile.is_active.is_(is_active))
    if is_verified_account is not None:
        filters.append(CreatorPlatformProfile.is_verified_account.is_(is_verified_account))
    if is_synthetic is not None:
        filters.append(CreatorPlatformProfile.is_synthetic.is_(is_synthetic))
    if search_val is not None:
        escaped = f"%{escape_like(search_val)}%"
        filters.append(CreatorPlatformProfile.handle.ilike(escaped, escape="\\"))

    total_stmt = select(func.count()).select_from(CreatorPlatformProfile).where(*filters)
    items_stmt = select(CreatorPlatformProfile).where(*filters)

    sort_col = _PROFILE_SORT_COLUMNS[sort_by]
    order_clauses = (
        (sort_col.asc(), CreatorPlatformProfile.id.asc())
        if sort_order == "asc"
        else (sort_col.desc(), CreatorPlatformProfile.id.desc())
    )
    if sort_by == "id":
        order_clauses = (sort_col.asc(),) if sort_order == "asc" else (sort_col.desc(),)

    total = int(db.scalar(total_stmt) or 0)
    rows = db.scalars(
        items_stmt.order_by(*order_clauses).offset(pagination.offset).limit(pagination.limit)
    ).all()

    return PageResponse[CreatorPlatformProfileResponse](
        items=[CreatorPlatformProfileResponse.model_validate(row) for row in rows],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.post(
    "/{creator_id}/profiles",
    response_model=CreatorPlatformProfileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a platform profile for a creator",
)
def create_creator_profile(
    creator_id: UUID,
    payload: CreatorPlatformProfileCreate,
    db: Session = Depends(get_db),
    _admin: AuthenticatedPrincipal = Depends(require_admin),
) -> CreatorPlatformProfileResponse:
    """Create a manual platform profile attached to an existing creator."""
    if db.scalar(select(Creator.id).where(Creator.id == creator_id)) is None:
        raise NotFoundError("Creator not found.")

    profile = CreatorPlatformProfile(
        creator_id=creator_id,
        platform=payload.platform,
        handle=payload.handle,
        profile_url=payload.profile_url,
        niche=payload.niche,
        tier=payload.tier,
        estimated_fee_usd=payload.estimated_fee_usd,
        min_fee_usd=payload.min_fee_usd,
        max_fee_usd=payload.max_fee_usd,
        currency=payload.currency,
        is_verified_account=payload.is_verified_account,
        is_active=payload.is_active,
        is_synthetic=False,
        data_source="manual",
        seed_version=None,
    )
    db.add(profile)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            unique_message="A profile with this platform and handle already exists.",
            foreign_key_message="Referenced creator does not exist.",
            check_message="Profile values violate data integrity constraints.",
        ) from exc

    db.refresh(profile)
    return CreatorPlatformProfileResponse.model_validate(profile)


@profiles_router.get(
    "/{profile_id}",
    response_model=CreatorPlatformProfileResponse,
    summary="Get creator platform profile by ID",
)
def get_creator_profile(
    profile_id: UUID,
    db: Session = Depends(get_db),
) -> CreatorPlatformProfileResponse:
    """Return a single platform profile by ID or 404."""
    profile = db.get(CreatorPlatformProfile, profile_id)
    if profile is None:
        raise NotFoundError("Creator platform profile not found.")
    return CreatorPlatformProfileResponse.model_validate(profile)


@profiles_router.patch(
    "/{profile_id}",
    response_model=CreatorPlatformProfileResponse,
    summary="Update a creator platform profile",
)
def update_creator_profile(
    profile_id: UUID,
    payload: CreatorPlatformProfileUpdate,
    db: Session = Depends(get_db),
    _admin: AuthenticatedPrincipal = Depends(require_admin),
) -> CreatorPlatformProfileResponse:
    """Partially update mutable platform profile fields while enforcing fee bounds."""
    profile = db.get(CreatorPlatformProfile, profile_id)
    if profile is None:
        raise NotFoundError("Creator platform profile not found.")

    effective_min = (
        payload.min_fee_usd if "min_fee_usd" in payload.model_fields_set else profile.min_fee_usd
    )
    effective_max = (
        payload.max_fee_usd if "max_fee_usd" in payload.model_fields_set else profile.max_fee_usd
    )
    if effective_min is not None and effective_max is not None and effective_min > effective_max:
        raise RequestValidationError(
            [
                {
                    "loc": ("body", "min_fee_usd"),
                    "msg": "min_fee_usd cannot exceed max_fee_usd.",
                    "type": "value_error",
                }
            ]
        )

    for field_name in payload.model_fields_set:
        setattr(profile, field_name, getattr(payload, field_name))

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            unique_message="A profile with this platform and handle already exists.",
            check_message="Profile values violate data integrity constraints.",
        ) from exc

    db.refresh(profile)
    return CreatorPlatformProfileResponse.model_validate(profile)


@profiles_router.post(
    "/{profile_id}/deactivate",
    response_model=CreatorPlatformProfileResponse,
    summary="Deactivate a creator platform profile",
)
def deactivate_creator_profile(
    profile_id: UUID,
    db: Session = Depends(get_db),
    _admin: AuthenticatedPrincipal = Depends(require_admin),
) -> CreatorPlatformProfileResponse:
    """Safely deactivate a platform profile (is_active=false) without deleting history."""
    profile = db.get(CreatorPlatformProfile, profile_id)
    if profile is None:
        raise NotFoundError("Creator platform profile not found.")

    if profile.is_active:
        profile.is_active = False
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise translate_integrity_error(exc) from exc
        db.refresh(profile)
    return CreatorPlatformProfileResponse.model_validate(profile)
