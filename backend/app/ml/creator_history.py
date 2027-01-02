"""Leakage-safe creator history and point-in-time snapshot enrichment."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Generator, Mapping, Sequence
from datetime import date, datetime, time, timezone
import math
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import (
    Campaign,
    CampaignParticipation,
    CampaignResult,
    Creator,
    CreatorMetricSnapshot,
    CreatorPlatformProfile,
)
from app.db.session import DatabaseConfigurationError, get_session_factory

HISTORICAL_CREATOR_FEATURES = (
    "historical_campaign_count",
    "historical_avg_engagement_rate",
    "historical_avg_ctr",
    "historical_avg_conversion_rate",
    "historical_avg_roas",
)

SNAPSHOT_FEATURES = (
    "followers",
    "follower_growth_rate_30d",
    "avg_views",
    "avg_likes",
    "avg_comments",
    "avg_shares",
    "engagement_rate",
    "posts_last_30d",
    "engagement_volatility",
    "audience_authenticity_score",
    "suspicious_spike_flag",
)


def missing_creator_history() -> dict[str, float | int | None]:
    """Represent history that could not be queried or had no reliable cutoff."""
    return {name: None for name in HISTORICAL_CREATOR_FEATURES}


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _as_utc_datetime(value: Any) -> datetime | None:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    # SQLite drops tzinfo on round-trip for DateTime(timezone=True) columns.
    # These ORM columns are UTC by contract, matching _ensure_utc in API code.
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _target_cutoff(value: date | datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value)
        except ValueError:
            return _as_utc_datetime(value)
    if isinstance(value, datetime):
        return _as_utc_datetime(value)
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    return None


def snapshot_is_cutoff_safe(
    captured_at: date | datetime | str | None,
    target_start: date | datetime | str | None,
) -> bool:
    """Return whether a baseline snapshot was available at campaign start."""
    cutoff = _target_cutoff(target_start)
    captured = _as_utc_datetime(captured_at)
    return cutoff is not None and captured is not None and captured <= cutoff


def _ratio(numerator: Any, denominator: Any) -> float | None:
    try:
        top = float(numerator)
        bottom = float(denominator)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(top) or not math.isfinite(bottom) or bottom <= 0:
        return None
    return top / bottom


def aggregate_creator_history(
    records: Sequence[Mapping[str, Any]],
    target_start: date | datetime | str | None,
    *,
    target_campaign_id: str | None = None,
) -> dict[str, float | int | None]:
    """Aggregate final results known strictly before the target campaign starts.

    If a prior final result lacks either timestamp needed to establish availability,
    the aggregate stays missing instead of treating that record as absent.
    """
    cutoff = _target_cutoff(target_start)
    if cutoff is None:
        return missing_creator_history()

    accepted: list[Mapping[str, Any]] = []
    for record in records:
        if not record.get("is_final"):
            continue
        campaign_id = record.get("campaign_id")
        if target_campaign_id is not None and str(campaign_id) == str(target_campaign_id):
            continue
        campaign_end = _as_date(record.get("campaign_end_date"))
        if campaign_end is None or campaign_end >= cutoff.date():
            continue

        measured_at = _as_utc_datetime(record.get("measured_at"))
        created_at = _as_utc_datetime(record.get("created_at"))
        if measured_at is None or created_at is None:
            return missing_creator_history()
        if measured_at < cutoff and created_at < cutoff:
            accepted.append(record)

    if not accepted:
        return {
            "historical_campaign_count": 0,
            "historical_avg_engagement_rate": None,
            "historical_avg_ctr": None,
            "historical_avg_conversion_rate": None,
            "historical_avg_roas": None,
        }

    engagement_rates = [
        _ratio(row.get("engagements"), row.get("impressions")) for row in accepted
    ]
    ctrs = [_ratio(row.get("clicks"), row.get("impressions")) for row in accepted]
    conversion_rates = [
        _ratio(row.get("conversions"), row.get("clicks")) for row in accepted
    ]
    roas_values = [
        _ratio(row.get("attributed_revenue_usd"), row.get("agreed_fee_usd"))
        for row in accepted
    ]

    def mean(values: Sequence[float | None]) -> float | None:
        present = [value for value in values if value is not None]
        return sum(present) / len(present) if present else None

    return {
        "historical_campaign_count": len(accepted),
        "historical_avg_engagement_rate": mean(engagement_rates),
        "historical_avg_ctr": mean(ctrs),
        "historical_avg_conversion_rate": mean(conversion_rates),
        "historical_avg_roas": mean(roas_values),
    }


def _creator_lookup(
    session: Session,
    identifiers: set[str],
) -> tuple[dict[str, Creator], dict[str, Creator]]:
    uuid_ids: set[UUID] = set()
    for identifier in identifiers:
        try:
            uuid_ids.add(UUID(identifier))
        except ValueError:
            pass
    filters = []
    if uuid_ids:
        filters.append(Creator.id.in_(uuid_ids))
    if identifiers:
        filters.append(Creator.external_key.in_(identifiers))
    creators = session.scalars(select(Creator).where(or_(*filters))).all() if filters else []
    by_uuid = {str(creator.id): creator for creator in creators}
    by_external = {creator.external_key: creator for creator in creators}
    return by_uuid, by_external


def _lookup_creator(
    identifier: str | None,
    by_uuid: Mapping[str, Creator],
    by_external: Mapping[str, Creator],
) -> Creator | None:
    if identifier is None:
        return None
    return by_uuid.get(identifier) or by_external.get(identifier)


def resolve_campaign_start(
    session: Session | None,
    *,
    explicit_start: date | datetime | None,
    campaign_id: str | None,
) -> date | datetime | None:
    """Use supplied campaign start or resolve an existing campaign external key."""
    if session is None or not campaign_id:
        return explicit_start
    try:
        campaign = session.scalar(select(Campaign).where(Campaign.external_key == campaign_id))
        return campaign.start_date if campaign is not None else explicit_start
    except SQLAlchemyError:
        session.rollback()
        return None


def enrich_creator_inputs(
    session: Session | None,
    creator_inputs: Sequence[Mapping[str, Any]],
    *,
    target_start: date | datetime | str | None,
    target_campaign_id: str | None = None,
) -> list[dict[str, Any]]:
    """Enrich prediction/optimizer feature rows from persisted history and snapshots."""
    enriched = [dict(item) for item in creator_inputs]
    cutoff = _target_cutoff(target_start)
    identifiers = {
        str(item["creator_id"])
        for item in enriched
        if item.get("creator_id") is not None
    }
    for item in enriched:
        item.update(missing_creator_history())

    if cutoff is None:
        _clear_snapshots(enriched)
        return enriched
    if session is None:
        _preserve_cutoff_safe_snapshots(enriched, cutoff)
        return enriched
    if not identifiers:
        _clear_snapshots(enriched)
        return enriched

    snapshot_cutoff = cutoff
    for item in enriched:
        item.update({name: None for name in SNAPSHOT_FEATURES})

    by_uuid, by_external = _creator_lookup(session, identifiers)
    creators_by_input = {
        identifier: _lookup_creator(identifier, by_uuid, by_external)
        for identifier in identifiers
    }
    creator_ids = {creator.id for creator in creators_by_input.values() if creator is not None}
    rows = (
        session.execute(
            select(
                CampaignParticipation.creator_id,
                Campaign.external_key,
                Campaign.end_date,
                CampaignResult.is_final,
                CampaignResult.measured_at,
                CampaignResult.created_at,
                CampaignResult.impressions,
                CampaignResult.engagements,
                CampaignResult.clicks,
                CampaignResult.conversions,
                CampaignResult.attributed_revenue_usd,
                CampaignParticipation.agreed_fee_usd,
            )
            .join(Campaign, Campaign.id == CampaignParticipation.campaign_id)
            .join(CampaignResult, CampaignResult.participation_id == CampaignParticipation.id)
            .where(CampaignParticipation.creator_id.in_(creator_ids))
        ).mappings().all()
        if creator_ids
        else []
    )

    rows_by_creator: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        creator_key = str(row["creator_id"])
        rows_by_creator[creator_key].append({
            "campaign_id": row["external_key"],
            "campaign_end_date": row["end_date"],
            "is_final": row["is_final"],
            "measured_at": row["measured_at"],
            "created_at": row["created_at"],
            "impressions": row["impressions"],
            "engagements": row["engagements"],
            "clicks": row["clicks"],
            "conversions": row["conversions"],
            "attributed_revenue_usd": row["attributed_revenue_usd"],
            "agreed_fee_usd": row["agreed_fee_usd"],
        })

    snapshot_by_creator: dict[tuple[str, str], CreatorMetricSnapshot | None] = {}
    profile_by_creator_platform: dict[tuple[str, str], CreatorPlatformProfile] = {}
    creators = {str(creator.id): creator for creator in creators_by_input.values() if creator is not None}
    if creators:
        profiles = session.scalars(
            select(CreatorPlatformProfile).where(
                CreatorPlatformProfile.creator_id.in_([creator.id for creator in creators.values()])
            )
        ).all()
        for profile in profiles:
            profile_by_creator_platform[(str(profile.creator_id), profile.platform)] = profile

    campaign = (
        session.scalar(select(Campaign).where(Campaign.external_key == target_campaign_id))
        if target_campaign_id
        else None
    )
    if campaign is not None:
        participations = session.scalars(
            select(CampaignParticipation).where(
                CampaignParticipation.campaign_id == campaign.id,
                CampaignParticipation.creator_id.in_([creator.id for creator in creators.values()]),
            )
        ).all() if creators else []
        for participation in participations:
            if participation.baseline_snapshot_id is not None:
                snapshot = session.get(CreatorMetricSnapshot, participation.baseline_snapshot_id)
                captured_at = _as_utc_datetime(snapshot.captured_at) if snapshot is not None else None
                if snapshot is not None and captured_at is not None and captured_at <= snapshot_cutoff:
                    snapshot_by_creator[(str(participation.creator_id), str(participation.profile_id))] = snapshot

    for item in enriched:
        identifier = str(item["creator_id"]) if item.get("creator_id") is not None else None
        creator = _lookup_creator(identifier, by_uuid, by_external)
        if creator is None:
            item["brand_safety_score"] = None
            item["trust_score"] = None
            continue
        item.update(
            aggregate_creator_history(
                rows_by_creator.get(str(creator.id), ()),
                cutoff,
                target_campaign_id=target_campaign_id,
            )
        )
        item["brand_safety_score"] = creator.brand_safety_score

        platform = item.get("platform")
        profile = profile_by_creator_platform.get((str(creator.id), str(platform))) if platform else None
        snapshot = snapshot_by_creator.get((str(creator.id), str(profile.id))) if profile is not None else None
        if snapshot is None and profile is not None:
            snapshot = session.scalar(
                select(CreatorMetricSnapshot)
                .where(
                    CreatorMetricSnapshot.profile_id == profile.id,
                    CreatorMetricSnapshot.captured_at <= snapshot_cutoff,
                )
                .order_by(CreatorMetricSnapshot.captured_at.desc(), CreatorMetricSnapshot.id.desc())
                .limit(1)
            )
        item.update(_snapshot_features(snapshot))
        item["snapshot_captured_at"] = (
            _as_utc_datetime(snapshot.captured_at) if snapshot is not None else None
        )
        item["trust_score"] = _mean_present(
            (
                creator.brand_safety_score,
                snapshot.audience_authenticity_score if snapshot is not None else None,
            )
        )

    return enriched


def _clear_snapshots(items: Sequence[dict[str, Any]]) -> None:
    for item in items:
        item.update({name: None for name in SNAPSHOT_FEATURES})
        item["snapshot_captured_at"] = None
        item["brand_safety_score"] = None
        item["trust_score"] = None


def _preserve_cutoff_safe_snapshots(
    items: Sequence[dict[str, Any]],
    cutoff: datetime,
) -> None:
    """Keep legacy snapshot inputs only when their capture time is at or before cutoff."""
    for item in items:
        captured_at = _as_utc_datetime(item.get("snapshot_captured_at"))
        if captured_at is None or captured_at > cutoff:
            item.update({name: None for name in SNAPSHOT_FEATURES})
            item["snapshot_captured_at"] = None
        # These identity-derived values cannot be verified without the database.
        item["brand_safety_score"] = None
        item["trust_score"] = None


def _mean_present(values: Sequence[Any]) -> float | None:
    present: list[float] = []
    for value in values:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            present.append(number)
    return sum(present) / len(present) if present else None


def _snapshot_features(snapshot: CreatorMetricSnapshot | None) -> dict[str, Any]:
    if snapshot is None:
        return {name: None for name in SNAPSHOT_FEATURES}
    return {
        "followers": snapshot.followers_count,
        "follower_growth_rate_30d": snapshot.follower_growth_rate_30d,
        "avg_views": snapshot.avg_views,
        "avg_likes": snapshot.avg_likes,
        "avg_comments": snapshot.avg_comments,
        "avg_shares": snapshot.avg_shares,
        "engagement_rate": snapshot.engagement_rate,
        "posts_last_30d": snapshot.posts_last_30d,
        "engagement_volatility": snapshot.engagement_volatility,
        "audience_authenticity_score": snapshot.audience_authenticity_score,
        "suspicious_spike_flag": snapshot.suspicious_spike_flag,
    }


def enrich_optimization_problem(session: Session | None, problem: Any) -> Any:
    """Return a copied optimizer problem enriched with backend-authoritative history."""
    try:
        start = resolve_campaign_start(
            session,
            explicit_start=problem.constraints.start_date,
            campaign_id=problem.campaign_id,
        )
    except SQLAlchemyError:
        if session is not None:
            session.rollback()
        start = problem.constraints.start_date
    candidates = safe_enrich_creator_inputs(
        session,
        [candidate.model_dump(mode="python") for candidate in problem.candidates],
        target_start=start,
        target_campaign_id=problem.campaign_id,
    )
    validated_candidates = (
        [type(problem.candidates[0]).model_validate(item) for item in candidates]
        if problem.candidates
        else []
    )
    return problem.model_copy(update={"candidates": validated_candidates})


def safe_enrich_creator_inputs(
    session: Session | None,
    creator_inputs: Sequence[Mapping[str, Any]],
    *,
    target_start: date | datetime | str | None,
    target_campaign_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return missing historical values instead of failing prediction when history is unavailable."""
    try:
        return enrich_creator_inputs(
            session,
            creator_inputs,
            target_start=target_start,
            target_campaign_id=target_campaign_id,
        )
    except SQLAlchemyError:
        if session is not None:
            session.rollback()
        unknown = [dict(item) for item in creator_inputs]
        for item in unknown:
            item.update(missing_creator_history())
        cutoff = _target_cutoff(target_start)
        if cutoff is None:
            _clear_snapshots(unknown)
        else:
            _preserve_cutoff_safe_snapshots(unknown, cutoff)
        return unknown


def get_optional_db(request: Request) -> Generator[Session | None, None, None]:
    """Provide an optional session without making ML prediction depend on DB setup.

    Test apps never open a configured application database; tests that need storage
    override this dependency with an isolated SQLite session.
    """
    if getattr(getattr(request.app.state, "settings", None), "app_env", None) == "test":
        yield None
        return
    try:
        session_factory = get_session_factory()
    except DatabaseConfigurationError:
        yield None
        return
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
