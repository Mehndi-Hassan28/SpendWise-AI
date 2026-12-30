"""Build leakage-aware creator and campaign prediction features.

The functions in this module only create feature rows and preprocessing state.
They do not fit or train a predictive model.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from pathlib import Path
from statistics import median
from typing import Any

CREATOR_NUMERIC_FEATURES = (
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
    "brand_safety_score",
    "trust_score",
    "audience_relevance_score",
    "estimated_fee_usd",
    "deliverables_count",
    "historical_campaign_count",
    "historical_avg_engagement_rate",
    "historical_avg_ctr",
    "historical_avg_conversion_rate",
    "historical_avg_roas",
)
CREATOR_CATEGORICAL_FEATURES = (
    "platform",
    "tier",
    "primary_category",
    "niche",
    "country_code",
    "primary_language",
    "campaign_objective",
    "campaign_target_category",
    "campaign_target_region",
)

CAMPAIGN_NUMERIC_FEATURES = (
    "budget_usd",
    "risk_ceiling",
    "duration_days",
    "creator_count",
    "total_followers",
    "mean_followers",
    "mean_engagement_rate",
    "mean_avg_views",
    "mean_trust_score",
    "audience_relevance_score",
    "total_estimated_creator_fees_usd",
    "fee_to_budget_ratio",
    "historical_campaign_count",
    "historical_avg_engagement_rate",
    "historical_avg_ctr",
    "historical_avg_conversion_rate",
    "historical_avg_roas",
)
CAMPAIGN_CATEGORICAL_FEATURES = (
    "objective",
    "status",
    "target_category",
    "target_region",
    "target_platform",
    "currency",
)

Dataset = Mapping[str, Any]
FeatureRow = dict[str, Any]


def default_dataset_path() -> Path:
    """Return the checked-in M3.1 fixture path."""
    return Path(__file__).resolve().parents[2] / "data" / "synthetic" / "creator_campaign_seed_v1.json"


def load_dataset(path: str | Path | None = None) -> dict[str, Any]:
    """Load a M3.1 JSON dataset bundle."""
    dataset_path = Path(path) if path is not None else default_dataset_path()
    return json.loads(dataset_path.read_text(encoding="utf-8"))


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _mean(values: Iterable[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return sum(present) / len(present) if present else None


def _ratio(numerator: Any, denominator: Any) -> float | None:
    top, bottom = _number(numerator), _number(denominator)
    if top is None or bottom is None or bottom <= 0:
        return None
    return top / bottom


def _result_metrics(result: Mapping[str, Any], participation: Mapping[str, Any]) -> dict[str, float | None]:
    return {
        "engagement_rate": _ratio(result.get("engagements"), result.get("impressions")),
        "ctr": _ratio(result.get("clicks"), result.get("impressions")),
        "conversion_rate": _ratio(result.get("conversions"), result.get("clicks")),
        "roas": _ratio(result.get("attributed_revenue_usd"), participation.get("agreed_fee_usd")),
    }


def _is_before_date(end_date: Any, before_date: Any) -> bool:
    """Return True only when both dates parse and end_date strictly precedes before_date."""
    if not end_date or not before_date:
        return False
    try:
        return date.fromisoformat(str(end_date)[:10]) < date.fromisoformat(str(before_date)[:10])
    except ValueError:
        return False


def _history_for_creator(
    creator_id: str,
    before_date: Any,
    participations: Sequence[Mapping[str, Any]],
    campaigns_by_id: Mapping[str, Mapping[str, Any]],
    results_by_participation: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, float | int | None]:
    history: list[dict[str, float | None]] = []
    for participation in participations:
        campaign = campaigns_by_id.get(str(participation.get("campaign_id")))
        if (
            str(participation.get("creator_id")) != creator_id
            or campaign is None
            or not _is_before_date(campaign.get("end_date"), before_date)
        ):
            continue
        for result in results_by_participation.get(str(participation.get("id")), ()):
            if result.get("is_final"):
                history.append(_result_metrics(result, participation))
    return {
        "historical_campaign_count": len(history),
        "historical_avg_engagement_rate": _mean(item["engagement_rate"] for item in history),
        "historical_avg_ctr": _mean(item["ctr"] for item in history),
        "historical_avg_conversion_rate": _mean(item["conversion_rate"] for item in history),
        "historical_avg_roas": _mean(item["roas"] for item in history),
    }


def _trust_score(creator: Mapping[str, Any], snapshot: Mapping[str, Any]) -> float | None:
    return _mean((_number(creator.get("brand_safety_score")), _number(snapshot.get("audience_authenticity_score"))))


def _relevance_score(niche: Any, target_category: Any) -> float | None:
    """Return a simple exact category-match indicator, not an audience model score."""
    if not isinstance(niche, str) or not isinstance(target_category, str):
        return None
    if not niche.strip() or not target_category.strip():
        return None
    return float(niche.strip().casefold() == target_category.strip().casefold())


def _indexes(dataset: Dataset) -> dict[str, Any]:
    creators = {str(row["id"]): row for row in dataset.get("creators", ())}
    profiles = {str(row["id"]): row for row in dataset.get("creator_platform_profiles", ())}
    snapshots = {str(row["id"]): row for row in dataset.get("creator_metric_snapshots", ())}
    campaigns = {str(row["id"]): row for row in dataset.get("campaigns", ())}
    participations = list(dataset.get("campaign_participations", ()))
    results_by_participation: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for result in dataset.get("campaign_results", ()):
        results_by_participation[str(result.get("participation_id"))].append(result)
    return {
        "creators": creators,
        "profiles": profiles,
        "snapshots": snapshots,
        "campaigns": campaigns,
        "participations": participations,
        "results_by_participation": results_by_participation,
    }


def build_creator_prediction_features(dataset: Dataset) -> list[FeatureRow]:
    """Create one pre-campaign creator feature row per participation.

    Outcome data for the row's own campaign is intentionally never read into the
    feature dictionary. Historical metrics only use final results from campaigns
    that ended before the current campaign start.
    """
    indexes = _indexes(dataset)
    rows: list[FeatureRow] = []
    for participation in indexes["participations"]:
        creator = indexes["creators"].get(str(participation.get("creator_id")))
        profile = indexes["profiles"].get(str(participation.get("profile_id")))
        campaign = indexes["campaigns"].get(str(participation.get("campaign_id")))
        snapshot = indexes["snapshots"].get(str(participation.get("baseline_snapshot_id")))
        if not all((creator, profile, campaign, snapshot)):
            continue
        assert creator is not None and profile is not None and campaign is not None and snapshot is not None
        history = _history_for_creator(
            str(creator["id"]),
            str(campaign["start_date"]),
            indexes["participations"],
            indexes["campaigns"],
            indexes["results_by_participation"],
        )
        trust = _trust_score(creator, snapshot)
        features: dict[str, Any] = {
            "followers": _number(snapshot.get("followers_count")),
            "follower_growth_rate_30d": _number(snapshot.get("follower_growth_rate_30d")),
            "avg_views": _number(snapshot.get("avg_views")),
            "avg_likes": _number(snapshot.get("avg_likes")),
            "avg_comments": _number(snapshot.get("avg_comments")),
            "avg_shares": _number(snapshot.get("avg_shares")),
            "engagement_rate": _number(snapshot.get("engagement_rate")),
            "posts_last_30d": _number(snapshot.get("posts_last_30d")),
            "engagement_volatility": _number(snapshot.get("engagement_volatility")),
            "audience_authenticity_score": _number(snapshot.get("audience_authenticity_score")),
            "brand_safety_score": _number(creator.get("brand_safety_score")),
            "trust_score": trust,
            "audience_relevance_score": _relevance_score(profile.get("niche"), campaign.get("target_category")),
            "estimated_fee_usd": _number(profile.get("estimated_fee_usd")),
            "deliverables_count": _number(participation.get("deliverables_count")),
            **history,
            "platform": profile.get("platform"),
            "tier": profile.get("tier"),
            "primary_category": creator.get("primary_category"),
            "niche": profile.get("niche"),
            "country_code": creator.get("country_code"),
            "primary_language": creator.get("primary_language"),
            "campaign_objective": campaign.get("objective"),
            "campaign_target_category": campaign.get("target_category"),
            "campaign_target_region": campaign.get("target_region"),
        }
        rows.append({
            "creator_id": str(creator["id"]),
            "campaign_id": str(campaign["id"]),
            "features": features,
        })
    return rows


def _campaign_history(
    brand_id: str,
    before_date: Any,
    campaigns: Sequence[Mapping[str, Any]],
    participations: Sequence[Mapping[str, Any]],
    results_by_participation: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, float | int | None]:
    previous_campaign_ids = {
        str(campaign["id"])
        for campaign in campaigns
        if str(campaign.get("brand_id")) == brand_id
        and _is_before_date(campaign.get("end_date"), before_date)
    }
    past_outcomes: list[dict[str, float | None]] = []
    for participation in participations:
        if str(participation.get("campaign_id")) not in previous_campaign_ids:
            continue
        for result in results_by_participation.get(str(participation.get("id")), ()):
            if result.get("is_final"):
                past_outcomes.append(_result_metrics(result, participation))
    return {
        "historical_campaign_count": len(previous_campaign_ids),
        "historical_avg_engagement_rate": _mean(row["engagement_rate"] for row in past_outcomes),
        "historical_avg_ctr": _mean(row["ctr"] for row in past_outcomes),
        "historical_avg_conversion_rate": _mean(row["conversion_rate"] for row in past_outcomes),
        "historical_avg_roas": _mean(row["roas"] for row in past_outcomes),
    }


def build_campaign_prediction_features(dataset: Dataset) -> list[FeatureRow]:
    """Create one campaign-level pre-outcome row from campaign and baseline data."""
    indexes = _indexes(dataset)
    rows: list[FeatureRow] = []
    participations_by_campaign: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for participation in indexes["participations"]:
        participations_by_campaign[str(participation.get("campaign_id"))].append(participation)

    for campaign in indexes["campaigns"].values():
        linked = participations_by_campaign.get(str(campaign["id"]), [])
        followers: list[float | None] = []
        engagement_rates: list[float | None] = []
        average_views: list[float | None] = []
        trust_scores: list[float | None] = []
        relevance_scores: list[float | None] = []
        total_fees = 0.0
        fee_count = 0
        for participation in linked:
            creator = indexes["creators"].get(str(participation.get("creator_id")))
            profile = indexes["profiles"].get(str(participation.get("profile_id")))
            snapshot = indexes["snapshots"].get(str(participation.get("baseline_snapshot_id")))
            if creator is None or profile is None or snapshot is None:
                continue
            followers.append(_number(snapshot.get("followers_count")))
            engagement_rates.append(_number(snapshot.get("engagement_rate")))
            average_views.append(_number(snapshot.get("avg_views")))
            trust_scores.append(_trust_score(creator, snapshot))
            relevance_scores.append(_relevance_score(profile.get("niche"), campaign.get("target_category")))
            fee = _number(participation.get("agreed_fee_usd"))
            if fee is not None:
                total_fees += fee
                fee_count += 1
        budget = _number(campaign.get("budget_usd"))
        history = _campaign_history(
            str(campaign.get("brand_id")),
            str(campaign.get("start_date")),
            list(indexes["campaigns"].values()),
            indexes["participations"],
            indexes["results_by_participation"],
        )
        duration_days: float | None = None
        start_raw = campaign.get("start_date")
        end_raw = campaign.get("end_date")
        if start_raw and end_raw:
            try:
                start = date.fromisoformat(str(start_raw)[:10])
                end = date.fromisoformat(str(end_raw)[:10])
                if end >= start:
                    duration_days = float((end - start).days + 1)
            except (TypeError, ValueError):
                pass
        features: dict[str, Any] = {
            "budget_usd": budget,
            "risk_ceiling": _number(campaign.get("risk_ceiling")),
            "duration_days": duration_days,
            "creator_count": len(linked),
            "total_followers": sum(value for value in followers if value is not None) if any(value is not None for value in followers) else None,
            "mean_followers": _mean(followers),
            "mean_engagement_rate": _mean(engagement_rates),
            "mean_avg_views": _mean(average_views),
            "mean_trust_score": _mean(trust_scores),
            "audience_relevance_score": _mean(relevance_scores),
            "total_estimated_creator_fees_usd": total_fees if fee_count else None,
            "fee_to_budget_ratio": total_fees / budget if fee_count and budget and budget > 0 else None,
            **history,
            "objective": campaign.get("objective"),
            "status": campaign.get("status"),
            "target_category": campaign.get("target_category"),
            "target_region": campaign.get("target_region"),
            "target_platform": campaign.get("target_platform"),
            "currency": campaign.get("currency"),
        }
        rows.append({"campaign_id": str(campaign["id"]), "features": features})
    return rows


class TabularPreprocessor:
    """Reusable median-impute and one-hot preprocessing for training/inference rows."""

    def __init__(self, numeric_columns: Sequence[str], categorical_columns: Sequence[str]) -> None:
        self.numeric_columns = tuple(numeric_columns)
        self.categorical_columns = tuple(categorical_columns)
        self.medians: dict[str, float] | None = None
        self.categories: dict[str, tuple[str, ...]] | None = None

    @property
    def is_fitted(self) -> bool:
        return self.medians is not None and self.categories is not None

    def fit(self, rows: Sequence[Mapping[str, Any]]) -> TabularPreprocessor:
        numeric_values: dict[str, list[float]] = {column: [] for column in self.numeric_columns}
        categories: dict[str, set[str]] = {column: set() for column in self.categorical_columns}
        for row in rows:
            for column in self.numeric_columns:
                value = _number(row.get(column))
                if value is not None:
                    numeric_values[column].append(value)
            for column in self.categorical_columns:
                value = row.get(column)
                if value is not None and str(value).strip():
                    categories[column].add(str(value).strip().casefold())
        self.medians = {column: median(values) if values else 0.0 for column, values in numeric_values.items()}
        self.categories = {column: tuple(sorted(values)) for column, values in categories.items()}
        return self

    def transform(self, rows: Sequence[Mapping[str, Any]]) -> list[dict[str, float]]:
        if not self.is_fitted or self.medians is None or self.categories is None:
            raise RuntimeError("Preprocessor must be fit before transform.")
        output_rows: list[dict[str, float]] = []
        for row in rows:
            output: dict[str, float] = {}
            for column in self.numeric_columns:
                value = _number(row.get(column))
                output[column] = self.medians[column] if value is None else value
                output[f"{column}__missing"] = float(value is None)
            for column in self.categorical_columns:
                raw_value = row.get(column)
                value = str(raw_value).strip().casefold() if raw_value is not None and str(raw_value).strip() else None
                known = self.categories[column]
                for category in known:
                    output[f"{column}={category}"] = float(value == category)
                output[f"{column}__missing"] = float(value is None)
                output[f"{column}__unknown"] = float(value is not None and value not in known)
            output_rows.append(output)
        return output_rows

    def fit_transform(self, rows: Sequence[Mapping[str, Any]]) -> list[dict[str, float]]:
        return self.fit(rows).transform(rows)

    def state_dict(self) -> dict[str, Any]:
        if not self.is_fitted or self.medians is None or self.categories is None:
            raise RuntimeError("Preprocessor must be fit before exporting state.")
        return {
            "numeric_columns": list(self.numeric_columns),
            "categorical_columns": list(self.categorical_columns),
            "medians": self.medians.copy(),
            "categories": {column: list(values) for column, values in self.categories.items()},
        }

    @classmethod
    def from_state_dict(cls, state: Mapping[str, Any]) -> TabularPreprocessor:
        preprocessor = cls(state["numeric_columns"], state["categorical_columns"])
        preprocessor.medians = {str(key): float(value) for key, value in state["medians"].items()}
        preprocessor.categories = {
            str(key): tuple(str(value) for value in values)
            for key, values in state["categories"].items()
        }
        return preprocessor


def creator_preprocessor() -> TabularPreprocessor:
    """Return an unfitted preprocessor for creator prediction features."""
    return TabularPreprocessor(CREATOR_NUMERIC_FEATURES, CREATOR_CATEGORICAL_FEATURES)


def campaign_preprocessor() -> TabularPreprocessor:
    """Return an unfitted preprocessor for campaign prediction features."""
    return TabularPreprocessor(CAMPAIGN_NUMERIC_FEATURES, CAMPAIGN_CATEGORICAL_FEATURES)
