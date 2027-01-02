"""Pydantic request and response schemas for ML prediction and evaluation endpoints."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class CreatorPredictionRequest(BaseModel):
    """Pre-campaign creator features accepted by the M3.3 prediction endpoint.

    Final campaign outcome fields are forbidden via ``extra="forbid"`` to prevent
    target leakage through the API.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    creator_id: str | None = Field(default=None, max_length=128)
    campaign_id: str | None = Field(default=None, max_length=128)
    as_of_date: date | None = Field(default=None)
    snapshot_captured_at: datetime | None = Field(default=None)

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
    audience_relevance_score: float | None = Field(default=None, ge=0, le=1)
    estimated_fee_usd: float | None = Field(default=None, ge=0)
    deliverables_count: float | None = Field(default=None, ge=1)
    historical_campaign_count: int | None = Field(default=None, ge=0)
    historical_avg_engagement_rate: float | None = Field(default=None, ge=0, le=1)
    historical_avg_ctr: float | None = Field(default=None, ge=0, le=1)
    historical_avg_conversion_rate: float | None = Field(default=None, ge=0, le=1)
    historical_avg_roas: float | None = Field(default=None, ge=0)

    platform: str | None = Field(default=None, max_length=64)
    tier: str | None = Field(default=None, max_length=64)
    primary_category: str | None = Field(default=None, max_length=128)
    niche: str | None = Field(default=None, max_length=128)
    country_code: str | None = Field(default=None, max_length=16)
    primary_language: str | None = Field(default=None, max_length=32)
    campaign_objective: str | None = Field(default=None, max_length=64)
    campaign_target_category: str | None = Field(default=None, max_length=128)
    campaign_target_region: str | None = Field(default=None, max_length=128)


class CreatorPredictionResponse(BaseModel):
    """Structured response for a single creator performance prediction."""

    model_config = ConfigDict(extra="forbid")

    target: str
    predicted_value: float
    model_version: str
    algorithm: str | None = None
    is_preliminary: bool
    is_synthetic: bool
    prediction_interval_low: float | None = None
    prediction_interval_high: float | None = None
    residual_std_error: float | None = None
    uncertainty_method: str | None = None


class CampaignInput(BaseModel):
    """Pre-campaign metadata used by campaign prediction and risk assessment."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    campaign_id: str | None = Field(default=None, max_length=128)
    budget_usd: float | None = Field(default=None, gt=0)
    risk_ceiling: float | None = Field(default=None, ge=0, le=1)
    duration_days: float | None = Field(default=None, gt=0)
    start_date: date | None = Field(default=None)
    end_date: date | None = Field(default=None)
    objective: str | None = Field(default=None, max_length=64)
    target_category: str | None = Field(default=None, max_length=128)
    target_region: str | None = Field(default=None, max_length=128)
    target_platform: str | None = Field(default=None, max_length=64)
    currency: str | None = Field(default="USD", max_length=16)
    total_estimated_creator_fees_usd: float | None = Field(default=None, ge=0)


class CampaignCreatorInput(CreatorPredictionRequest):
    """Creator entry included in a campaign prediction or risk request."""

    creator_id: str | None = Field(default=None, max_length=128)
    agreed_fee_usd: float | None = Field(default=None, ge=0)


class CampaignPredictionRequest(BaseModel):
    """Request payload for campaign performance prediction and risk assessment."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    campaign: CampaignInput
    creators: list[CampaignCreatorInput] = Field(..., min_length=1, max_length=200)


class CampaignCreatorPredictionItem(BaseModel):
    """Per-creator breakdown within a campaign prediction response."""

    model_config = ConfigDict(extra="forbid")

    creator_id: str | None
    raw_predicted_engagement_rate: float
    predicted_engagement_rate: float
    prediction_interval_low: float | None = None
    prediction_interval_high: float | None = None
    was_clipped: bool
    avg_views: float | None
    deliverables_count: float | None
    expected_impressions: float | None
    expected_engagements: float | None
    fee_usd: float | None


