"""Brand domain CRUD endpoints (M2.7 Stage 1)."""

from __future__ import annotations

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
    require_admin,
)
from app.api.v1.dependencies import get_pagination, translate_integrity_error
from app.core.errors import NotFoundError
from app.db.dependencies import get_db
from app.db.models import Brand
from app.schemas.common import PageResponse, PaginationParams
from app.schemas.domain import (
    BrandCreate,
    BrandResponse,
    BrandSafetyTierLiteral,
    BrandSortBy,
    BrandUpdate,
    SortOrder,
)

router = APIRouter(
    prefix="/brands",
    tags=["brands"],
    dependencies=[Depends(get_current_principal)],
)

_SORT_COLUMNS = {
    "name": Brand.name,
    "created_at": Brand.created_at,
    "id": Brand.id,
}


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _require_non_blank(field: str, value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        raise RequestValidationError(
            [
                {
                    "loc": ("query", field),
                    "msg": "Filter value must not be blank.",
                    "type": "value_error",
                }
            ]
        )
    return stripped


@router.get(
    "",
    response_model=PageResponse[BrandResponse],
    summary="List brands",
    description="Return a deterministically ordered, paginated list of brands with optional filters.",
)
def list_brands(
    industry: str | None = Query(default=None, min_length=1, max_length=64),
    primary_region: str | None = Query(default=None, min_length=1, max_length=64),
    brand_safety_tier: BrandSafetyTierLiteral | None = Query(default=None),
    is_synthetic: bool | None = Query(default=None),
    search: str | None = Query(default=None, min_length=1, max_length=120),
    sort_by: BrandSortBy = Query(default="name"),
    sort_order: SortOrder = Query(default="asc"),
    pagination: PaginationParams = Depends(get_pagination),
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> PageResponse[BrandResponse]:
    """List brands with filtering, sorting, and offset pagination."""
    industry_val = _require_non_blank("industry", industry)
    primary_region_val = _require_non_blank("primary_region", primary_region)
    search_val = _require_non_blank("search", search)

    filters = []
    if principal.auth_enforced and principal.role == "brand":
        filters.append(Brand.id == principal.brand_id)
    if industry_val is not None:
        filters.append(Brand.industry == industry_val)
    if primary_region_val is not None:
        filters.append(Brand.primary_region == primary_region_val)
    if brand_safety_tier is not None:
        filters.append(Brand.brand_safety_tier == brand_safety_tier)
    if is_synthetic is not None:
        filters.append(Brand.is_synthetic.is_(is_synthetic))
    if search_val is not None:
        escaped = f"%{_escape_like(search_val)}%"
        filters.append(
            or_(
                Brand.name.ilike(escaped, escape="\\"),
                Brand.slug.ilike(escaped, escape="\\"),
            )
        )

    total_stmt = select(func.count()).select_from(Brand)
    items_stmt = select(Brand)
    if filters:
        total_stmt = total_stmt.where(*filters)
        items_stmt = items_stmt.where(*filters)

    sort_col = _SORT_COLUMNS[sort_by]
    order_clauses = (
        (sort_col.asc(), Brand.id.asc())
        if sort_order == "asc"
        else (sort_col.desc(), Brand.id.desc())
    )
    if sort_by == "id":
        order_clauses = (sort_col.asc(),) if sort_order == "asc" else (sort_col.desc(),)

    total = int(db.scalar(total_stmt) or 0)
    rows = db.scalars(
        items_stmt.order_by(*order_clauses).offset(pagination.offset).limit(pagination.limit)
    ).all()

    return PageResponse[BrandResponse](
        items=[BrandResponse.model_validate(row) for row in rows],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get(
    "/{brand_id}",
    response_model=BrandResponse,
    summary="Get brand by ID",
)
def get_brand(
    brand_id: UUID,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> BrandResponse:
    """Return a single brand or 404 if it does not exist."""
    assert_brand_access(principal, brand_id)
    brand = db.get(Brand, brand_id)
    if brand is None:
        raise NotFoundError("Brand not found.")
    return BrandResponse.model_validate(brand)


@router.post(
    "",
    response_model=BrandResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a brand",
)
def create_brand(
    payload: BrandCreate,
    db: Session = Depends(get_db),
    _admin: AuthenticatedPrincipal = Depends(require_admin),
) -> BrandResponse:
    """Create a manual (non-synthetic) brand with server-owned ID and timestamps."""
    brand = Brand(
        name=payload.name,
        slug=payload.slug,
        industry=payload.industry,
        primary_region=payload.primary_region,
        brand_safety_tier=payload.brand_safety_tier,
        typical_monthly_budget_usd=payload.typical_monthly_budget_usd,
        currency=payload.currency,
        is_synthetic=False,
        data_source="manual",
        seed_version=None,
    )
    db.add(brand)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            unique_message="A brand with this slug already exists.",
            check_message="Brand values violate data integrity constraints.",
        ) from exc

    db.refresh(brand)
    return BrandResponse.model_validate(brand)


@router.patch(
    "/{brand_id}",
    response_model=BrandResponse,
    summary="Update a brand",
)
def update_brand(
    brand_id: UUID,
    payload: BrandUpdate,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> BrandResponse:
    """Partially update mutable brand fields without modifying ID or provenance."""
    assert_brand_access(principal, brand_id)
    brand = db.get(Brand, brand_id)
    if brand is None:
        raise NotFoundError("Brand not found.")

    for field_name in payload.model_fields_set:
        setattr(brand, field_name, getattr(payload, field_name))

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            unique_message="A brand with this slug already exists.",
            check_message="Brand values violate data integrity constraints.",
        ) from exc

    db.refresh(brand)
    return BrandResponse.model_validate(brand)


@router.delete(
    "/{brand_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an unreferenced brand",
)
def delete_brand(
    brand_id: UUID,
    db: Session = Depends(get_db),
    _admin: AuthenticatedPrincipal = Depends(require_admin),
) -> Response:
    """Delete a brand via Core DELETE so DB ``ON DELETE RESTRICT`` is enforced directly."""
    try:
        result = db.execute(delete(Brand).where(Brand.id == brand_id))
        if (result.rowcount or 0) == 0:
            db.rollback()
            raise NotFoundError("Brand not found.")
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            foreign_key_message=(
                "Cannot delete brand because it is referenced by existing campaigns."
            ),
        ) from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)
