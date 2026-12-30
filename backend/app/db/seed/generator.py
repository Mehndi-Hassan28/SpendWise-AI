"""Pure, deterministic synthetic dataset generator for the seven M2.1 MVP tables.

Follows the frozen M2.1 architecture and temporal rules:
- 12 brands (6 industries x 2)
- 130 creators
- 200 creator platform profiles (75x1 + 40x2 + 15x3)
- 3,600 monthly metric snapshots (200 profiles x 18 months: M01..M18)
- 80 campaigns (50 train + 14 validation + 10 test + 3 active + 3 upcoming)
- ~560 campaign participations (4..12 distinct creators per campaign, avg 7)
- ~643 campaign results (~518 final + ~104 completed interim 7d + ~21 active interim 7d)

No database writes, CLI commands, network calls, or third-party dependencies are used.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
import math
from random import Random
from typing import Any, Literal
from uuid import UUID, uuid5, NAMESPACE_DNS

from app.core.config import Settings, get_settings
from app.db.models import (
    Brand,
    Campaign,
    CampaignParticipation,
    CampaignResult,
    Creator,
    CreatorMetricSnapshot,
    CreatorPlatformProfile,
)
from app.db.models.mixins import (
    BRAND_SAFETY_TIERS,
    CAMPAIGN_OBJECTIVES,
    PLATFORMS,
)

SplitName = Literal["train", "validation", "test", "active", "upcoming"]

SPENDWISE_SEED_NAMESPACE: UUID = uuid5(NAMESPACE_DNS, "spendwise-ai.synthetic.v1")

_TWO_PLACES = Decimal("0.01")
_FOUR_PLACES = Decimal("0.0001")

_INDUSTRIES: tuple[str, ...] = ("beauty", "fashion", "tech", "fitness", "food", "travel")

_BRAND_TEMPLATES: tuple[tuple[str, str, str], ...] = (
    # (name, industry, brand_safety_tier)
    ("Luma Botanics", "beauty", "strict"),
    ("Verve Skincare", "beauty", "standard"),
    ("Northline Apparel", "fashion", "standard"),
    ("Alder Atelier", "fashion", "strict"),
    ("Pulseware Labs", "tech", "standard"),
    ("CircuitCraft", "tech", "flexible"),
    ("StridePeak Athletics", "fitness", "standard"),
    ("CoreForm Nutrition", "fitness", "strict"),
    ("Hearthstone Pantry", "food", "strict"),
    ("CrispLeaf Market", "food", "standard"),
    ("Waypoint Travel Co", "travel", "standard"),
    ("HorizonRoam Stays", "travel", "flexible"),
)

_REGIONS: tuple[str, ...] = ("US", "GB", "CA", "DE", "AU", "IN")
_REGION_LANGUAGES: dict[str, str] = {
    "US": "en",
    "GB": "en",
    "CA": "en",
    "DE": "de",
    "AU": "en",
    "IN": "en",
}

_FIRST_NAMES: tuple[str, ...] = (
    "aanya", "amara", "aria", "arjun", "blake", "camila", "chloe", "claire",
    "daniel", "devon", "elena", "eli", "emma", "ethan", "freya", "gabriel",
    "grace", "hana", "harper", "isaac", "ivy", "jack", "jules", "kai",
    "kavya", "kiara", "leila", "leo", "liam", "logan", "lucas", "maya",
    "meera", "mia", "milo", "naomi", "nina", "noah", "nora", "olivia",
    "omar", "priya", "quinn", "rhea", "rohan", "ruby", "ryan", "sana",
    "sara", "sienna", "sofia", "tara", "theo", "uma", "vikram", "zara",
    "zoe",
)

_LAST_NAMES: tuple[str, ...] = (
    "adams", "alvarez", "barker", "bennett", "brooks", "carter", "chen",
    "clark", "cooper", "davis", "desai", "ellis", "foster", "garcia",
    "graham", "gupta", "harris", "hayes", "hughes", "iyer", "kapoor",
    "keller", "kim", "kumar", "lee", "lin", "martin", "mehta", "miller",
    "mitchell", "morgan", "nair", "nguyen", "patel", "perez", "price",
    "quinn", "rao", "reed", "reynolds", "rivera", "roberts", "ross",
    "santos", "shah", "sharma", "singh", "stewart", "taylor", "thomas",
    "turner", "verma", "walker", "ward", "white", "wright", "young",
)

_CAMPAIGN_NOUNS: tuple[str, ...] = (
    "Launch", "Showcase", "Spotlight", "Series", "Drop",
    "Challenge", "Edit", "Essentials", "Campaign", "Push",
)

_CAMPAIGN_SEASONS: tuple[str, ...] = (
    "Signature", "Creator", "Seasonal", "Core", "Flagship",
    "Community", "Growth", "Spotlight", "Everyday", "Pro",
)

_PLATFORM_WEIGHTS: tuple[float, ...] = (0.34, 0.24, 0.24, 0.11, 0.07)

_PLATFORM_CONTENT_FORMATS: dict[str, tuple[str, ...]] = {
    "instagram": ("reel", "story", "post"),
    "youtube": ("video", "short"),
    "tiktok": ("short", "reel", "post"),
    "x": ("post", "video"),
    "twitch": ("stream", "short"),
}

_TIER_SPECS: tuple[tuple[str, float, int, int, float, float, float], ...] = (
    # (tier, weight, min_followers, max_followers, er_low, er_high, base_cpm_usd)
    ("nano", 0.22, 2_000, 9_999, 0.050, 0.110, 32.0),
    ("micro", 0.30, 10_000, 49_999, 0.036, 0.078, 26.0),
    ("mid", 0.24, 50_000, 199_999, 0.024, 0.055, 22.0),
    ("macro", 0.16, 200_000, 999_999, 0.015, 0.036, 18.0),
    ("mega", 0.08, 1_000_000, 4_200_000, 0.008, 0.024, 15.0),
)

_PLATFORM_FEE_MULTIPLIER: dict[str, float] = {
    "youtube": 1.35,
    "instagram": 1.05,
    "tiktok": 0.90,
    "twitch": 1.15,
    "x": 0.70,
}

_PLATFORM_VIEW_RATIO: dict[str, tuple[float, float]] = {
    "tiktok": (0.28, 0.85),
    "youtube": (0.20, 0.62),
    "instagram": (0.16, 0.45),
    "twitch": (0.10, 0.32),
    "x": (0.09, 0.28),
}

_OBJECTIVE_CONVERSION_MULT: dict[str, float] = {
    "conversions": 1.45,
    "launch": 1.25,
    "traffic": 1.00,
    "awareness": 0.65,
}

_OBJECTIVE_AOV_USD: dict[str, tuple[float, float]] = {
    "conversions": (58.0, 128.0),
    "launch": (65.0, 145.0),
    "traffic": (42.0, 96.0),
    "awareness": (35.0, 78.0),
}

_ATTRIBUTION_MODELS: tuple[str, ...] = ("click_and_view", "click_through", "view_through")
_ATTRIBUTION_WEIGHTS: tuple[float, ...] = (0.65, 0.20, 0.15)


@dataclass(frozen=True)
class SyntheticDataset:
    """In-memory collection of deterministically generated ORM instances."""

    random_seed: int
    seed_version: str
    dataset_as_of: datetime
    brands: tuple[Brand, ...]
    creators: tuple[Creator, ...]
    creator_platform_profiles: tuple[CreatorPlatformProfile, ...]
    creator_metric_snapshots: tuple[CreatorMetricSnapshot, ...]
    campaigns: tuple[Campaign, ...]
    campaign_participations: tuple[CampaignParticipation, ...]
    campaign_results: tuple[CampaignResult, ...]
    campaign_splits: dict[UUID, SplitName] = field(default_factory=dict)

    @property
    def counts(self) -> dict[str, int]:
        """Return exact row counts for all seven MVP tables."""
        return {
            "brands": len(self.brands),
            "creators": len(self.creators),
            "creator_platform_profiles": len(self.creator_platform_profiles),
            "creator_metric_snapshots": len(self.creator_metric_snapshots),
            "campaigns": len(self.campaigns),
            "campaign_participations": len(self.campaign_participations),
            "campaign_results": len(self.campaign_results),
        }

    @property
    def total_rows(self) -> int:
        """Return total row count across all seven tables."""
        return sum(self.counts.values())


def deterministic_uuid(
    entity_type: str,
    entity_key: str,
    *,
    random_seed: int,
    seed_version: str,
    namespace: UUID = SPENDWISE_SEED_NAMESPACE,
) -> UUID:
    """Derive a reproducible UUID5 scoped by seed version, random seed, and entity key."""
    name = f"{seed_version}:{random_seed}:{entity_type}:{entity_key}"
    return uuid5(namespace, name)


def _quantize_money(value: float) -> Decimal:
    return Decimal(str(max(value, 0.0))).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def _quantize_positive_money(value: float) -> Decimal:
    return Decimal(str(max(value, 0.01))).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def _quantize_rate(value: float, *, low: float = 0.0, high: float = 1.0) -> Decimal:
    clamped = min(max(value, low), high)
    return Decimal(str(clamped)).quantize(_FOUR_PLACES, rounding=ROUND_HALF_UP)


def _quantize_signed_rate(value: float, *, low: float = -0.9999, high: float = 9.9999) -> Decimal:
    clamped = min(max(value, low), high)
    return Decimal(str(clamped)).quantize(_FOUR_PLACES, rounding=ROUND_HALF_UP)


def _shift_month(year: int, month: int, delta_months: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta_months
    return total // 12, (total % 12) + 1


def _month_date(year: int, month: int, day: int) -> date:
    max_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day, max_day))


def _slugify(value: str) -> str:
    return value.lower().replace("&", "and").replace(" ", "-")


def _build_snapshot_months(as_of_date: date) -> tuple[tuple[int, int], ...]:
    """Return the 18 monthly ``(year, month)`` tuples ending in the ``as_of_date`` month."""
    return tuple(_shift_month(as_of_date.year, as_of_date.month, offset) for offset in range(-17, 1))


def _build_audience_summary(rng: Random, primary_region: str) -> dict[str, Any]:
    """Generate a compact normalized demographic summary dictionary."""
    age_weights = [
        rng.uniform(0.14, 0.30),
        rng.uniform(0.28, 0.44),
        rng.uniform(0.14, 0.26),
        rng.uniform(0.06, 0.14),
        rng.uniform(0.02, 0.08),
    ]
    age_total = sum(age_weights)
    age_labels = ("18-24", "25-34", "35-44", "45-54", "55+")
    age_brackets = {
        label: round(weight / age_total, 3) for label, weight in zip(age_labels, age_weights)
    }

    female_share = round(rng.uniform(0.28, 0.74), 3)
    other_share = round(rng.uniform(0.01, 0.04), 3)
    male_share = round(max(0.0, 1.0 - female_share - other_share), 3)

    other_regions = [region for region in _REGIONS if region != primary_region]
    secondary_a, secondary_b = rng.sample(other_regions, 2)
    primary_share = round(rng.uniform(0.45, 0.72), 3)
    sec_a_share = round(rng.uniform(0.10, 0.24), 3)
    sec_b_share = round(max(0.02, min(0.18, 1.0 - primary_share - sec_a_share - 0.05)), 3)

    mobile_share = round(rng.uniform(0.66, 0.88), 3)
    desktop_share = round(max(0.0, 1.0 - mobile_share), 3)

    return {
        "age_brackets": age_brackets,
        "gender_split": {
            "female": female_share,
            "male": male_share,
            "other": other_share,
        },
        "top_countries": {
            primary_region: primary_share,
            secondary_a: sec_a_share,
            secondary_b: sec_b_share,
        },
        "device_split": {
            "mobile": mobile_share,
            "desktop": desktop_share,
        },
    }


def _generate_brands(
    rng: Random,
    *,
    random_seed: int,
    seed_version: str,
    created_at: datetime,
) -> list[Brand]:
    brands: list[Brand] = []
    for idx, (name, industry, safety_tier) in enumerate(_BRAND_TEMPLATES, start=1):
        assert industry in _INDUSTRIES
        assert safety_tier in BRAND_SAFETY_TIERS
        slug = _slugify(name)
        region = _REGIONS[(idx - 1) % len(_REGIONS)]
        monthly_budget = _quantize_positive_money(rng.uniform(45_000.0, 260_000.0))
        brand = Brand(
            id=deterministic_uuid(
                "brand",
                slug,
                random_seed=random_seed,
                seed_version=seed_version,
            ),
            name=name,
            slug=slug,
            industry=industry,
            primary_region=region,
            brand_safety_tier=safety_tier,
            typical_monthly_budget_usd=monthly_budget,
            currency="USD",
            is_synthetic=True,
            data_source="synthetic",
            seed_version=seed_version,
            created_at=created_at,
            updated_at=created_at,
        )
        brands.append(brand)
    return brands


def _generate_creators(
    rng: Random,
    *,
    random_seed: int,
    seed_version: str,
    created_at: datetime,
) -> list[Creator]:
    creators: list[Creator] = []
    used_names: set[str] = set()
    for idx in range(1, 131):
        external_key = f"crt-{idx:04d}"
        first = _FIRST_NAMES[(idx - 1) % len(_FIRST_NAMES)]
        last = _LAST_NAMES[((idx - 1) * 7 + idx // 5) % len(_LAST_NAMES)]
        display_name = f"{first.title()} {last.title()}"
        if display_name in used_names:
            display_name = f"{display_name} {idx}"
        used_names.add(display_name)

        primary_category = _INDUSTRIES[(idx - 1) % len(_INDUSTRIES)]
        country_code = _REGIONS[rng.randrange(len(_REGIONS))]
        # Most creators are brand-safe, with a realistic tail of riskier accounts.
        if rng.random() < 0.08:
            safety_score: Decimal | None = None
        elif rng.random() < 0.12:
            safety_score = _quantize_rate(rng.uniform(0.38, 0.65))
        else:
            safety_score = _quantize_rate(rng.uniform(0.70, 0.98))

        creator = Creator(
            id=deterministic_uuid(
                "creator",
                external_key,
                random_seed=random_seed,
                seed_version=seed_version,
            ),
            external_key=external_key,
            display_name=display_name,
            primary_category=primary_category,
            country_code=country_code,
            primary_language=_REGION_LANGUAGES[country_code],
            brand_safety_score=safety_score,
            is_active=(idx % 25 != 0),
            is_synthetic=True,
            data_source="synthetic",
            seed_version=seed_version,
            created_at=created_at,
            updated_at=created_at,
        )
        creators.append(creator)
    return creators


def _pick_tier(rng: Random) -> tuple[str, int, int, float, float, float]:
    weights = [spec[1] for spec in _TIER_SPECS]
    chosen = rng.choices(_TIER_SPECS, weights=weights, k=1)[0]
    return (chosen[0], chosen[2], chosen[3], chosen[4], chosen[5], chosen[6])


def _generate_profiles_and_snapshots(
    rng: Random,
    creators: list[Creator],
    snapshot_months: tuple[tuple[int, int], ...],
    *,
    random_seed: int,
    seed_version: str,
    created_at: datetime,
) -> tuple[
    list[CreatorPlatformProfile],
    list[CreatorMetricSnapshot],
    dict[UUID, dict[tuple[int, int], CreatorMetricSnapshot]],
]:
    """Generate exactly 200 profiles (75x1 + 40x2 + 15x3) and 3,600 monthly snapshots."""
    # Exact frozen distribution: 75 single-platform, 40 dual-platform, 15 triple-platform.
    profile_counts = [1] * 75 + [2] * 40 + [3] * 15
    rng.shuffle(profile_counts)

    profiles: list[CreatorPlatformProfile] = []
    snapshots: list[CreatorMetricSnapshot] = []
    snapshots_by_profile_month: dict[UUID, dict[tuple[int, int], CreatorMetricSnapshot]] = {}
    used_platform_handles: set[tuple[str, str]] = set()

    for creator, count in zip(creators, profile_counts):
        selected_platforms = rng.choices(PLATFORMS, weights=_PLATFORM_WEIGHTS, k=count)
        # Ensure a creator's profiles span distinct platforms.
        unique_platforms: list[str] = []
        for plat in selected_platforms:
            if plat not in unique_platforms:
                unique_platforms.append(plat)
        while len(unique_platforms) < count:
            candidate = rng.choice(PLATFORMS)
            if candidate not in unique_platforms:
                unique_platforms.append(candidate)

        tier, min_fol, max_fol, er_low, er_high, base_cpm = _pick_tier(rng)
        base_slug = creator.display_name.lower().replace(" ", "_")
        # ~5% of creators exhibit higher risk / authenticity issues for downstream risk models.
        risky_profile_creator = rng.random() < 0.06

        for plat_idx, platform in enumerate(unique_platforms):
            handle_candidate = f"{base_slug}_{creator.external_key.replace('crt-', '')}"
            if plat_idx > 0:
                handle_candidate = f"{handle_candidate}_{platform[:2]}"
            handle = handle_candidate.lower().lstrip("@")
            suffix = 2
            while (platform, handle) in used_platform_handles:
                handle = f"{handle_candidate}_{suffix}"
                suffix += 1
            used_platform_handles.add((platform, handle))

            # Slightly vary follower count across a creator's secondary platforms.
            if plat_idx == 0:
                initial_followers = rng.randint(min_fol, max_fol)
            else:
                scaled = int(rng.uniform(0.35, 0.90) * rng.randint(min_fol, max_fol))
                initial_followers = max(1_000, scaled)

            # Secondary profile may have a different tier label matching its actual size.
            profile_tier = _infer_tier(initial_followers)
            base_er = rng.uniform(er_low, er_high)
            view_low, view_high = _PLATFORM_VIEW_RATIO[platform]
            avg_view_ratio = rng.uniform(view_low, view_high)
            expected_views = max(200.0, initial_followers * avg_view_ratio)

            fee_mult = _PLATFORM_FEE_MULTIPLIER[platform]
            raw_fee = (expected_views / 1000.0) * base_cpm * fee_mult * rng.uniform(0.78, 1.32)
            # Keep fees bounded and sensible for every tier.
            estimated_fee = _quantize_positive_money(max(150.0, min(raw_fee, 120_000.0)))
            min_fee = _quantize_positive_money(float(estimated_fee) * rng.uniform(0.75, 0.92))
            max_fee = _quantize_positive_money(float(estimated_fee) * rng.uniform(1.12, 1.38))
            if min_fee > max_fee:
                min_fee, max_fee = estimated_fee, estimated_fee

            profile_id = deterministic_uuid(
                "profile",
                f"{platform}:{handle}",
                random_seed=random_seed,
                seed_version=seed_version,
            )
            profile = CreatorPlatformProfile(
                id=profile_id,
                creator_id=creator.id,
                platform=platform,
                handle=handle,
                profile_url=f"https://example.invalid/{platform}/{handle}",
                niche=creator.primary_category,
                tier=profile_tier,
                estimated_fee_usd=estimated_fee,
                min_fee_usd=min_fee,
                max_fee_usd=max_fee,
                currency="USD",
                is_verified_account=(profile_tier in ("macro", "mega") or rng.random() < 0.35),
                is_active=creator.is_active,
                is_synthetic=True,
                data_source="synthetic",
                seed_version=seed_version,
                created_at=created_at,
                updated_at=created_at,
            )
            profiles.append(profile)
            snapshots_by_profile_month[profile_id] = {}

            # Generate 18 monthly append-only snapshots (1st of month at 00:00:00Z).
            curr_followers = initial_followers
            prev_followers: int | None = None
            spike_month_idx = rng.randrange(3, 17) if risky_profile_creator else -1
            base_auth = rng.uniform(0.52, 0.72) if risky_profile_creator else rng.uniform(0.78, 0.97)
            base_vol = rng.uniform(0.24, 0.48) if risky_profile_creator else rng.uniform(0.06, 0.22)
            base_posts = rng.randint(5, 22)

            for m_idx, (year, month) in enumerate(snapshot_months):
                captured_at = datetime(year, month, 1, 0, 0, 0, tzinfo=timezone.utc)
                suspicious_spike = False
                if m_idx > 0:
                    if m_idx == spike_month_idx:
                        monthly_growth = rng.uniform(0.28, 0.65)
                        suspicious_spike = True
                    else:
                        monthly_growth = rng.gauss(0.018, 0.025)
                        monthly_growth = min(max(monthly_growth, -0.045), 0.14)
                    curr_followers = max(500, int(round(curr_followers * (1.0 + monthly_growth))))
                    growth_rate: Decimal | None = _quantize_signed_rate(
                        (curr_followers - prev_followers) / prev_followers
                        if prev_followers
                        else 0.0
                    )
                else:
                    growth_rate = None

                snap_er = min(max(base_er * rng.uniform(0.84, 1.18), 0.0020), 0.1800)
                if suspicious_spike:
                    snap_er = max(0.0020, snap_er * rng.uniform(0.45, 0.72))

                avg_views = max(100, int(round(curr_followers * avg_view_ratio * rng.uniform(0.78, 1.25))))
                total_eng = max(5, int(round(curr_followers * snap_er)))
                likes_share = rng.uniform(0.72, 0.86)
                comments_share = rng.uniform(0.05, 0.12)
                avg_likes = max(1, int(round(total_eng * likes_share)))
                avg_comments = max(0, int(round(total_eng * comments_share)))
                avg_shares = max(0, total_eng - avg_likes - avg_comments)
                posts_last_30d = max(1, base_posts + rng.randint(-3, 4))

                authenticity = (
                    None
                    if rng.random() < 0.05
                    else _quantize_rate(
                        base_auth - (0.18 if suspicious_spike else 0.0) + rng.uniform(-0.04, 0.04),
                        low=0.10,
                        high=0.99,
                    )
                )
                volatility = (
                    None
                    if rng.random() < 0.05
                    else _quantize_rate(
                        base_vol + (0.22 if suspicious_spike else 0.0) + rng.uniform(-0.03, 0.05),
                        low=0.01,
                        high=0.95,
                    )
                )
                audience_summary = (
                    None if rng.random() < 0.15 else _build_audience_summary(rng, creator.country_code)
                )

                snapshot_key = f"{platform}:{handle}:{captured_at.date().isoformat()}"
                snapshot = CreatorMetricSnapshot(
                    id=deterministic_uuid(
                        "snapshot",
                        snapshot_key,
                        random_seed=random_seed,
                        seed_version=seed_version,
                    ),
                    profile_id=profile_id,
                    captured_at=captured_at,
                    followers_count=curr_followers,
                    follower_growth_rate_30d=growth_rate,
                    avg_views=avg_views,
                    avg_likes=avg_likes,
                    avg_comments=avg_comments,
                    avg_shares=avg_shares,
                    engagement_rate=_quantize_rate(snap_er),
                    posts_last_30d=posts_last_30d,
                    engagement_volatility=volatility,
                    audience_authenticity_score=authenticity,
                    suspicious_spike_flag=suspicious_spike,
                    audience_summary=audience_summary,
                    is_synthetic=True,
                    data_source="synthetic",
                    seed_version=seed_version,
                    created_at=captured_at,
                )
                snapshots.append(snapshot)
                snapshots_by_profile_month[profile_id][(year, month)] = snapshot
                prev_followers = curr_followers

    return profiles, snapshots, snapshots_by_profile_month


def _infer_tier(followers: int) -> str:
    if followers < 10_000:
        return "nano"
    if followers < 50_000:
        return "micro"
    if followers < 200_000:
        return "mid"
    if followers < 1_000_000:
        return "macro"
    return "mega"


@dataclass(frozen=True)
class _CampaignSpec:
    external_key: str
    split: SplitName
    status: str
    start_date: date
    end_date: date
    final_measured_at: datetime | None


def _build_campaign_schedule(
    rng: Random,
    snapshot_months: tuple[tuple[int, int], ...],
    as_of_date: date,
) -> list[_CampaignSpec]:
    """Build the exact 80-campaign non-overlapping chronological schedule."""
    specs: list[_CampaignSpec] = []
    cmp_num = 1

    def _add_completed_cohort(
        month_indices: list[int],
        split: SplitName,
        start_day_range: tuple[int, int],
        duration_range: tuple[int, int],
        max_end_date: date,
        max_final_date: date,
    ) -> None:
        nonlocal cmp_num
        for m_idx in month_indices:
            year, month = snapshot_months[m_idx]
            start = _month_date(year, month, rng.randint(*start_day_range))
            raw_end = start + timedelta(days=rng.randint(*duration_range))
            end = min(raw_end, max_end_date)
            # Guarantee duration >= 7 days so interim '7d' <= end_date always holds.
            if end < start + timedelta(days=7):
                start = end - timedelta(days=7)
            measured_date = min(end + timedelta(days=rng.randint(3, 7)), max_final_date)
            measured_at = datetime.combine(measured_date, time.min, tzinfo=timezone.utc)
            specs.append(
                _CampaignSpec(
                    external_key=f"cmp-{cmp_num:04d}",
                    split=split,
                    status="completed",
                    start_date=start,
                    end_date=end,
                    final_measured_at=measured_at,
                )
            )
            cmp_num += 1

    # Train (M01..M11): 50 campaigns (7 months x 5 + 4 months x 4 - 1 = 50)
    # Deterministic distribution across 11 months summing to exactly 50.
    train_counts = (4, 5, 4, 5, 4, 5, 4, 5, 5, 4, 5)
    assert sum(train_counts) == 50
    train_month_indices = [m_idx for m_idx, cnt in enumerate(train_counts) for _ in range(cnt)]
    m12_year, m12_month = snapshot_months[11]
    train_max_final = _month_date(m12_year, m12_month, 1)  # 2026-06-01
    train_max_end = train_max_final - timedelta(days=3)  # 2026-05-29
    _add_completed_cohort(
        train_month_indices,
        "train",
        start_day_range=(5, 15),
        duration_range=(7, 14),
        max_end_date=train_max_end,
        max_final_date=train_max_final,
    )

    # Validation (M12..M14): 14 campaigns (5 + 5 + 4 = 14)
    val_counts = (5, 5, 4)
    assert sum(val_counts) == 14
    val_month_indices = [11 + offset for offset, cnt in enumerate(val_counts) for _ in range(cnt)]
    m15_year, m15_month = snapshot_months[14]
    val_max_final = _month_date(m15_year, m15_month, 1)  # 2026-09-01
    val_max_end = val_max_final - timedelta(days=3)  # 2026-08-29
    _add_completed_cohort(
        val_month_indices,
        "validation",
        start_day_range=(5, 15),
        duration_range=(7, 14),
        max_end_date=val_max_end,
        max_final_date=val_max_final,
    )

    # Test (M15..M17): 10 campaigns (3 + 4 + 3 = 10)
    test_counts = (3, 4, 3)
    assert sum(test_counts) == 10
    test_month_indices = [14 + offset for offset, cnt in enumerate(test_counts) for _ in range(cnt)]
    test_max_final = as_of_date - timedelta(days=3)  # 2026-12-27
    test_max_end = as_of_date - timedelta(days=10)  # 2026-12-20
    _add_completed_cohort(
        test_month_indices,
        "test",
        start_day_range=(5, 22),
        duration_range=(10, 28),
        max_end_date=test_max_end,
        max_final_date=test_max_final,
    )

    # Live / active (M18): 3 campaigns (2026-12-05..18 -> end 2027-01-05..20)
    m18_year, m18_month = snapshot_months[17]
    active_days = (5, 11, 18)
    active_end_offsets = (6, 14, 21)
    for day, end_offset in zip(active_days, active_end_offsets):
        raw_start = _month_date(m18_year, m18_month, day)
        # Ensure at least 7 full days elapsed before as_of_date for interim 7d window.
        start = min(raw_start, as_of_date - timedelta(days=7))
        end = as_of_date + timedelta(days=end_offset)
        specs.append(
            _CampaignSpec(
                external_key=f"cmp-{cmp_num:04d}",
                split="active",
                status="active",
                start_date=start,
                end_date=end,
                final_measured_at=None,
            )
        )
        cmp_num += 1

    # Upcoming (early next month): 3 campaigns (2 planned + 1 draft; zero results)
    upcoming_specs = (("planned", 3, 19), ("planned", 8, 28), ("draft", 13, 37))
    for status, start_offset, end_offset in upcoming_specs:
        specs.append(
            _CampaignSpec(
                external_key=f"cmp-{cmp_num:04d}",
                split="upcoming",
                status=status,
                start_date=as_of_date + timedelta(days=start_offset),
                end_date=as_of_date + timedelta(days=end_offset),
                final_measured_at=None,
            )
        )
        cmp_num += 1

    assert len(specs) == 80
    return specs


def _find_latest_baseline_snapshot(
    profile_month_map: dict[tuple[int, int], CreatorMetricSnapshot],
    start_date: date,
) -> CreatorMetricSnapshot | None:
    """Return the latest snapshot for a profile captured at or before campaign start UTC."""
    campaign_start_utc = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    eligible = [
        snapshot
        for snapshot in profile_month_map.values()
        if snapshot.captured_at <= campaign_start_utc
    ]
    if not eligible:
        return None
    return max(eligible, key=lambda snap: snap.captured_at)


def _generate_campaigns_participations_results(
    rng: Random,
    brands: list[Brand],
    creators: list[Creator],
    profiles: list[CreatorPlatformProfile],
    snapshots_by_profile_month: dict[UUID, dict[tuple[int, int], CreatorMetricSnapshot]],
    snapshot_months: tuple[tuple[int, int], ...],
    as_of_date: date,
    *,
    random_seed: int,
    seed_version: str,
) -> tuple[
    list[Campaign],
    list[CampaignParticipation],
    list[CampaignResult],
    dict[UUID, SplitName],
]:
    specs = _build_campaign_schedule(rng, snapshot_months, as_of_date)
    as_of_utc = datetime.combine(as_of_date, time.min, tzinfo=timezone.utc)

    profiles_by_creator: dict[UUID, list[CreatorPlatformProfile]] = {}
    for profile in profiles:
        profiles_by_creator.setdefault(profile.creator_id, []).append(profile)

    # Exact average 7 participations/campaign -> 560 total (bounds 4..12 per campaign).
    part_counts = _build_balanced_participation_counts(rng, total_campaigns=len(specs), target_avg=7)

    campaigns: list[Campaign] = []
    participations: list[CampaignParticipation] = []
    results: list[CampaignResult] = []
    campaign_splits: dict[UUID, SplitName] = {}

    for idx, (spec, target_count) in enumerate(zip(specs, part_counts)):
        brand = brands[idx % len(brands)]
        objective = rng.choice(CAMPAIGN_OBJECTIVES)
        target_category = brand.industry
        target_region = brand.primary_region if rng.random() < 0.7 else rng.choice(_REGIONS)
        target_platform = None if rng.random() < 0.45 else rng.choice(PLATFORMS)
        risk_ceiling = _quantize_rate(rng.uniform(0.20, 0.55), low=0.05, high=0.95)
        name = (
            f"{brand.name} {rng.choice(_CAMPAIGN_SEASONS)} "
            f"{rng.choice(_CAMPAIGN_NOUNS)} {idx + 1:02d}"
        )

        # Prefer creators matching category/platform, then fill from remaining pool.
        preferred = [
            creator
            for creator in creators
            if creator.primary_category == target_category
            and (
                target_platform is None
                or any(p.platform == target_platform for p in profiles_by_creator[creator.id])
            )
        ]
        fallback = [creator for creator in creators if creator not in preferred]
        rng.shuffle(preferred)
        rng.shuffle(fallback)
        selected_creators = (preferred + fallback)[:target_count]

        campaign_id = deterministic_uuid(
            "campaign",
            spec.external_key,
            random_seed=random_seed,
            seed_version=seed_version,
        )
        campaign_created_at = min(
            datetime.combine(spec.start_date, time.min, tzinfo=timezone.utc),
            as_of_utc,
        )

        pending_participations: list[
            tuple[CampaignParticipation, CreatorPlatformProfile, CreatorMetricSnapshot | None]
        ] = []
        total_agreed_fee = Decimal("0.00")

        if spec.status == "completed":
            part_status = "completed"
        elif spec.status == "active":
            part_status = "contracted"
        else:
            part_status = "shortlisted"

        for creator in selected_creators:
            creator_profiles = profiles_by_creator[creator.id]
            matching_profiles = (
                [p for p in creator_profiles if p.platform == target_platform]
                if target_platform is not None
                else creator_profiles
            )
            profile = rng.choice(matching_profiles or creator_profiles)
            baseline = _find_latest_baseline_snapshot(
                snapshots_by_profile_month[profile.id],
                spec.start_date,
            )

            deliverables_count = rng.randint(1, 3)
            agreed_fee_raw = float(profile.estimated_fee_usd) * deliverables_count * rng.uniform(0.86, 1.16)
            agreed_fee = _quantize_positive_money(agreed_fee_raw)
            total_agreed_fee += agreed_fee

            content_format = rng.choice(_PLATFORM_CONTENT_FORMATS[profile.platform])
            participation = CampaignParticipation(
                id=deterministic_uuid(
                    "participation",
                    f"{spec.external_key}:{creator.external_key}",
                    random_seed=random_seed,
                    seed_version=seed_version,
                ),
                campaign_id=campaign_id,
                creator_id=creator.id,
                profile_id=profile.id,
                baseline_snapshot_id=baseline.id if baseline is not None else None,
                status=part_status,
                agreed_fee_usd=agreed_fee,
                deliverables_count=deliverables_count,
                content_format=content_format,
                is_exclusive=(rng.random() < 0.22),
                currency="USD",
                is_synthetic=True,
                data_source="synthetic",
                seed_version=seed_version,
                created_at=campaign_created_at,
                updated_at=campaign_created_at,
            )
            pending_participations.append((participation, profile, baseline))

        # Campaign budget always covers planned participation spend with realistic headroom.
        budget_usd = _quantize_positive_money(
            float(total_agreed_fee) * rng.uniform(1.08, 1.45)
        )
        campaign = Campaign(
            id=campaign_id,
            brand_id=brand.id,
            external_key=spec.external_key,
            name=name,
            objective=objective,
            status=spec.status,
            target_category=target_category,
            target_region=target_region,
            target_platform=target_platform,
            budget_usd=budget_usd,
            risk_ceiling=risk_ceiling,
            currency="USD",
            start_date=spec.start_date,
            end_date=spec.end_date,
            notes=f"Synthetic {spec.split} cohort campaign ({seed_version}).",
            is_synthetic=True,
            data_source="synthetic",
            seed_version=seed_version,
            created_at=campaign_created_at,
            updated_at=campaign_created_at,
        )
        campaigns.append(campaign)
        campaign_splits[campaign_id] = spec.split

        t0_utc = datetime.combine(spec.start_date, time.min, tzinfo=timezone.utc)
        interim_7d_utc = t0_utc + timedelta(days=7)

        for participation, profile, baseline in pending_participations:
            participations.append(participation)

            if spec.status in ("planned", "draft"):
                continue

            full_metrics = _simulate_outcome_metrics(
                rng,
                campaign=campaign,
                participation=participation,
                profile=profile,
                baseline=baseline,
            )
            attribution_model = rng.choices(
                _ATTRIBUTION_MODELS,
                weights=_ATTRIBUTION_WEIGHTS,
                k=1,
            )[0]
            ctc_full, vtc_full = _split_conversions(
                rng,
                total_conversions=full_metrics["conversions"],
                attribution_model=attribution_model,
            )

            if spec.status == "completed":
                assert spec.final_measured_at is not None
                # ~20% of completed participations also retain an interim 7d snapshot.
                if rng.random() < 0.20:
                    interim_metrics = _scale_cumulative_interim(
                        rng,
                        full_impressions=full_metrics["impressions"],
                        full_reach=full_metrics["reach"],
                        full_engagements=full_metrics["engagements"],
                        full_clicks=full_metrics["clicks"],
                        full_ctc=ctc_full,
                        full_vtc=vtc_full,
                        full_revenue=full_metrics["attributed_revenue_usd"],
                        full_emv=full_metrics["estimated_emv_usd"],
                    )
                    results.append(
                        _make_result(
                            campaign_key=spec.external_key,
                            participation=participation,
                            measurement_window="7d",
                            is_final=False,
                            measured_at=interim_7d_utc,
                            attribution_model=attribution_model,
                            metrics=interim_metrics,
                            random_seed=random_seed,
                            seed_version=seed_version,
                        )
                    )

                final_result_metrics = {
                    "impressions": full_metrics["impressions"],
                    "reach": full_metrics["reach"],
                    "engagements": full_metrics["engagements"],
                    "clicks": full_metrics["clicks"],
                    "click_through_conversions": ctc_full,
                    "view_through_conversions": vtc_full,
                    "conversions": ctc_full + vtc_full,
                    "attributed_revenue_usd": full_metrics["attributed_revenue_usd"],
                    "estimated_emv_usd": full_metrics["estimated_emv_usd"],
                }
                results.append(
                    _make_result(
                        campaign_key=spec.external_key,
                        participation=participation,
                        measurement_window="final",
                        is_final=True,
                        measured_at=spec.final_measured_at,
                        attribution_model=attribution_model,
                        metrics=final_result_metrics,
                        random_seed=random_seed,
                        seed_version=seed_version,
                    )
                )
            elif spec.status == "active":
                # Active participations may record interim 7d results only (never 'final').
                interim_metrics = _scale_cumulative_interim(
                    rng,
                    full_impressions=full_metrics["impressions"],
                    full_reach=full_metrics["reach"],
                    full_engagements=full_metrics["engagements"],
                    full_clicks=full_metrics["clicks"],
                    full_ctc=ctc_full,
                    full_vtc=vtc_full,
                    full_revenue=full_metrics["attributed_revenue_usd"],
                    full_emv=full_metrics["estimated_emv_usd"],
                )
                results.append(
                    _make_result(
                        campaign_key=spec.external_key,
                        participation=participation,
                        measurement_window="7d",
                        is_final=False,
                        measured_at=interim_7d_utc,
                        attribution_model=attribution_model,
                        metrics=interim_metrics,
                        random_seed=random_seed,
                        seed_version=seed_version,
                    )
                )

    return campaigns, participations, results, campaign_splits


def _build_balanced_participation_counts(
    rng: Random,
    *,
    total_campaigns: int,
    target_avg: int,
) -> list[int]:
    """Generate counts in ``[4, 12]`` whose sum equals ``total_campaigns * target_avg``."""
    target_total = total_campaigns * target_avg
    counts = [rng.randint(4, 10) for _ in range(total_campaigns)]
    while sum(counts) < target_total:
        idx = rng.randrange(total_campaigns)
        if counts[idx] < 12:
            counts[idx] += 1
    while sum(counts) > target_total:
        idx = rng.randrange(total_campaigns)
        if counts[idx] > 4:
            counts[idx] -= 1
    return counts


def _simulate_outcome_metrics(
    rng: Random,
    *,
    campaign: Campaign,
    participation: CampaignParticipation,
    profile: CreatorPlatformProfile,
    baseline: CreatorMetricSnapshot | None,
) -> dict[str, Any]:
    """Simulate realistic, noisy final campaign metrics driven by baseline creator signals."""
    base_views = baseline.avg_views if baseline is not None else 25_000
    base_er = float(baseline.engagement_rate) if baseline is not None else 0.035
    authenticity = (
        float(baseline.audience_authenticity_score)
        if baseline is not None and baseline.audience_authenticity_score is not None
        else 0.85
    )

    # Category & platform alignment boost with lognormal residual noise (no perfect fit).
    match_bonus = 1.0
    if profile.niche == campaign.target_category:
        match_bonus *= 1.12
    if campaign.target_platform is None or profile.platform == campaign.target_platform:
        match_bonus *= 1.06
    noise = math.exp(rng.gauss(0.0, 0.28))

    impressions = max(
        500,
        int(round(base_views * participation.deliverables_count * 1.35 * match_bonus * noise)),
    )
    reach = max(1, min(impressions, int(round(impressions * rng.uniform(0.62, 0.88)))))
    eng_mult = rng.uniform(0.75, 1.30) * authenticity
    engagements = max(0, int(round(impressions * base_er * eng_mult)))
    ctr = min(max(rng.uniform(0.008, 0.042) * authenticity * match_bonus, 0.002), 0.12)
    clicks = max(0, min(impressions, int(round(impressions * ctr))))

    obj_mult = _OBJECTIVE_CONVERSION_MULT[campaign.objective]
    # Total conversion events (can legitimately exceed clicks in rare repeat/view-through cases).
    cvr_from_impr = rng.uniform(0.0005, 0.0028) * obj_mult * authenticity * noise
    conversions = max(0, int(round(impressions * cvr_from_impr)))

    aov_low, aov_high = _OBJECTIVE_AOV_USD[campaign.objective]
    aov = rng.uniform(aov_low, aov_high)
    attributed_revenue = _quantize_money(conversions * aov * rng.uniform(0.85, 1.18))
    emv: Decimal | None = (
        None
        if rng.random() < 0.10
        else _quantize_money((impressions / 1000.0) * rng.uniform(14.0, 28.0) + engagements * 0.25)
    )

    return {
        "impressions": impressions,
        "reach": reach,
        "engagements": engagements,
        "clicks": clicks,
        "conversions": conversions,
        "attributed_revenue_usd": attributed_revenue,
        "estimated_emv_usd": emv,
    }


def _split_conversions(
    rng: Random,
    *,
    total_conversions: int,
    attribution_model: str,
) -> tuple[int, int]:
    if attribution_model == "click_through":
        return total_conversions, 0
    if attribution_model == "view_through":
        return 0, total_conversions
    click_share = rng.uniform(0.40, 0.80)
    ctc = int(round(total_conversions * click_share))
    ctc = min(max(ctc, 0), total_conversions)
    return ctc, total_conversions - ctc


def _scale_cumulative_interim(
    rng: Random,
    *,
    full_impressions: int,
    full_reach: int,
    full_engagements: int,
    full_clicks: int,
    full_ctc: int,
    full_vtc: int,
    full_revenue: Decimal,
    full_emv: Decimal | None,
) -> dict[str, Any]:
    """Scale final cumulative metrics down to an interim 7d snapshot preserving monotonicity."""
    frac = rng.uniform(0.32, 0.72)
    impressions = min(full_impressions, int(round(full_impressions * frac)))
    reach = min(impressions, full_reach, int(round(full_reach * min(1.0, frac * 1.06))))
    engagements = min(full_engagements, int(round(full_engagements * frac)))
    clicks = min(impressions, full_clicks, int(round(full_clicks * frac)))
    ctc = min(full_ctc, int(round(full_ctc * frac)))
    vtc = min(full_vtc, int(round(full_vtc * frac)))
    revenue = min(full_revenue, _quantize_money(float(full_revenue) * frac))
    emv = (
        None
        if full_emv is None
        else min(full_emv, _quantize_money(float(full_emv) * frac))
    )
    return {
        "impressions": impressions,
        "reach": reach,
        "engagements": engagements,
        "clicks": clicks,
        "click_through_conversions": ctc,
        "view_through_conversions": vtc,
        "conversions": ctc + vtc,
        "attributed_revenue_usd": revenue,
        "estimated_emv_usd": emv,
    }


def _make_result(
    *,
    campaign_key: str,
    participation: CampaignParticipation,
    measurement_window: str,
    is_final: bool,
    measured_at: datetime,
    attribution_model: str,
    metrics: dict[str, Any],
    random_seed: int,
    seed_version: str,
) -> CampaignResult:
    result_key = f"{campaign_key}:{participation.id}:{measurement_window}"
    return CampaignResult(
        id=deterministic_uuid(
            "result",
            result_key,
            random_seed=random_seed,
            seed_version=seed_version,
        ),
        participation_id=participation.id,
        measurement_window=measurement_window,
        is_final=is_final,
        measured_at=measured_at,
        attribution_model=attribution_model,
        impressions=metrics["impressions"],
        reach=metrics["reach"],
        engagements=metrics["engagements"],
        clicks=metrics["clicks"],
        click_through_conversions=metrics["click_through_conversions"],
        view_through_conversions=metrics["view_through_conversions"],
        conversions=metrics["conversions"],
        attributed_revenue_usd=metrics["attributed_revenue_usd"],
        estimated_emv_usd=metrics["estimated_emv_usd"],
        currency="USD",
        is_synthetic=True,
        data_source="synthetic",
        seed_version=seed_version,
        created_at=measured_at,
        updated_at=measured_at,
    )


def generate_synthetic_dataset(
    *,
    settings: Settings | None = None,
    random_seed: int | None = None,
    seed_version: str | None = None,
    dataset_as_of: datetime | None = None,
) -> SyntheticDataset:
    """Generate the complete, deterministic M2.1 synthetic dataset in memory.

    Uses ``Settings`` defaults (``random_seed=42``, ``seed_version='v1.0.0'``,
    ``dataset_as_of=2026-12-30T00:00:00Z``) unless overridden explicitly.
    """
    cfg = settings if settings is not None else get_settings()
    resolved_seed = cfg.random_seed if random_seed is None else random_seed
    resolved_version = cfg.seed_version if seed_version is None else seed_version.strip()
    resolved_as_of = cfg.dataset_as_of if dataset_as_of is None else dataset_as_of

    if not resolved_version:
        raise ValueError("seed_version must be non-empty.")
    if resolved_as_of.tzinfo is None or resolved_as_of.utcoffset() is None:
        raise ValueError("dataset_as_of must be timezone-aware.")
    as_of_utc = resolved_as_of.astimezone(timezone.utc)
    as_of_date = as_of_utc.date()

    rng = Random(resolved_seed)
    snapshot_months = _build_snapshot_months(as_of_date)
    entity_created_at = datetime(
        snapshot_months[0][0],
        snapshot_months[0][1],
        1,
        0,
        0,
        0,
        tzinfo=timezone.utc,
    )

    brands = _generate_brands(
        rng,
        random_seed=resolved_seed,
        seed_version=resolved_version,
        created_at=entity_created_at,
    )
    creators = _generate_creators(
        rng,
        random_seed=resolved_seed,
        seed_version=resolved_version,
        created_at=entity_created_at,
    )
    profiles, snapshots, snapshots_by_profile_month = _generate_profiles_and_snapshots(
        rng,
        creators,
        snapshot_months,
        random_seed=resolved_seed,
        seed_version=resolved_version,
        created_at=entity_created_at,
    )
    campaigns, participations, results, campaign_splits = _generate_campaigns_participations_results(
        rng,
        brands,
        creators,
        profiles,
        snapshots_by_profile_month,
        snapshot_months,
        as_of_date,
        random_seed=resolved_seed,
        seed_version=resolved_version,
    )

    return SyntheticDataset(
        random_seed=resolved_seed,
        seed_version=resolved_version,
        dataset_as_of=as_of_utc,
        brands=tuple(brands),
        creators=tuple(creators),
        creator_platform_profiles=tuple(profiles),
        creator_metric_snapshots=tuple(snapshots),
        campaigns=tuple(campaigns),
        campaign_participations=tuple(participations),
        campaign_results=tuple(results),
        campaign_splits=campaign_splits,
    )
