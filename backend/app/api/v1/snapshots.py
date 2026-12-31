"""Append-only CreatorMetricSnapshot API endpoints (M2.7 Stage 3)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.exceptions import RequestValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.auth_deps import (
    AuthenticatedPrincipal,
    get_current_principal,
    require_admin,
)
from app.api.v1.dependencies import get_pagination, translate_integrity_error
from app.core.errors import NotFoundError
from app.db.dependencies import get_db
from app.db.models import CreatorMetricSnapshot, CreatorPlatformProfile
from app.schemas.common import PageResponse, PaginationParams
from app.schemas.domain import (
    MetricSnapshotCreate,
    MetricSnapshotResponse,
    SnapshotSortBy,
    SortOrder,
)

snapshots_router = APIRouter(
    prefix="/creator-profiles",
    tags=["creator-metric-snapshots"],
    dependencies=[Depends(get_current_principal)],
)
snapshot_items_router = APIRouter(
    prefix="/creator-metric-snapshots",
    tags=["creator-metric-snapshots"],
    dependencies=[Depends(get_current_principal)],
)

_SORT_COLUMNS = {
    "captured_at": CreatorMetricSnapshot.captured_at,
    "followers_count": CreatorMetricSnapshot.followers_count,
    "engagement_rate": CreatorMetricSnapshot.engagement_rate,
    "id": CreatorMetricSnapshot.id,
}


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


@snapshots_router.get(
    "/{profile_id}/snapshots",
    response_model=PageResponse[MetricSnapshotResponse],
    summary="List metric snapshots for a creator platform profile",
)
def list_profile_snapshots(
    profile_id: UUID,
    captured_from: datetime | None = Query(default=None),
    captured_to: datetime | None = Query(default=None),
    suspicious_spike_flag: bool | None = Query(default=None),
    is_synthetic: bool | None = Query(default=None),
    sort_by: SnapshotSortBy = Query(default="captured_at"),
    sort_order: SortOrder = Query(default="desc"),
    pagination: PaginationParams = Depends(get_pagination),
    db: Session = Depends(get_db),
) -> PageResponse[MetricSnapshotResponse]:
    """List append-only metric snapshots belonging to a platform profile."""
    if db.scalar(select(CreatorPlatformProfile.id).where(CreatorPlatformProfile.id == profile_id)) is None:
        raise NotFoundError("Creator platform profile not found.")

    from_utc = _require_query_utc("captured_from", captured_from)
    to_utc = _require_query_utc("captured_to", captured_to)
    if from_utc is not None and to_utc is not None and to_utc < from_utc:
        raise RequestValidationError(
            [
                {
                    "loc": ("query", "captured_to"),
                    "msg": "captured_to cannot be earlier than captured_from.",
                    "type": "value_error",
                }
            ]
        )

    filters = [CreatorMetricSnapshot.profile_id == profile_id]
    if from_utc is not None:
        filters.append(CreatorMetricSnapshot.captured_at >= from_utc)
    if to_utc is not None:
        filters.append(CreatorMetricSnapshot.captured_at <= to_utc)
    if suspicious_spike_flag is not None:
        filters.append(CreatorMetricSnapshot.suspicious_spike_flag.is_(suspicious_spike_flag))
    if is_synthetic is not None:
        filters.append(CreatorMetricSnapshot.is_synthetic.is_(is_synthetic))

    total_stmt = select(func.count()).select_from(CreatorMetricSnapshot).where(*filters)
    items_stmt = select(CreatorMetricSnapshot).where(*filters)

    sort_col = _SORT_COLUMNS[sort_by]
    order_clauses = (
        (sort_col.asc(), CreatorMetricSnapshot.id.asc())
        if sort_order == "asc"
        else (sort_col.desc(), CreatorMetricSnapshot.id.desc())
    )
    if sort_by == "id":
        order_clauses = (sort_col.asc(),) if sort_order == "asc" else (sort_col.desc(),)

    total = int(db.scalar(total_stmt) or 0)
    rows = db.scalars(
        items_stmt.order_by(*order_clauses).offset(pagination.offset).limit(pagination.limit)
    ).all()

    return PageResponse[MetricSnapshotResponse](
        items=[MetricSnapshotResponse.model_validate(row) for row in rows],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@snapshots_router.post(
    "/{profile_id}/snapshots",
    response_model=MetricSnapshotResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Append a metric snapshot for a creator platform profile",
)
def create_profile_snapshot(
    profile_id: UUID,
    payload: MetricSnapshotCreate,
    db: Session = Depends(get_db),
    _admin: AuthenticatedPrincipal = Depends(require_admin),
) -> MetricSnapshotResponse:
    """Append an immutable manual metric snapshot for an existing platform profile."""
    if db.scalar(select(CreatorPlatformProfile.id).where(CreatorPlatformProfile.id == profile_id)) is None:
        raise NotFoundError("Creator platform profile not found.")

    snapshot = CreatorMetricSnapshot(
        profile_id=profile_id,
        captured_at=payload.captured_at,
        followers_count=payload.followers_count,
        follower_growth_rate_30d=payload.follower_growth_rate_30d,
        avg_views=payload.avg_views,
        avg_likes=payload.avg_likes,
        avg_comments=payload.avg_comments,
        avg_shares=payload.avg_shares,
        engagement_rate=payload.engagement_rate,
        posts_last_30d=payload.posts_last_30d,
        engagement_volatility=payload.engagement_volatility,
        audience_authenticity_score=payload.audience_authenticity_score,
        suspicious_spike_flag=payload.suspicious_spike_flag,
        audience_summary=payload.audience_summary,
        is_synthetic=False,
        data_source="manual",
        seed_version=None,
    )
    db.add(snapshot)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise translate_integrity_error(
            exc,
            unique_message="A metric snapshot for this profile and captured_at already exists.",
            foreign_key_message="Referenced creator platform profile does not exist.",
            check_message="Metric snapshot values violate data integrity constraints.",
        ) from exc

    db.refresh(snapshot)
    return MetricSnapshotResponse.model_validate(snapshot)


@snapshot_items_router.get(
    "/{snapshot_id}",
    response_model=MetricSnapshotResponse,
    summary="Get creator metric snapshot by ID",
)
def get_metric_snapshot(
    snapshot_id: UUID,
    db: Session = Depends(get_db),
) -> MetricSnapshotResponse:
    """Return a single append-only metric snapshot or 404."""
    snapshot = db.get(CreatorMetricSnapshot, snapshot_id)
    if snapshot is None:
        raise NotFoundError("Creator metric snapshot not found.")
    return MetricSnapshotResponse.model_validate(snapshot)
