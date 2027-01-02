"""Pydantic schemas for campaign budget optimization inputs and constraints (M4.1).

Defines the optimization problem structure, business constraints, objective
metadata, and validation/eligibility reports. Does NOT implement a solver.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.db.models.mixins import CAMPAIGN_OBJECTIVES, CREATOR_TIERS, PLATFORMS

OptimizationObjective = Literal[
    "maximize_expected_engagements",
    "maximize_expected_impressions",
    "maximize_engagement_rate",
]
RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]
IssueSeverity = Literal["error", "warning"]


class CampaignConstraintConfig(BaseModel):
    """Budget, roster, allocation, eligibility, schedule, and risk constraints."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    total_budget_usd: float = Field(..., gt=0, description="Total campaign budget in USD.")
    currency: Literal["USD"] = Field(
        default="USD",
        description="Matches backend DB USD-only currency invariant.",
    )
    min_creators: int = Field(default=1, ge=1, description="Minimum selected creators.")
    max_creators: int | None = Field(default=None, ge=1, description="Maximum selected creators.")

    min_allocation_per_creator_usd: float | None = Field(
        default=None, ge=0, description="Minimum spend allocated to any selected creator (USD)."
    )
    max_allocation_per_creator_usd: float | None = Field(
        default=None, gt=0, description="Maximum absolute spend per selected creator (USD)."
    )
    max_budget_share_per_creator: float | None = Field(
        default=None,
        gt=0,
        le=1,
        description="Maximum share of total_budget_usd allocated to a single creator (0, 1].",
    )

    max_risk_score: float | None = Field(
        default=0.35,
        ge=0,
        le=1,
        description="Maximum acceptable M3.5 overall_risk_score [0, 1]. Matches Campaign.risk_ceiling default.",
    )
    max_risk_level: RiskLevel | None = Field(
        default=None,
        description="Optional maximum acceptable M3.5 overall_risk_level.",
    )

    allowed_platforms: list[str] | None = Field(
        default=None, description="Optional allow-list of supported creator platforms."
    )
    required_categories: list[str] | None = Field(
        default=None,
        description="Optional allow-list matching creator primary_category or profile niche.",
    )
    allowed_countries: list[str] | None = Field(
        default=None, description="Optional allow-list of ISO-2 uppercase country codes."
    )
    required_language: str | None = Field(
        default=None, min_length=2, max_length=16, description="Optional required primary_language."
    )
    max_mega_creators: int | None = Field(
        default=None,
        ge=0,
        description="Optional maximum number of selected creators with tier == 'mega'.",
    )
    min_trust_score: float | None = Field(
        default=None, ge=0, le=1, description="Optional minimum M3.2 trust_score [0, 1]."
    )
    require_active: bool = Field(
        default=True, description="Require creator/profile is_active flag to be True."
    )
    exclude_suspicious_spike: bool = Field(
        default=False, description="Exclude creators with suspicious_spike_flag == True."
    )

    min_deliverables_per_creator: int | None = Field(
        default=None, ge=1, description="Minimum deliverables required per selected creator."
    )
    max_deliverables_per_creator: int | None = Field(
        default=None, ge=1, description="Maximum deliverables allowed per selected creator."
    )
    campaign_duration_days: int | None = Field(
        default=None, ge=1, description="Inclusive campaign duration in days."
    )
    start_date: date | None = Field(default=None, description="Planned campaign start date.")
    end_date: date | None = Field(default=None, description="Planned campaign end date.")

    @field_validator("allowed_platforms", mode="before")
    @classmethod
    def _validate_platforms(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, list) or not value:
            raise ValueError("allowed_platforms must be a non-empty list when provided.")
        normalized: list[str] = []
        allowed = set(PLATFORMS)
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("Each platform must be a non-empty string.")
            platform = item.strip().lower()
            if platform not in allowed:
                raise ValueError(f"Unsupported platform '{platform}'. Allowed: {sorted(allowed)}.")
            if platform not in normalized:
                normalized.append(platform)
        return normalized

    @field_validator("required_categories", mode="before")
    @classmethod
    def _normalize_categories(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, list) or not value:
            raise ValueError("required_categories must be a non-empty list when provided.")
        normalized: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("Each category must be a non-empty string.")
            category = item.strip().casefold()
            if category not in normalized:
                normalized.append(category)
        return normalized

    @field_validator("allowed_countries", mode="before")
    @classmethod
    def _validate_countries(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, list) or not value:
            raise ValueError("allowed_countries must be a non-empty list when provided.")
        normalized: list[str] = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError("Each country code must be a 2-letter ISO code string.")
            code = item.strip().upper()
            if len(code) != 2 or not code.isalpha():
                raise ValueError(f"Invalid ISO-2 country code '{item}'.")
            if code not in normalized:
                normalized.append(code)
        return normalized

    @field_validator("required_language", mode="before")
    @classmethod
    def _normalize_language(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError("required_language must be a non-empty string when provided.")
        return value.strip().lower()

    @model_validator(mode="after")
    def _validate_consistency(self) -> "CampaignConstraintConfig":
        if self.max_creators is not None and self.min_creators > self.max_creators:
            raise ValueError("min_creators cannot exceed max_creators.")

        if (
            self.min_allocation_per_creator_usd is not None
            and self.max_allocation_per_creator_usd is not None
            and self.min_allocation_per_creator_usd > self.max_allocation_per_creator_usd
        ):
            raise ValueError(
                "min_allocation_per_creator_usd cannot exceed max_allocation_per_creator_usd."
            )

        effective_max = self.total_budget_usd
        if self.max_allocation_per_creator_usd is not None:
            effective_max = min(effective_max, self.max_allocation_per_creator_usd)
        if self.max_budget_share_per_creator is not None:
            effective_max = min(
                effective_max, self.total_budget_usd * self.max_budget_share_per_creator
            )

        if self.min_allocation_per_creator_usd is not None:
            if self.min_allocation_per_creator_usd > self.total_budget_usd:
                raise ValueError("min_allocation_per_creator_usd cannot exceed total_budget_usd.")
            if self.min_allocation_per_creator_usd > effective_max:
                raise ValueError(
                    "min_allocation_per_creator_usd exceeds effective per-creator allocation cap "
                    f"({effective_max:.2f} USD)."
                )
            if self.min_creators * self.min_allocation_per_creator_usd > self.total_budget_usd:
                raise ValueError(
                    "min_creators * min_allocation_per_creator_usd exceeds total_budget_usd."
                )

        if self.max_budget_share_per_creator is not None:
            if self.min_creators * self.max_budget_share_per_creator < 1.0 - 1e-9 and (
                self.max_creators is None
                or self.max_creators * self.max_budget_share_per_creator < 1.0 - 1e-9
            ):
                # Partial budget utilization is still feasible, so do not fail here;
                # reported as a warning by validate_optimization_problem().
                pass

        if (
            self.min_deliverables_per_creator is not None
            and self.max_deliverables_per_creator is not None
            and self.min_deliverables_per_creator > self.max_deliverables_per_creator
        ):
            raise ValueError("min_deliverables_per_creator cannot exceed max_deliverables_per_creator.")

        if (self.start_date is None) != (self.end_date is None):
            raise ValueError("Both start_date and end_date must be provided together.")
        if self.start_date is not None and self.end_date is not None:
            if self.end_date < self.start_date:
                raise ValueError("end_date cannot precede start_date.")
            derived_days = (self.end_date - self.start_date).days + 1
            if (
                self.campaign_duration_days is not None
                and self.campaign_duration_days != derived_days
            ):
                raise ValueError(
                    f"campaign_duration_days ({self.campaign_duration_days}) conflicts with "
                    f"date range length ({derived_days} days)."
                )
        return self


class CandidateCreatorInput(BaseModel):
    """Existing SpendWise creator/profile/baseline attributes for optimization candidates."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    creator_id: str = Field(..., min_length=1, max_length=128)
    platform: str = Field(..., min_length=1, max_length=32)
    primary_category: str = Field(..., min_length=1, max_length=64)
    niche: str | None = Field(default=None, max_length=64)
    tier: str | None = Field(default=None, max_length=24)
    country_code: str | None = Field(default=None, max_length=2)
    primary_language: str | None = Field(default=None, max_length=16)
    is_active: bool = Field(default=True)
    suspicious_spike_flag: bool | None = Field(default=None)

    estimated_fee_usd: float = Field(..., gt=0)
    min_fee_usd: float | None = Field(default=None, gt=0)
    max_fee_usd: float | None = Field(default=None, gt=0)
    deliverables_count: int = Field(default=1, ge=1)

    followers: float | None = Field(default=None, ge=0)
    follower_growth_rate_30d: float | None = Field(default=None)
    avg_views: float | None = Field(default=None, ge=0)
    avg_likes: float | None = Field(default=None, ge=0)
    avg_comments: float | None = Field(default=None, ge=0)
    avg_shares: float | None = Field(default=None, ge=0)
    engagement_rate: float | None = Field(default=None, ge=0, le=1)
    posts_last_30d: float | None = Field(default=None, ge=0)
    engagement_volatility: float | None = Field(default=None, ge=0, le=1)
    audience_authenticity_score: float | None = Field(default=None, ge=0, le=1)
    brand_safety_score: float | None = Field(default=None, ge=0, le=1)
    trust_score: float | None = Field(default=None, ge=0, le=1)
    historical_campaign_count: int | None = Field(default=None, ge=0)
    historical_avg_engagement_rate: float | None = Field(default=None, ge=0, le=1)
    historical_avg_ctr: float | None = Field(default=None, ge=0, le=1)
    historical_avg_conversion_rate: float | None = Field(default=None, ge=0, le=1)
    historical_avg_roas: float | None = Field(default=None, ge=0)
    snapshot_captured_at: datetime | None = Field(default=None)

    is_synthetic: bool = Field(default=True)

    @field_validator("platform", mode="before")
    @classmethod
    def _validate_platform(cls, value: object) -> object:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("platform must be a non-empty string.")
        platform = value.strip().lower()
        if platform not in PLATFORMS:
            raise ValueError(f"Unsupported platform '{platform}'. Allowed: {sorted(PLATFORMS)}.")
        return platform

    @field_validator("tier", mode="before")
    @classmethod
    def _validate_tier(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError("tier must be a non-empty string when provided.")
        tier = value.strip().lower()
        if tier not in CREATOR_TIERS:
            raise ValueError(f"Unsupported tier '{tier}'. Allowed: {sorted(CREATOR_TIERS)}.")
        return tier

    @field_validator("country_code", mode="before")
    @classmethod
    def _validate_country_code(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("country_code must be a 2-letter ISO code string.")
        code = value.strip().upper()
        if len(code) != 2 or not code.isalpha():
            raise ValueError(f"Invalid ISO-2 country code '{value}'.")
        return code

    @model_validator(mode="after")
    def _validate_fee_bounds(self) -> "CandidateCreatorInput":
        if (
            self.min_fee_usd is not None
            and self.max_fee_usd is not None
            and self.min_fee_usd > self.max_fee_usd
        ):
            raise ValueError("min_fee_usd cannot exceed max_fee_usd.")
        return self


class OptimizationObjectiveDefinition(BaseModel):
    """Formal description of a supported optimization objective."""

    model_config = ConfigDict(extra="forbid")

    name: OptimizationObjective
    direction: Literal["maximize"]
    expression: str
    source_modules: list[str]
    requires_ml_model: bool


MAX_OPTIMIZATION_CANDIDATES = 200


class OptimizationProblemInput(BaseModel):
    """Structured campaign budget optimization problem definition (no solver run)."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    campaign_id: str | None = Field(default=None, max_length=128)
    campaign_objective: str | None = Field(default=None, max_length=32)
    target_region: str | None = Field(default=None, max_length=64)
    optimization_objective: OptimizationObjective = Field(
        default="maximize_expected_engagements"
    )
    constraints: CampaignConstraintConfig
    candidates: list[CandidateCreatorInput] = Field(
        ...,
        min_length=1,
        max_length=MAX_OPTIMIZATION_CANDIDATES,
    )
    is_synthetic: bool = Field(default=True)
    data_source: str = Field(default="synthetic", max_length=32)

    @field_validator("campaign_objective", mode="before")
    @classmethod
    def _validate_campaign_objective(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError("campaign_objective must be a non-empty string when provided.")
        obj = value.strip().lower()
        if obj not in CAMPAIGN_OBJECTIVES:
            raise ValueError(
                f"Unsupported campaign_objective '{obj}'. Allowed: {sorted(CAMPAIGN_OBJECTIVES)}."
            )
        return obj

    @model_validator(mode="after")
    def _validate_unique_candidates(self) -> "OptimizationProblemInput":
        ids = [candidate.creator_id for candidate in self.candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("Candidate creator_id values must be unique.")
        return self


class ConstraintIssue(BaseModel):
    """Single validation error or warning produced during problem validation."""

    model_config = ConfigDict(extra="forbid")

    code: str
    severity: IssueSeverity
    field: str
    message: str


class CreatorEligibilityResult(BaseModel):
    """Eligibility assessment and baseline estimates for one candidate creator."""

    model_config = ConfigDict(extra="forbid")

    creator_id: str
    eligible: bool
    effective_min_fee_usd: float
    effective_max_fee_usd: float
    effective_max_allocation_usd: float
    predicted_engagement_rate: float | None = None
    was_clipped: bool = False
    expected_impressions: float | None = None
    expected_engagements: float | None = None
    exclusion_reasons: list[str]


class OptimizationValidationReport(BaseModel):
    """Structured pre-solver validation and feasibility screening report (M4.1)."""

    model_config = ConfigDict(extra="forbid")

    problem_version: str
    is_valid: bool
    is_potentially_feasible: bool
    is_synthetic: bool
    data_source: str
    campaign_id: str | None
    objective: OptimizationObjectiveDefinition
    effective_max_allocation_per_creator_usd: float
    eligible_creator_count: int
    ineligible_creator_count: int
    min_possible_budget_usd: float | None
    max_possible_budget_usd: float | None
    creator_evaluations: list[CreatorEligibilityResult]
    issues: list[ConstraintIssue]
    unsupported_constraints: list[str]
