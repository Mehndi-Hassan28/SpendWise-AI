"""Build the deterministic M3.1 creator and campaign dataset fixture."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

VERSION = "m3.1-synthetic-v1"
ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "synthetic" / "creator_campaign_seed_v1.json"
CREATOR_INPUTS = [
    {"category": "beauty", "platform": "instagram", "country": "US", "language": "en", "tier": "micro", "followers": 42000, "views": 18000, "rate": 0.064, "growth": 0.052, "volatility": 0.12, "authenticity": 0.93, "posts": 8},
    {"category": "beauty", "platform": "instagram", "country": "US", "language": "en", "tier": "mid", "followers": 186000, "views": 74000, "rate": 0.047, "growth": 0.038, "volatility": 0.16, "authenticity": 0.89, "posts": 10},
    {"category": "lifestyle", "platform": "instagram", "country": "CA", "language": "en", "tier": "macro", "followers": 680000, "views": 220000, "rate": 0.031, "growth": 0.026, "volatility": 0.21, "authenticity": 0.86, "posts": 6},
    {"category": "food", "platform": "instagram", "country": "US", "language": "en", "tier": "nano", "followers": 8500, "views": 4100, "rate": 0.082, "growth": 0.071, "volatility": 0.18, "authenticity": 0.95, "posts": 12},
    {"category": "technology", "platform": "youtube", "country": "GB", "language": "en", "tier": "mid", "followers": 245000, "views": 92000, "rate": 0.039, "growth": 0.044, "volatility": 0.14, "authenticity": 0.91, "posts": 5},
    {"category": "technology", "platform": "youtube", "country": "US", "language": "en", "tier": "mega", "followers": 1450000, "views": 510000, "rate": 0.025, "growth": 0.019, "volatility": 0.24, "authenticity": 0.82, "posts": 4},
    {"category": "education", "platform": "youtube", "country": "IN", "language": "en", "tier": "micro", "followers": 76000, "views": 28000, "rate": 0.058, "growth": 0.063, "volatility": 0.11, "authenticity": 0.96, "posts": 9},
    {"category": "lifestyle", "platform": "youtube", "country": "AU", "language": "en", "tier": "macro", "followers": 920000, "views": 340000, "rate": 0.029, "growth": 0.022, "volatility": 0.27, "authenticity": 0.78, "posts": 7},
]


def stable_id(kind: str, number: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"spendwise/{VERSION}/{kind}/{number}"))


def stamp(value: str) -> str:
    return f"{value}T00:00:00+00:00"


def provenance() -> dict[str, object]:
    return {"is_synthetic": True, "data_source": "synthetic", "seed_version": VERSION}


def record_timestamps(created: str, updated: str | None = None) -> dict[str, str]:
    result = {"created_at": stamp(created)}
    if updated is not None:
        result["updated_at"] = stamp(updated)
    return result


def build_dataset() -> dict[str, object]:
    creators: list[dict[str, object]] = []
    profiles: list[dict[str, object]] = []
    snapshots: list[dict[str, object]] = []
    for index, item in enumerate(CREATOR_INPUTS, start=1):
        creator_id = stable_id("creator", index)
        profile_id = stable_id("profile", index)
        snapshot_id = stable_id("snapshot", index)
        total_interaction_rate = float(item["rate"])
        followers = int(item["followers"])
        total_interactions = round(followers * total_interaction_rate)
        likes = round(total_interactions * 0.84)
        comments = round(total_interactions * 0.11)
        shares = total_interactions - likes - comments
        rate = f"{(likes + comments + shares) / followers:.4f}"
        created = "2026-05-01"
        creators.append({
            "id": creator_id,
            **provenance(),
            **record_timestamps(created, created),
            "external_key": f"synthetic_creator_{index:03d}",
            "display_name": f"Synthetic Creator {index:03d}",
            "primary_category": item["category"],
            "country_code": item["country"],
            "primary_language": item["language"],
            "brand_safety_score": f"{float(item['authenticity']):.4f}",
            "is_active": True,
        })
        profiles.append({
            "id": profile_id,
            **provenance(),
            **record_timestamps(created, created),
            "creator_id": creator_id,
            "platform": item["platform"],
            "handle": f"synthetic.creator.{index:03d}",
            "profile_url": None,
            "niche": item["category"],
            "tier": item["tier"],
            "estimated_fee_usd": f"{180 + index * 115:.2f}",
            "min_fee_usd": f"{150 + index * 90:.2f}",
            "max_fee_usd": f"{240 + index * 140:.2f}",
            "currency": "USD",
            "is_verified_account": False,
            "is_active": True,
        })
        snapshots.append({
            "id": snapshot_id,
            **provenance(),
            **record_timestamps("2026-06-01"),
            "profile_id": profile_id,
            "captured_at": stamp("2026-06-01"),
            "followers_count": followers,
            "follower_growth_rate_30d": f"{float(item['growth']):.4f}",
            "avg_views": item["views"],
            "avg_likes": likes,
            "avg_comments": comments,
            "avg_shares": shares,
            "engagement_rate": rate,
            "posts_last_30d": item["posts"],
            "engagement_volatility": f"{float(item['volatility']):.4f}",
            "audience_authenticity_score": f"{float(item['authenticity']):.4f}",
            "suspicious_spike_flag": index == 8,
            "audience_summary": None,
        })

    brands: list[dict[str, object]] = []
    campaigns: list[dict[str, object]] = []
    participations: list[dict[str, object]] = []
    results: list[dict[str, object]] = []
    for campaign_number in range(1, 3):
        first_creator = (campaign_number - 1) * 4 + 1
        platform = "instagram" if campaign_number == 1 else "youtube"
        category = "beauty" if campaign_number == 1 else "technology"
        brand_id = stable_id("brand", campaign_number)
        campaign_id = stable_id("campaign", campaign_number)
        created = "2026-05-01"
        brands.append({
            "id": brand_id,
            **provenance(),
            **record_timestamps(created, created),
            "name": f"Synthetic Brand {campaign_number:03d}",
            "slug": f"synthetic-brand-{campaign_number:03d}",
            "industry": category,
            "primary_region": "North America" if campaign_number == 1 else "Global English",
            "brand_safety_tier": "standard",
            "typical_monthly_budget_usd": f"{12000 + campaign_number * 3000:.2f}",
            "currency": "USD",
        })
        start = date(2026, 7, 1)
        end = date(2026, 7, 31)
        campaigns.append({
            "id": campaign_id,
            **provenance(),
            **record_timestamps(created, created),
            "brand_id": brand_id,
            "external_key": f"synthetic_campaign_{campaign_number:03d}",
            "name": f"Synthetic {category.title()} Campaign {campaign_number:03d}",
            "objective": "awareness" if campaign_number == 1 else "conversions",
            "status": "completed",
            "target_category": category,
            "target_region": "US" if campaign_number == 1 else "Global English",
            "target_platform": platform,
            "budget_usd": "12000.00",
            "risk_ceiling": "0.3500",
            "currency": "USD",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "notes": "Synthetic fixture; not a real campaign.",
        })
        for creator_number in range(first_creator, first_creator + 4):
            item = CREATOR_INPUTS[creator_number - 1]
            participation_id = stable_id("participation", creator_number)
            baseline_id = stable_id("snapshot", creator_number)
            profile_id = stable_id("profile", creator_number)
            creator_id = stable_id("creator", creator_number)
            deliverables = 1 + (creator_number % 3)
            agreed_fee = 180 + creator_number * 115
            participations.append({
                "id": participation_id,
                **provenance(),
                **record_timestamps("2026-06-15", "2026-08-05"),
                "campaign_id": campaign_id,
                "creator_id": creator_id,
                "profile_id": profile_id,
                "baseline_snapshot_id": baseline_id,
                "status": "completed",
                "agreed_fee_usd": f"{agreed_fee:.2f}",
                "deliverables_count": deliverables,
                "content_format": "reel" if platform == "instagram" else "video",
                "is_exclusive": False,
                "currency": "USD",
            })
            impressions = int(item["views"]) * deliverables * 2
            reach = int(impressions * 0.72)
            followers = int(item["followers"])
            interactions = round(followers * float(item["rate"]))
            engagements = min(reach, interactions * deliverables)
            clicks = min(impressions, round(engagements * 0.14))
            conversions = max(1, round(clicks * (0.08 + creator_number * 0.004)))
            click_conversions = round(conversions * 0.75)
            view_conversions = conversions - click_conversions
            results.append({
                "id": stable_id("result", creator_number),
                **provenance(),
                **record_timestamps("2026-08-05", "2026-08-05"),
                "participation_id": participation_id,
                "measurement_window": "final",
                "is_final": True,
                "measured_at": stamp("2026-08-05"),
                "attribution_model": "click_and_view",
                "impressions": impressions,
                "reach": reach,
                "engagements": engagements,
                "clicks": clicks,
                "click_through_conversions": click_conversions,
                "view_through_conversions": view_conversions,
                "conversions": conversions,
                "attributed_revenue_usd": f"{conversions * (65 + creator_number * 3):.2f}",
                "estimated_emv_usd": f"{reach * 0.018:.2f}",
                "currency": "USD",
            })

    return {
        "metadata": {
            "dataset_name": "SpendWise-AI M3.1 creator and campaign seed fixture",
            "dataset_version": VERSION,
            "data_mode": "synthetic",
            "is_synthetic": True,
            "generated_at": stamp("2026-08-06"),
            "description": "Deterministic fictional records for data-pipeline and validation work only.",
            "engagement_rate_definition": "(average likes + comments + shares) / followers_count",
            "money_unit": "USD",
            "feature_time_rule": "Creator metric snapshots precede campaign start dates; campaign results are separate outcome labels.",
        },
        "brands": brands,
        "creators": creators,
        "creator_platform_profiles": profiles,
        "creator_metric_snapshots": snapshots,
        "campaigns": campaigns,
        "campaign_participations": participations,
        "campaign_results": results,
    }


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(build_dataset(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote deterministic synthetic dataset: {OUTPUT}")


if __name__ == "__main__":
    main()
