"""CampaignParticipation and immutable CampaignResult API endpoints (M2.7 Stage 3)."""

from __future__ import annotations

from datetime import datetime, time, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.exceptions import RequestValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.auth_deps import (
    AuthenticatedPrincipal,
    assert_brand_access,
    get_current_principal,
)
from app.api.v1.dependencies import get_pagination, translate_integrity_error
from app.core.errors import ConflictError, NotFoundError
from app.db.dependencies import get_db
from app.db.models import (
    Campaign,
    CampaignParticipation,
    CampaignResult,
    Creator,
    CreatorMetricSnapshot,
    CreatorPlatformProfile,
)
from app.schemas.common import PageResponse, PaginationParams
from app.schemas.domain import (
    AttributionModelLiteral,
    CampaignResultCreate,
    CampaignResultResponse,
    ContentFormatLiteral,
    MeasurementWindowLiteral,
    ParticipationCreate,
    ParticipationResponse,
    ParticipationSortBy,
    ParticipationStatusLiteral,
    ParticipationUpdate,
    ResultSortBy,
    SortOrder,
)

participations_router = APIRouter(
    prefix="/campaigns",
    tags=["campaign-participations"],
    dependencies=[Depends(get_current_principal)],
)
participation_items_router = APIRouter(
    prefix="/campaign-participations",
    tags=["campaign-participations"],
    dependencies=[Depends(get_current_principal)],
)
results_router = APIRouter(
    tags=["campaign-results"],
    dependencies=[Depends(get_current_principal)],
)

_PARTICIPATION_SORT_COLUMNS = {
    "agreed_fee_usd": CampaignParticipation.agreed_fee_usd,
    "created_at": CampaignParticipation.created_at,
    "id": CampaignParticipation.id,
}
_RESULT_SORT_COLUMNS = {
    "measured_at": CampaignResult.measured_at,
    "impressions": CampaignResult.impressions,
    "conversions": CampaignResult.conversions,
    "attributed_revenue_usd": CampaignResult.attributed_revenue_usd,
    "id": CampaignResult.id,
}