class CampaignContextResponse(BaseModel):
    """Aggregated pre-campaign context returned with campaign predictions."""

    model_config = ConfigDict(extra="forbid")

    budget_usd: float | None
    duration_days: float | None
    objective: str | None
    target_category: str | None
    target_region: str | None
    target_platform: str | None
    total_estimated_creator_fees_usd: float | None
    fee_to_budget_ratio: float | None
    mean_followers: float | None
    mean_trust_score: float | None
    audience_relevance_score: float | None


class CampaignPredictionResponse(BaseModel):
    """Structured campaign performance prediction returned by M3.4."""

    model_config = ConfigDict(extra="forbid")

    campaign_id: str | None
    campaign_model_version: str
    creator_model_version: str
    is_preliminary: bool
    is_synthetic: bool
    impressions_formula: str
    rate_basis: Literal["impressions_weighted", "unweighted_creator_mean", "unavailable"]
    creator_count: int
    predicted_creator_count: int
    impressions_creator_count: int
    expected_impressions: float | None
    expected_engagements: float | None
    expected_engagements_low: float | None = None
    expected_engagements_high: float | None = None
    expected_engagement_rate: float | None
    expected_engagement_rate_low: float | None = None
    expected_engagement_rate_high: float | None = None
    residual_std_error: float | None = None
    uncertainty_method: str | None = None
    uncertainty_note: str | None = None
    expected_cpm_usd: float | None
    expected_cost_per_engagement_usd: float | None
    campaign_context: CampaignContextResponse
    creator_predictions: list[CampaignCreatorPredictionItem]
    warnings: list[str]


class RiskFactorResponse(BaseModel):
    """Single assessed heuristic risk factor."""

    model_config = ConfigDict(extra="forbid")

    score: float
    level: Literal["LOW", "MEDIUM", "HIGH"]
    status: Literal["assessed", "insufficient_data"]
    weight: float
    weighted_score: float
    metric_name: str
    metric_value: float | None
    thresholds: dict[str, Any]
    explanation: str
    basis: str | None = None
    hhi: float | None = None
    max_share: float | None = None
    reasons: list[str] | None = None


class CampaignRiskResponse(BaseModel):
    """Structured campaign risk assessment returned by M3.5."""

    model_config = ConfigDict(extra="forbid")

    campaign_id: str | None
    risk_model_version: str
    thresholds_version: str
    campaign_model_version: str | None
    creator_model_version: str | None
    is_preliminary: bool
    is_synthetic: bool
    overall_risk_score: float
    overall_risk_level: Literal["LOW", "MEDIUM", "HIGH"]
    level_thresholds: dict[str, float]
    risk_ceiling: float | None
    exceeds_risk_ceiling: bool | None
    risk_factors: dict[str, RiskFactorResponse]
    summary: str
    warnings: list[str]


class RegressionMetricsResponse(BaseModel):
    """Regression metric summary without exposing raw individual rows."""

    model_config = ConfigDict(extra="forbid")

    n_samples: int | None = None
    n_skipped: int | None = None
    mae: float | None = None
    rmse: float | None = None
    r2: float | None = None


class BaselineComparisonResponse(BaseModel):
    """Comparison deltas of a model relative to its baseline."""

    model_config = ConfigDict(extra="forbid")

    mae_delta: float | None
    rmse_delta: float | None
    r2_delta: float | None
    mae_improvement_pct: float | None
    rmse_improvement_pct: float | None
    beats_baseline_mae: bool | None
    beats_baseline_rmse: bool | None
    beats_baseline_r2: bool | None


class ModelEvaluationSummaryResponse(BaseModel):
    """Sanitized M3.6 evaluation summary safe to expose via the API."""

    model_config = ConfigDict(extra="forbid")

    evaluation_version: str
    data_mode: Literal["synthetic", "real"]
    is_synthetic: bool
    is_preliminary: bool
    is_production_ready: bool
    model_status: str
    sample_sizes: dict[str, int | None]
    leakage_controls: dict[str, Any]
    creator_model: dict[str, Any]
    campaign_prediction: dict[str, Any]
    risk_summary: dict[str, Any]
    limitations: list[str]
