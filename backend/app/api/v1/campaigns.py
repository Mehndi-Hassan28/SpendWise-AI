"""Campaign domain CRUD endpoints (M2.7 Stage 2)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.exceptions import RequestValidationError
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.auth_deps import (
    AuthenticatedPrincipal,
    assert_brand_access,
    get_current_principal,
)
from app.api.v1.dependencies import (
    escape_like,
    get_pagination,
    require_non_blank,
    translate_integrity_error,
)
from app.core.errors import ConflictError, NotFoundError
from app.db.dependencies import get_db
from app.db.models import Brand, Campaign, CampaignParticipation
from app.schemas.common import PageResponse, PaginationParams
from app.schemas.domain import (
    CampaignCreate,
    CampaignObjectiveLiteral,
    CampaignResponse,
    CampaignSortBy,
    CampaignStatusLiteral,
    CampaignUpdate,
    PlatformLiteral,
    SortOrder,
)

router = APIRouter(
    prefix="/campaigns",
    tags=["campaigns"],
    dependencies=[Depends(get_current_principal)],
)

_DELETABLE_STATUSES = ("draft", "planned")
_SORT_COLUMNS = {
    "start_date": Campaign.start_date,
    "name": Campaign.name,
    "budget_usd": Campaign.budget_usd,
    "created_at": Campaign.created_at,
    "id": Campaign.id,
}


@router.get(
    "",
    response_model=PageResponse[CampaignResponse],
    summary="List campaigns",
    description="Return a deterministically ordered, paginated list of campaigns with optional filters.",
)
def list_campaigns(
    brand_id: UUID | None = Query(default=None),
    status_filter: CampaignStatusLiteral | None = Query(default=None, alias="status"),
    objective: CampaignObjectiveLiteral | None = Query(default=None),
    target_category: str | None = Query(default=None, min_length=1, max_length=64),
    target_region: str | None = Query(default=None, min_length=1, max_length=64),
    target_platform: PlatformLiteral | None = Query(default=None),
    start_date_from: date | None = Query(default=None),
    start_date_to: date | None = Query(default=None),
    is_synthetic: bool | None = Query(default=None),
    search: str | None = Query(default=None, min_length=1, max_length=160),
    sort_by: CampaignSortBy = Query(default="start_date"),
    sort_order: SortOrder = Query(default="desc"),
    pagination: PaginationParams = Depends(get_pagination),
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> PageResponse[CampaignResponse]:
    """List campaigns with filtering, deterministic sorting, and offset pagination."""
    category_val = require_non_blank("target_category", target_category)
    region_val = require_non_blank("target_region", target_region)
    search_val = require_non_blank("search", search)

    if start_date_from is not None and start_date_to is not None and start_date_to < start_date_from:
        raise RequestValidationError(
            [
                {
                    "loc": ("query", "start_date_to"),
                    "msg": "start_date_to cannot be earlier than start_date_from.",
                    "type": "value_error",
                }
            ]
        )

    filters = []
    if brand_id is not None:
        assert_brand_access(principal, brand_id)
        filters.append(Campaign.brand_id == brand_id)
    elif principal.auth_enforced and principal.role == "brand":
        filters.append(Campaign.brand_id == principal.brand_id)
    if status_filter is not None:
        filters.append(Campaign.status == status_filter)
    if objective is not None:
        filters.append(Campaign.objective == objective)
    if category_val is not None:
        filters.append(Campaign.target_category == category_val)
    if region_val is not None:
        filters.append(Campaign.target_region == region_val)
    if target_platform is not None:
        filters.append(Campaign.target_platform == target_platform)
    if start_date_from is not None:
        filters.append(Campaign.start_date >= start_date_from)
    if start_date_to is not None:
        filters.append(Campaign.start_date <= start_date_to)
    if is_synthetic is not None:
        filters.append(Campaign.is_synthetic.is_(is_synthetic))
    if search_val is not None:
        escaped = f"%{escape_like(search_val)}%"
        filters.append(
            or_(
                Campaign.name.ilike(escaped, escape="\\"),
                Campaign.external_key.ilike(escaped, escape="\\"),
            )
        )

    total_stmt = select(func.count()).select_from(Campaign)
    items_stmt = select(Campaign)
    if filters:
        total_stmt = total_stmt.where(*filters)
        items_stmt = items_stmt.where(*filters)

    sort_col = _SORT_COLUMNS[sort_by]
    order_clauses = (
        (sort_col.asc(), Campaign.id.asc())
        if sort_order == "asc"
        else (sort_col.desc(), Campaign.id.desc())
    )
    if sort_by == "id":
        order_clauses = (sort_col.asc(),) if sort_order == "asc" else (sort_col.desc(),)

    total = int(db.scalar(total_stmt) or 0)
    rows = db.scalars(
        items_stmt.order_by(*order_clauses).offset(pagination.offset).limit(pagination.limit)
    ).all()

    return PageResponse[CampaignResponse](
        items=[CampaignResponse.model_validate(row) for row in rows],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get(
    "/{campaign_id}",
    response_model=CampaignResponse,
    summary="Get campaign by ID",
)
def get_campaign(
    campaign_id: UUID,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> CampaignResponse:
    """Return a single campaign or 404 if it does not exist."""
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise NotFoundError("Campaign not found.")
    assert_brand_access(principal, campaign.brand_id)
    return CampaignResponse.model_validate(campaign)


@router.post(
    "",
    response_model=CampaignResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a campaign",
)
def create_campaign(
    payload: CampaignCreate,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> CampaignResponse:
    """Create a manual (non-synthetic) campaign linked to an existing brand."""
    assert_brand_access(principal, payload.brand_id)
    effective_brand_id = (
        principal.brand_id
        if principal.auth_enforced and principal.role == "brand" and principal.brand_id is not None
        else payload.brand_id
    )
    if db.scalar(select(Brand.id).where(Brand.id == effective_brand_id)) is None:
        raise NotFoundError("Brand not found.")

    campaign = Campaign(
        brand_id=effective_brand_id,
        external_key=payload.external_key,
        name=payload.name,
        objective=payload.objective,
        status=payload.status,
        target_category=payload.target_category,
        target_region=payload.target_region,
        target_platform=payload.target_platform,
        budget_usd=payload.budget_usd,
        risk_ceiling=payload.risk_ceiling,
        currency=payload.currency,
        start_date=payload.start_date,
        end_date=payload.end_date,
        notes=payload.notes,
        is_synthetic=False,
        data_source="manual",
        seed_version=None,
    )
    db.add(campaign)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            unique_message="A campaign with this external_key already exists.",
            foreign_key_message="Referenced brand does not exist.",
            check_message="Campaign values violate data integrity constraints.",
        ) from exc

    db.refresh(campaign)
    return CampaignResponse.model_validate(campaign)


@router.patch(
    "/{campaign_id}",
    response_model=CampaignResponse,
    summary="Update a campaign",
)
def update_campaign(
    campaign_id: UUID,
    payload: CampaignUpdate,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> CampaignResponse:
    """Partially update mutable campaign fields (brand_id and external_key are immutable)."""
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise NotFoundError("Campaign not found.")
    assert_brand_access(principal, campaign.brand_id)

    effective_start = (
        payload.start_date if "start_date" in payload.model_fields_set else campaign.start_date
    )
    effective_end = (
        payload.end_date if "end_date" in payload.model_fields_set else campaign.end_date
    )
    if effective_end < effective_start:
        raise RequestValidationError(
            [
                {
                    "loc": ("body", "end_date"),
                    "msg": "end_date cannot be earlier than start_date.",
                    "type": "value_error",
                }
            ]
        )

    for field_name in payload.model_fields_set:
        setattr(campaign, field_name, getattr(payload, field_name))

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            check_message="Campaign values violate data integrity constraints.",
        ) from exc

    db.refresh(campaign)
    return CampaignResponse.model_validate(campaign)


@router.delete(
    "/{campaign_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an empty draft or planned campaign",
)
def delete_campaign(
    campaign_id: UUID,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> Response:
    """Lock the campaign row, verify status/no participations, then Core-delete atomically."""
    try:
        row = db.execute(
            select(Campaign.id, Campaign.status, Campaign.brand_id)
            .where(Campaign.id == campaign_id)
            .with_for_update()
        ).one_or_none()
        if row is None:
            db.rollback()
            raise NotFoundError("Campaign not found.")
        if principal.auth_enforced and principal.role == "brand" and principal.brand_id != row.brand_id:
            db.rollback()
            assert_brand_access(principal, row.brand_id)
        if row.status not in _DELETABLE_STATUSES:
            db.rollback()
            raise ConflictError("Only draft or planned campaigns can be deleted.")

        has_participation = db.scalar(
            select(CampaignParticipation.id)
            .where(CampaignParticipation.campaign_id == campaign_id)
            .limit(1)
        )
        if has_participation is not None:
            db.rollback()
            raise ConflictError(
                "Cannot delete campaign because it has existing participations."
            )

        db.execute(delete(Campaign).where(Campaign.id == campaign_id))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            foreign_key_message=(
                "Cannot delete campaign because it is referenced by existing records."
            ),
        ) from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)
