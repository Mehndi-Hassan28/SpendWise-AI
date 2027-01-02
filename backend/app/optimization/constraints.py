"""Constraint validation, creator eligibility, and objective definitions (M4.1).

Defines the campaign budget optimization problem using existing SpendWise-AI
models and M3.1–M3.5 outputs. Does NOT run an OR-Tools solver.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

from app.ml.campaign_model import IMPRESSIONS_PER_VIEW_MULTIPLIER
from app.ml.creator_model import (
    DEFAULT_MODEL_PATH,
    load_creator_model_cached,
    predict_creator_performance_raw,
)
from app.ml.feature_engineering import Dataset, load_dataset
from app.ml.risk_model import RISK_LEVEL_LOW_MAX, RISK_LEVEL_MEDIUM_MAX
from app.schemas.optimization import (
    CampaignConstraintConfig,
    CandidateCreatorInput,
    ConstraintIssue,
    CreatorEligibilityResult,
    OptimizationObjective,
    OptimizationObjectiveDefinition,
    OptimizationProblemInput,
    OptimizationValidationReport,
)

PROBLEM_VERSION = "m4.1-budget-constraints-v1"

OBJECTIVE_DEFINITIONS: dict[OptimizationObjective, OptimizationObjectiveDefinition] = {
    "maximize_expected_engagements": OptimizationObjectiveDefinition(
        name="maximize_expected_engagements",
        direction="maximize",
        expression="sum(x_i * avg_views_i * deliverables_i * predicted_engagement_rate_i)",
        source_modules=["M3.3 creator_model", "M3.4 campaign_model"],
        requires_ml_model=True,
    ),
    "maximize_expected_impressions": OptimizationObjectiveDefinition(
        name="maximize_expected_impressions",
        direction="maximize",
        expression="sum(x_i * avg_views_i * deliverables_i)",
        source_modules=["M3.2 feature_engineering", "M3.4 campaign_model"],
        requires_ml_model=False,
    ),
    "maximize_engagement_rate": OptimizationObjectiveDefinition(
        name="maximize_engagement_rate",
        direction="maximize",
        expression=(
            "sum(x_i * expected_engagements_i) / sum(x_i * expected_impressions_i) "
            "(impressions-weighted across selected creators)"
        ),
        source_modules=["M3.3 creator_model", "M3.4 campaign_model"],
        requires_ml_model=True,
    ),
}

UNSUPPORTED_CONSTRAINTS: tuple[str, ...] = (
    "Audience age/gender/geography demographic overlap (audience_summary is null in M3.1).",
    "Deduplicated cross-creator reach (current baseline sums additive impressions).",
    "Conversion, attributed revenue, and ROAS optimization objectives (not yet predicted by M3.3/M3.4).",
    "Competitor/category exclusivity history and creator booking-calendar availability.",
    "Multi-currency FX conversion (backend schemas enforce USD only).",
)


def effective_max_allocation_per_creator(constraints: CampaignConstraintConfig) -> float:
    """Return the tightest per-creator spend cap implied by total, absolute, and share limits."""
    cap = constraints.total_budget_usd
    if constraints.max_allocation_per_creator_usd is not None:
        cap = min(cap, constraints.max_allocation_per_creator_usd)
    if constraints.max_budget_share_per_creator is not None:
        cap = min(cap, constraints.total_budget_usd * constraints.max_budget_share_per_creator)
    return float(cap)


def _effective_creator_fee_bounds(creator: CandidateCreatorInput) -> tuple[float, float]:
    min_fee = creator.min_fee_usd if creator.min_fee_usd is not None else creator.estimated_fee_usd
    max_fee = creator.max_fee_usd if creator.max_fee_usd is not None else creator.estimated_fee_usd
    return float(min_fee), float(max_fee)


def _relevance_indicator(
    niche: str | None,
    primary_category: str,
    target_categories: list[str] | str | None,
) -> float | None:
    if not target_categories:
        return None
    candidate = niche if niche else primary_category
    if not candidate:
        return None
    cand_norm = candidate.strip().casefold()
    if isinstance(target_categories, str):
        return float(cand_norm == target_categories.strip().casefold())
    return float(any(cand_norm == cat.strip().casefold() for cat in target_categories if cat))


def _risk_level_max_score(level: str) -> float:
    if level == "LOW":
        return RISK_LEVEL_LOW_MAX
    if level == "MEDIUM":
        return RISK_LEVEL_MEDIUM_MAX
    return 1.0


def evaluate_creator_eligibility(
    creator: CandidateCreatorInput,
    constraints: CampaignConstraintConfig,
    *,
    campaign_objective: str | None = None,
    target_region: str | None = None,
    bundle: Mapping[str, Any] | None = None,
) -> CreatorEligibilityResult:
    """Check one candidate creator against all supported campaign business constraints."""
    reasons: list[str] = []
    max_alloc = effective_max_allocation_per_creator(constraints)
    min_fee, max_fee = _effective_creator_fee_bounds(creator)

    if constraints.require_active and not creator.is_active:
        reasons.append("inactive_creator")

    if constraints.allowed_platforms is not None and creator.platform not in constraints.allowed_platforms:
        reasons.append(f"platform_not_allowed:{creator.platform}")

    if constraints.required_categories is not None:
        cat_match = creator.primary_category.strip().casefold() in constraints.required_categories
        niche_match = (
            creator.niche is not None
            and creator.niche.strip().casefold() in constraints.required_categories
        )
        if not (cat_match or niche_match):
            reasons.append(f"category_mismatch:{creator.niche or creator.primary_category}")

    if constraints.allowed_countries is not None:
        if creator.country_code is None or creator.country_code not in constraints.allowed_countries:
            reasons.append(f"country_not_allowed:{creator.country_code or 'missing'}")

    if constraints.required_language is not None:
        lang = creator.primary_language.strip().lower() if creator.primary_language else None
        if lang != constraints.required_language:
            reasons.append(f"language_mismatch:{lang or 'missing'}")

    if constraints.exclude_suspicious_spike and creator.suspicious_spike_flag is True:
        reasons.append("suspicious_spike_flagged")

    if constraints.min_trust_score is not None:
        if creator.trust_score is None:
            reasons.append("missing_trust_score")
        elif creator.trust_score < constraints.min_trust_score:
            reasons.append(f"trust_score_below_min:{creator.trust_score:.4f}")

    if (
        constraints.min_deliverables_per_creator is not None
        and creator.deliverables_count < constraints.min_deliverables_per_creator
    ):
        reasons.append(f"deliverables_below_min:{creator.deliverables_count}")
    if (
        constraints.max_deliverables_per_creator is not None
        and creator.deliverables_count > constraints.max_deliverables_per_creator
    ):
        reasons.append(f"deliverables_above_max:{creator.deliverables_count}")

    if min_fee > max_alloc:
        reasons.append(f"min_fee_exceeds_allocation_cap:{min_fee:.2f}>{max_alloc:.2f}")
    if (
        constraints.min_allocation_per_creator_usd is not None
        and max_fee < constraints.min_allocation_per_creator_usd
    ):
        reasons.append(
            f"max_fee_below_min_allocation:{max_fee:.2f}<{constraints.min_allocation_per_creator_usd:.2f}"
        )

    expected_impressions: float | None = None
    if creator.avg_views is not None and creator.avg_views > 0:
        expected_impressions = float(
            creator.avg_views * creator.deliverables_count * IMPRESSIONS_PER_VIEW_MULTIPLIER
        )

    predicted_rate: float | None = None
    was_clipped = False
    expected_engagements: float | None = None
    if bundle is not None:
        target_category = constraints.required_categories[0] if constraints.required_categories else None
        features = {
            "followers": creator.followers,
            "follower_growth_rate_30d": creator.follower_growth_rate_30d,
            "avg_views": creator.avg_views,
            "avg_likes": creator.avg_likes,
            "avg_comments": creator.avg_comments,
            "avg_shares": creator.avg_shares,
            "engagement_rate": creator.engagement_rate,
            "posts_last_30d": creator.posts_last_30d,
            "engagement_volatility": creator.engagement_volatility,
            "audience_authenticity_score": creator.audience_authenticity_score,
            "brand_safety_score": creator.brand_safety_score,
            "trust_score": creator.trust_score,
            "audience_relevance_score": _relevance_indicator(
                creator.niche, creator.primary_category, target_categories
            ),
            "estimated_fee_usd": creator.estimated_fee_usd,
            "deliverables_count": float(creator.deliverables_count),
            "historical_campaign_count": creator.historical_campaign_count,
            "historical_avg_engagement_rate": creator.historical_avg_engagement_rate,
            "historical_avg_ctr": creator.historical_avg_ctr,
            "historical_avg_conversion_rate": creator.historical_avg_conversion_rate,
            "historical_avg_roas": creator.historical_avg_roas,
            "platform": creator.platform,
            "tier": creator.tier,
            "primary_category": creator.primary_category,
            "niche": creator.niche,
            "country_code": creator.country_code,
            "primary_language": creator.primary_language,
            "campaign_objective": campaign_objective,
            "campaign_target_category": target_category,
            "campaign_target_region": target_region,
        }
        raw_pred, _loaded_bundle = predict_creator_performance_raw(features, bundle=bundle)
        raw_float = float(raw_pred)
        predicted_rate = min(1.0, max(0.0, raw_float))
        was_clipped = predicted_rate != raw_float
        if expected_impressions is not None:
            expected_engagements = expected_impressions * predicted_rate

    return CreatorEligibilityResult(
        creator_id=creator.creator_id,
        eligible=len(reasons) == 0,
        effective_min_fee_usd=min_fee,
        effective_max_fee_usd=max_fee,
        effective_max_allocation_usd=max_alloc,
        predicted_engagement_rate=predicted_rate,
        was_clipped=was_clipped,
        expected_impressions=expected_impressions,
        expected_engagements=expected_engagements,
        exclusion_reasons=reasons,
    )


def validate_optimization_problem(
    problem: OptimizationProblemInput,
    *,
    bundle: Mapping[str, Any] | None = None,
    model_path: str | Path | None = None,
    attach_ml_predictions: bool = False,
) -> OptimizationValidationReport:
    """Validate business constraints and screen candidate feasibility without running a solver."""
    constraints = problem.constraints
    issues: list[ConstraintIssue] = []
    objective_def = OBJECTIVE_DEFINITIONS[problem.optimization_objective]
    max_alloc = effective_max_allocation_per_creator(constraints)

    loaded_bundle = bundle
    if attach_ml_predictions and loaded_bundle is None:
        try:
            loaded_bundle = load_creator_model_cached(model_path)
        except Exception:
            issues.append(
                ConstraintIssue(
                    code="ML_MODEL_UNAVAILABLE",
                    severity="warning",
                    field="optimization_objective",
                    message="Saved M3.3 creator model could not be loaded; proceeding without ML estimates.",
                )
            )

    if objective_def.requires_ml_model and loaded_bundle is None:
        issues.append(
            ConstraintIssue(
                code="ML_ESTIMATES_NOT_ATTACHED",
                severity="warning",
                field="optimization_objective",
                message=(
                    f"Objective '{objective_def.name}' requires M3.3 predictions before solving."
                ),
            )
        )

    if (
        constraints.max_risk_score is not None
        and constraints.max_risk_level is not None
        and constraints.max_risk_score > _risk_level_max_score(constraints.max_risk_level)
    ):
        issues.append(
            ConstraintIssue(
                code="RISK_CEILING_STRICTER_BY_LEVEL",
                severity="warning",
                field="constraints.max_risk_level",
                message=(
                    f"max_risk_level='{constraints.max_risk_level}' is tighter than "
                    f"max_risk_score={constraints.max_risk_score:.2f}; level cap governs."
                ),
            )
        )

    if (
        constraints.max_budget_share_per_creator is not None
        and constraints.max_creators is not None
        and constraints.max_creators * constraints.max_budget_share_per_creator < 1.0 - 1e-9
    ):
        max_util = constraints.max_creators * constraints.max_budget_share_per_creator
        issues.append(
            ConstraintIssue(
                code="PARTIAL_BUDGET_UTILIZATION_CAP",
                severity="warning",
                field="constraints.max_budget_share_per_creator",
                message=(
                    f"At most {max_util:.0%} of total_budget_usd can be spent with "
                    f"max_creators={constraints.max_creators} and "
                    f"max_budget_share_per_creator={constraints.max_budget_share_per_creator:.2f}."
                ),
            )
        )

    evaluations = [
        evaluate_creator_eligibility(
            creator,
            constraints,
            campaign_objective=problem.campaign_objective,
            target_region=problem.target_region,
            bundle=loaded_bundle,
        )
        for creator in problem.candidates
    ]
    eligible = [ev for ev in evaluations if ev.eligible]
    eligible_by_id = {ev.creator_id: ev for ev in eligible}
    creator_by_id = {c.creator_id: c for c in problem.candidates}

    eligible_count = len(eligible)
    if eligible_count < constraints.min_creators:
        issues.append(
            ConstraintIssue(
                code="INSUFFICIENT_ELIGIBLE_CREATORS",
                severity="error",
                field="candidates",
                message=(
                    f"Only {eligible_count} eligible creators available, fewer than "
                    f"min_creators={constraints.min_creators}."
                ),
            )
        )

    if constraints.max_mega_creators is not None and eligible_count >= constraints.min_creators:
        non_mega_count = sum(
            1 for cid in eligible_by_id if creator_by_id[cid].tier != "mega"
        )
        min_required_mega = max(0, constraints.min_creators - non_mega_count)
        if min_required_mega > constraints.max_mega_creators:
            issues.append(
                ConstraintIssue(
                    code="MEGA_CREATOR_LIMIT_INFEASIBLE",
                    severity="error",
                    field="constraints.max_mega_creators",
                    message=(
                        f"At least {min_required_mega} mega creator(s) are required to reach "
                        f"min_creators={constraints.min_creators}, exceeding "
                        f"max_mega_creators={constraints.max_mega_creators}."
                    ),
                )
            )

    min_possible_budget: float | None = None
    max_possible_budget: float | None = None
    if eligible_count >= constraints.min_creators:
        # Compute lower bound using each eligible creator's tightest minimum spend.
        min_floor = constraints.min_allocation_per_creator_usd or 0.0
        min_costs = sorted(max(ev.effective_min_fee_usd, min_floor) for ev in eligible)
        min_possible_budget = round(sum(min_costs[: constraints.min_creators]), 2)

        max_roster = (
            min(eligible_count, constraints.max_creators)
            if constraints.max_creators is not None
            else eligible_count
        )
        max_costs = sorted(
            (min(ev.effective_max_fee_usd, max_alloc) for ev in eligible),
            reverse=True,
        )
        max_possible_budget = round(min(constraints.total_budget_usd, sum(max_costs[:max_roster])), 2)

        if min_possible_budget > constraints.total_budget_usd + 1e-9:
            issues.append(
                ConstraintIssue(
                    code="MIN_COST_EXCEEDS_BUDGET",
                    severity="error",
                    field="constraints.total_budget_usd",
                    message=(
                        f"The {constraints.min_creators} lowest-cost eligible creators require "
                        f"at least {min_possible_budget:.2f} USD, exceeding "
                        f"total_budget_usd={constraints.total_budget_usd:.2f}."
                    ),
                )
            )

    has_errors = any(issue.severity == "error" for issue in issues)
    return OptimizationValidationReport(
        problem_version=PROBLEM_VERSION,
        is_valid=True,
        is_potentially_feasible=not has_errors,
        is_synthetic=problem.is_synthetic,
        data_source=problem.data_source,
        campaign_id=problem.campaign_id,
        objective=objective_def,
        effective_max_allocation_per_creator_usd=max_alloc,
        eligible_creator_count=eligible_count,
        ineligible_creator_count=len(evaluations) - eligible_count,
        min_possible_budget_usd=min_possible_budget,
        max_possible_budget_usd=max_possible_budget,
        creator_evaluations=evaluations,
        issues=issues,
        unsupported_constraints=list(UNSUPPORTED_CONSTRAINTS),
    )


def build_optimization_problem_from_dataset(
    campaign_id: str | None = None,
    dataset: Dataset | None = None,
    *,
    optimization_objective: OptimizationObjective = "maximize_expected_engagements",
    min_creators: int = 1,
    max_creators: int | None = None,
    max_budget_share_per_creator: float | None = 0.50,
    min_trust_score: float | None = None,
    exclude_suspicious_spike: bool = False,
) -> OptimizationProblemInput:
    """Build an ``OptimizationProblemInput`` from the M3.1 fixture without inventing fields."""
    loaded = load_dataset() if dataset is None else dataset
    campaigns = list(loaded.get("campaigns", ()))
    if not campaigns:
        raise ValueError("Dataset contains no campaigns.")

    selected = campaigns[0] if campaign_id is None else next(
        (c for c in campaigns if str(c["id"]) == str(campaign_id)),
        None,
    )
    if selected is None:
        raise ValueError(f"Campaign '{campaign_id}' not found in dataset.")

    profiles_by_creator = {
        str(row["creator_id"]): row for row in loaded.get("creator_platform_profiles", ())
    }
    snapshots_by_profile = {
        str(row["profile_id"]): row for row in loaded.get("creator_metric_snapshots", ())
    }
    candidates: list[CandidateCreatorInput] = []
    for creator in loaded.get("creators", ()):
        cid = str(creator["id"])
        profile = profiles_by_creator.get(cid)
        if profile is None:
            continue
        snapshot = snapshots_by_profile.get(str(profile["id"]))
        brand_safety = float(creator["brand_safety_score"]) if creator.get("brand_safety_score") is not None else None
        authenticity = (
            float(snapshot["audience_authenticity_score"])
            if snapshot and snapshot.get("audience_authenticity_score") is not None
            else None
        )
        present_trust = [v for v in (brand_safety, authenticity) if v is not None]
        trust_score = sum(present_trust) / len(present_trust) if present_trust else None
        candidates.append(
            CandidateCreatorInput(
                creator_id=cid,
                platform=profile["platform"],
                primary_category=creator["primary_category"],
                niche=profile.get("niche"),
                tier=profile.get("tier"),
                country_code=creator.get("country_code"),
                primary_language=creator.get("primary_language"),
                is_active=bool(creator.get("is_active", True) and profile.get("is_active", True)),
                suspicious_spike_flag=snapshot.get("suspicious_spike_flag") if snapshot else None,
                estimated_fee_usd=float(profile["estimated_fee_usd"]),
                min_fee_usd=float(profile["min_fee_usd"]) if profile.get("min_fee_usd") is not None else None,
                max_fee_usd=float(profile["max_fee_usd"]) if profile.get("max_fee_usd") is not None else None,
                deliverables_count=1,
                followers=float(snapshot["followers_count"]) if snapshot else None,
                follower_growth_rate_30d=(
                    float(snapshot["follower_growth_rate_30d"])
                    if snapshot and snapshot.get("follower_growth_rate_30d") is not None
                    else None
                ),
                avg_views=float(snapshot["avg_views"]) if snapshot else None,
                avg_likes=float(snapshot["avg_likes"]) if snapshot else None,
                avg_comments=float(snapshot["avg_comments"]) if snapshot else None,
                avg_shares=float(snapshot["avg_shares"]) if snapshot else None,
                engagement_rate=float(snapshot["engagement_rate"]) if snapshot else None,
                posts_last_30d=float(snapshot["posts_last_30d"]) if snapshot else None,
                engagement_volatility=(
                    float(snapshot["engagement_volatility"])
                    if snapshot and snapshot.get("engagement_volatility") is not None
                    else None
                ),
                audience_authenticity_score=authenticity,
                brand_safety_score=brand_safety,
                trust_score=trust_score,
                is_synthetic=bool(creator.get("is_synthetic", False)),
            )
        )

    start_date = date.fromisoformat(str(selected["start_date"]))
    end_date = date.fromisoformat(str(selected["end_date"]))
    duration_days = (end_date - start_date).days + 1
    constraints = CampaignConstraintConfig(
        total_budget_usd=float(selected["budget_usd"]),
        currency=selected.get("currency", "USD"),
        min_creators=min_creators,
        max_creators=max_creators,
        max_budget_share_per_creator=max_budget_share_per_creator,
        max_risk_score=float(selected["risk_ceiling"]) if selected.get("risk_ceiling") is not None else 0.35,
        allowed_platforms=[selected["target_platform"]] if selected.get("target_platform") else None,
        required_categories=[selected["target_category"]] if selected.get("target_category") else None,
        min_trust_score=min_trust_score,
        exclude_suspicious_spike=exclude_suspicious_spike,
        campaign_duration_days=duration_days,
        start_date=start_date,
        end_date=end_date,
    )
    metadata = loaded.get("metadata", {})
    return OptimizationProblemInput(
        campaign_id=str(selected["id"]),
        campaign_objective=selected.get("objective"),
        target_region=selected.get("target_region"),
        optimization_objective=optimization_objective,
        constraints=constraints,
        candidates=candidates,
        is_synthetic=bool(metadata.get("is_synthetic", False)),
        data_source=str(metadata.get("data_mode", "synthetic")),
    )