def _ensure_utc(value: datetime) -> datetime:
    """Attach UTC to tz-naive SQLite round-trip datetimes or convert aware ones to UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _require_query_utc(field: str, value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise RequestValidationError(
            [
                {
                    "loc": ("query", field),
                    "msg": "Timestamp filter must include a timezone offset (e.g. 'Z' or '+00:00').",
                    "type": "value_error",
                }
            ]
        )
    return value.astimezone(timezone.utc)


def _campaign_start_utc(campaign: Campaign) -> datetime:
    return datetime.combine(campaign.start_date, time.min, tzinfo=timezone.utc)


def _validation_error(loc: tuple[str, str], msg: str) -> RequestValidationError:
    return RequestValidationError([{"loc": loc, "msg": msg, "type": "value_error"}])


# ------------------------------------------------------------------------------
# CampaignParticipations
# ------------------------------------------------------------------------------


@participations_router.get(
    "/{campaign_id}/participations",
    response_model=PageResponse[ParticipationResponse],
    summary="List participations for a campaign",
)
def list_campaign_participations(
    campaign_id: UUID,
    status_filter: ParticipationStatusLiteral | None = Query(default=None, alias="status"),
    creator_id: UUID | None = Query(default=None),
    profile_id: UUID | None = Query(default=None),
    content_format: ContentFormatLiteral | None = Query(default=None),
    is_exclusive: bool | None = Query(default=None),
    is_synthetic: bool | None = Query(default=None),
    sort_by: ParticipationSortBy = Query(default="created_at"),
    sort_order: SortOrder = Query(default="asc"),
    pagination: PaginationParams = Depends(get_pagination),
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> PageResponse[ParticipationResponse]:
    """List creator participations belonging to a campaign."""
    camp_brand = db.scalar(select(Campaign.brand_id).where(Campaign.id == campaign_id))
    if camp_brand is None:
        raise NotFoundError("Campaign not found.")
    assert_brand_access(principal, camp_brand)

    filters = [CampaignParticipation.campaign_id == campaign_id]
    if status_filter is not None:
        filters.append(CampaignParticipation.status == status_filter)
    if creator_id is not None:
        filters.append(CampaignParticipation.creator_id == creator_id)
    if profile_id is not None:
        filters.append(CampaignParticipation.profile_id == profile_id)
    if content_format is not None:
        filters.append(CampaignParticipation.content_format == content_format)
    if is_exclusive is not None:
        filters.append(CampaignParticipation.is_exclusive.is_(is_exclusive))
    if is_synthetic is not None:
        filters.append(CampaignParticipation.is_synthetic.is_(is_synthetic))

    total_stmt = select(func.count()).select_from(CampaignParticipation).where(*filters)
    items_stmt = select(CampaignParticipation).where(*filters)

    sort_col = _PARTICIPATION_SORT_COLUMNS[sort_by]
    order_clauses = (
        (sort_col.asc(), CampaignParticipation.id.asc())
        if sort_order == "asc"
        else (sort_col.desc(), CampaignParticipation.id.desc())
    )
    if sort_by == "id":
        order_clauses = (sort_col.asc(),) if sort_order == "asc" else (sort_col.desc(),)

    total = int(db.scalar(total_stmt) or 0)
    rows = db.scalars(
        items_stmt.order_by(*order_clauses).offset(pagination.offset).limit(pagination.limit)
    ).all()

    return PageResponse[ParticipationResponse](
        items=[ParticipationResponse.model_validate(row) for row in rows],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@participations_router.post(
    "/{campaign_id}/participations",
    response_model=ParticipationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a campaign participation",
)
def create_campaign_participation(
    campaign_id: UUID,
    payload: ParticipationCreate,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> ParticipationResponse:
    """Link an active creator and active profile to a campaign with baseline temporal validation.

    Acquires PostgreSQL ``FOR SHARE`` row locks in deterministic order
    (Campaign -> Creator -> CreatorPlatformProfile) so concurrent deactivation
    or campaign ``start_date`` edits cannot race past validation.
    """
    campaign = db.scalar(
        select(Campaign).where(Campaign.id == campaign_id).with_for_update(read=True)
    )
    if campaign is None:
        db.rollback()
        raise NotFoundError("Campaign not found.")
    if principal.auth_enforced and principal.role == "brand" and principal.brand_id != campaign.brand_id:
        db.rollback()
        assert_brand_access(principal, campaign.brand_id)

    creator = db.scalar(
        select(Creator).where(Creator.id == payload.creator_id).with_for_update(read=True)
    )
    if creator is None:
        db.rollback()
        raise NotFoundError("Creator not found.")

    profile = db.scalar(
        select(CreatorPlatformProfile)
        .where(CreatorPlatformProfile.id == payload.profile_id)
        .with_for_update(read=True)
    )
    if profile is None:
        db.rollback()
        raise NotFoundError("Creator platform profile not found.")

    # Verify ownership before checking active status so mismatched IDs never
    # disclose another creator's profile deactivation state.
    if profile.creator_id != payload.creator_id:
        db.rollback()
        raise _validation_error(
            ("body", "profile_id"),
            "profile_id must belong to the specified creator_id.",
        )

    if not creator.is_active:
        db.rollback()
        raise ConflictError("Inactive creator cannot be added to a campaign.")
    if not profile.is_active:
        db.rollback()
        raise ConflictError("Inactive creator platform profile cannot be added to a campaign.")

    if payload.baseline_snapshot_id is not None:
        snapshot = db.get(CreatorMetricSnapshot, payload.baseline_snapshot_id)
        if snapshot is None:
            db.rollback()
            raise NotFoundError("Baseline metric snapshot not found.")
        if snapshot.profile_id != payload.profile_id:
            db.rollback()
            raise _validation_error(
                ("body", "baseline_snapshot_id"),
                "baseline_snapshot_id must belong to the specified profile_id.",
            )
        if _ensure_utc(snapshot.captured_at) > _campaign_start_utc(campaign):
            db.rollback()
            raise _validation_error(
                ("body", "baseline_snapshot_id"),
                "Baseline snapshot captured_at cannot be after campaign start_date (UTC).",
            )

    participation = CampaignParticipation(
        campaign_id=campaign_id,
        creator_id=payload.creator_id,
        profile_id=payload.profile_id,
        baseline_snapshot_id=payload.baseline_snapshot_id,
        status=payload.status,
        agreed_fee_usd=payload.agreed_fee_usd,
        deliverables_count=payload.deliverables_count,
        content_format=payload.content_format,
        is_exclusive=payload.is_exclusive,
        currency=payload.currency,
        is_synthetic=False,
        data_source="manual",
        seed_version=None,
    )
    db.add(participation)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            unique_message="This creator already participates in the campaign.",
            foreign_key_message="Participation references invalid or mismatched related records.",
            check_message="Participation values violate data integrity constraints.",
        ) from exc

    db.refresh(participation)
    return ParticipationResponse.model_validate(participation)


@participation_items_router.get(
    "/{participation_id}",
    response_model=ParticipationResponse,
    summary="Get campaign participation by ID",
)
def get_participation(
    participation_id: UUID,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> ParticipationResponse:
    """Return a single campaign participation or 404."""
    participation = db.get(CampaignParticipation, participation_id)
    if participation is None:
        raise NotFoundError("Campaign participation not found.")
    camp_brand = db.scalar(select(Campaign.brand_id).where(Campaign.id == participation.campaign_id))
    if camp_brand is not None:
        assert_brand_access(principal, camp_brand)
    return ParticipationResponse.model_validate(participation)


@participation_items_router.patch(
    "/{participation_id}",
    response_model=ParticipationResponse,
    summary="Update campaign participation status or terms",
)
def update_participation(
    participation_id: UUID,
    payload: ParticipationUpdate,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> ParticipationResponse:
    """Partially update mutable participation fields (FK identity fields are immutable)."""
    participation = db.get(CampaignParticipation, participation_id)
    if participation is None:
        raise NotFoundError("Campaign participation not found.")
    camp_brand = db.scalar(select(Campaign.brand_id).where(Campaign.id == participation.campaign_id))
    if camp_brand is not None:
        assert_brand_access(principal, camp_brand)

    for field_name in payload.model_fields_set:
        setattr(participation, field_name, getattr(payload, field_name))

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            check_message="Participation values violate data integrity constraints.",
        ) from exc

    db.refresh(participation)
    return ParticipationResponse.model_validate(participation)


@participation_items_router.delete(
    "/{participation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a campaign participation without results",
)
def delete_participation(
    participation_id: UUID,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> Response:
    """Lock the participation row, verify no results exist, then Core-delete atomically."""
    try:
        row = db.execute(
            select(CampaignParticipation.id, CampaignParticipation.campaign_id)
            .where(CampaignParticipation.id == participation_id)
            .with_for_update()
        ).one_or_none()
        if row is None:
            db.rollback()
            raise NotFoundError("Campaign participation not found.")
        camp_brand = db.scalar(select(Campaign.brand_id).where(Campaign.id == row.campaign_id))
        if camp_brand is not None and principal.auth_enforced and principal.role == "brand" and principal.brand_id != camp_brand:
            db.rollback()
            assert_brand_access(principal, camp_brand)

        has_result = db.scalar(
            select(CampaignResult.id)
            .where(CampaignResult.participation_id == participation_id)
            .limit(1)
        )
        if has_result is not None:
            db.rollback()
            raise ConflictError(
                "Cannot delete participation because it has existing campaign results."
            )

        db.execute(
            delete(CampaignParticipation).where(CampaignParticipation.id == participation_id)
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            foreign_key_message=(
                "Cannot delete participation because it is referenced by existing records."
            ),
        ) from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------------------
# CampaignResults (immutable)
# ------------------------------------------------------------------------------


def _list_results(
    *,
    base_filters: list,
    measurement_window: MeasurementWindowLiteral | None,
    is_final: bool | None,
    attribution_model: AttributionModelLiteral | None,
    measured_from: datetime | None,
    measured_to: datetime | None,
    is_synthetic: bool | None,
    sort_by: ResultSortBy,
    sort_order: SortOrder,
    pagination: PaginationParams,
    db: Session,
    join_participation: bool = False,
) -> PageResponse[CampaignResultResponse]:
    from_utc = _require_query_utc("measured_from", measured_from)
    to_utc = _require_query_utc("measured_to", measured_to)
    if from_utc is not None and to_utc is not None and to_utc < from_utc:
        raise _validation_error(
            ("query", "measured_to"),
            "measured_to cannot be earlier than measured_from.",
        )

    filters = list(base_filters)
    if measurement_window is not None:
        filters.append(CampaignResult.measurement_window == measurement_window)
    if is_final is not None:
        filters.append(CampaignResult.is_final.is_(is_final))
    if attribution_model is not None:
        filters.append(CampaignResult.attribution_model == attribution_model)
    if from_utc is not None:
        filters.append(CampaignResult.measured_at >= from_utc)
    if to_utc is not None:
        filters.append(CampaignResult.measured_at <= to_utc)
    if is_synthetic is not None:
        filters.append(CampaignResult.is_synthetic.is_(is_synthetic))

    total_stmt = select(func.count()).select_from(CampaignResult)
    items_stmt = select(CampaignResult)
    if join_participation:
        total_stmt = total_stmt.join(
            CampaignParticipation,
            CampaignResult.participation_id == CampaignParticipation.id,
        )
        items_stmt = items_stmt.join(
            CampaignParticipation,
            CampaignResult.participation_id == CampaignParticipation.id,
        )

    total_stmt = total_stmt.where(*filters)
    items_stmt = items_stmt.where(*filters)

    sort_col = _RESULT_SORT_COLUMNS[sort_by]
    order_clauses = (
        (sort_col.asc(), CampaignResult.id.asc())
        if sort_order == "asc"
        else (sort_col.desc(), CampaignResult.id.desc())
    )
    if sort_by == "id":
        order_clauses = (sort_col.asc(),) if sort_order == "asc" else (sort_col.desc(),)

    total = int(db.scalar(total_stmt) or 0)
    rows = db.scalars(
        items_stmt.order_by(*order_clauses).offset(pagination.offset).limit(pagination.limit)
    ).all()

    return PageResponse[CampaignResultResponse](
        items=[CampaignResultResponse.model_validate(row) for row in rows],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@results_router.get(
    "/campaign-participations/{participation_id}/results",
    response_model=PageResponse[CampaignResultResponse],
    summary="List immutable results for a campaign participation",
)
def list_participation_results(
    participation_id: UUID,
    measurement_window: MeasurementWindowLiteral | None = Query(default=None),
    is_final: bool | None = Query(default=None),
    attribution_model: AttributionModelLiteral | None = Query(default=None),
    measured_from: datetime | None = Query(default=None),
    measured_to: datetime | None = Query(default=None),
    is_synthetic: bool | None = Query(default=None),
    sort_by: ResultSortBy = Query(default="measured_at"),
    sort_order: SortOrder = Query(default="asc"),
    pagination: PaginationParams = Depends(get_pagination),
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> PageResponse[CampaignResultResponse]:
    """List immutable outcome records belonging to a participation."""
    camp_brand = db.scalar(
        select(Campaign.brand_id)
        .join(CampaignParticipation, CampaignParticipation.campaign_id == Campaign.id)
        .where(CampaignParticipation.id == participation_id)
    )
    if camp_brand is None:
        raise NotFoundError("Campaign participation not found.")
    assert_brand_access(principal, camp_brand)

    return _list_results(
        base_filters=[CampaignResult.participation_id == participation_id],
        measurement_window=measurement_window,
        is_final=is_final,
        attribution_model=attribution_model,
        measured_from=measured_from,
        measured_to=measured_to,
        is_synthetic=is_synthetic,
        sort_by=sort_by,
        sort_order=sort_order,
        pagination=pagination,
        db=db,
    )


@results_router.get(
    "/campaigns/{campaign_id}/results",
    response_model=PageResponse[CampaignResultResponse],
    summary="List immutable results across a campaign",
)
def list_campaign_results(
    campaign_id: UUID,
    measurement_window: MeasurementWindowLiteral | None = Query(default=None),
    is_final: bool | None = Query(default=None),
    attribution_model: AttributionModelLiteral | None = Query(default=None),
    measured_from: datetime | None = Query(default=None),
    measured_to: datetime | None = Query(default=None),
    is_synthetic: bool | None = Query(default=None),
    sort_by: ResultSortBy = Query(default="measured_at"),
    sort_order: SortOrder = Query(default="asc"),
    pagination: PaginationParams = Depends(get_pagination),
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> PageResponse[CampaignResultResponse]:
    """List immutable outcome records across all participations in a campaign."""
    camp_brand = db.scalar(select(Campaign.brand_id).where(Campaign.id == campaign_id))
    if camp_brand is None:
        raise NotFoundError("Campaign not found.")
    assert_brand_access(principal, camp_brand)

    return _list_results(
        base_filters=[CampaignParticipation.campaign_id == campaign_id],
        measurement_window=measurement_window,
        is_final=is_final,
        attribution_model=attribution_model,
        measured_from=measured_from,
        measured_to=measured_to,
        is_synthetic=is_synthetic,
        sort_by=sort_by,
        sort_order=sort_order,
        pagination=pagination,
        db=db,
        join_participation=True,
    )


@results_router.post(
    "/campaign-participations/{participation_id}/results",
    response_model=CampaignResultResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record an immutable campaign result",
)
def create_participation_result(
    participation_id: UUID,
    payload: CampaignResultCreate,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> CampaignResultResponse:
    """Create an immutable manual outcome record measured on or after campaign start.

    Locks the parent ``Campaign`` row with ``FOR SHARE`` before validating
    ``measured_at`` against ``start_date`` so concurrent campaign date edits
    cannot invalidate the temporal check.
    """
    campaign_id = db.scalar(
        select(CampaignParticipation.campaign_id).where(
            CampaignParticipation.id == participation_id
        )
    )
    if campaign_id is None:
        db.rollback()
        raise NotFoundError("Campaign participation not found.")

    campaign = db.scalar(
        select(Campaign).where(Campaign.id == campaign_id).with_for_update(read=True)
    )
    if campaign is None:
        db.rollback()
        raise NotFoundError("Campaign not found.")
    if principal.auth_enforced and principal.role == "brand" and principal.brand_id != campaign.brand_id:
        db.rollback()
        assert_brand_access(principal, campaign.brand_id)

    if db.scalar(
        select(CampaignParticipation.id).where(CampaignParticipation.id == participation_id)
    ) is None:
        db.rollback()
        raise NotFoundError("Campaign participation not found.")

    if payload.measured_at < _campaign_start_utc(campaign):
        db.rollback()
        raise _validation_error(
            ("body", "measured_at"),
            "measured_at cannot be earlier than campaign start_date (UTC).",
        )

    result = CampaignResult(
        participation_id=participation_id,
        measurement_window=payload.measurement_window,
        is_final=payload.is_final,
        measured_at=payload.measured_at,
        attribution_model=payload.attribution_model,
        impressions=payload.impressions,
        reach=payload.reach,
        engagements=payload.engagements,
        clicks=payload.clicks,
        click_through_conversions=payload.click_through_conversions,
        view_through_conversions=payload.view_through_conversions,
        conversions=payload.conversions,
        attributed_revenue_usd=payload.attributed_revenue_usd,
        estimated_emv_usd=payload.estimated_emv_usd,
        currency=payload.currency,
        is_synthetic=False,
        data_source="manual",
        seed_version=None,
    )
    db.add(result)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            unique_message=(
                "A result for this participation and measurement_window already exists."
            ),
            foreign_key_message="Referenced campaign participation does not exist.",
            check_message="Campaign result values violate data integrity constraints.",
        ) from exc

    db.refresh(result)
    return CampaignResultResponse.model_validate(result)


@results_router.get(
    "/campaign-results/{result_id}",
    response_model=CampaignResultResponse,
    summary="Get campaign result by ID",
)
def get_campaign_result(
    result_id: UUID,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> CampaignResultResponse:
    """Return a single immutable campaign result or 404."""
    result = db.get(CampaignResult, result_id)
    if result is None:
        raise NotFoundError("Campaign result not found.")
    camp_brand = db.scalar(
        select(Campaign.brand_id)
        .join(CampaignParticipation, CampaignParticipation.campaign_id == Campaign.id)
        .where(CampaignParticipation.id == result.participation_id)
    )
    if camp_brand is not None:
        assert_brand_access(principal, camp_brand)
    return CampaignResultResponse.model_validate(result)
