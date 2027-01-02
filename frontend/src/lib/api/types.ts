/**
 * TypeScript contracts mirroring SpendWise-AI FastAPI v1 Pydantic schemas.
 * Monetary decimals serialize as strings in domain APIs and numbers in ML/optimizer APIs.
 */

export type DataSource = "synthetic" | "imported" | "manual" | "verified";
export type BrandSafetyTier = "standard" | "strict" | "flexible";
export type Platform = "instagram" | "youtube" | "tiktok" | "x" | "twitch";
export type CreatorTier = "nano" | "micro" | "mid" | "macro" | "mega";
export type CampaignObjective = "awareness" | "traffic" | "conversions" | "launch";
export type CampaignStatus = "draft" | "planned" | "active" | "completed" | "cancelled";
export type ParticipationStatus = "shortlisted" | "contracted" | "completed" | "cancelled" | "rejected";
export type ContentFormat = "reel" | "short" | "video" | "story" | "post" | "stream";
export type MeasurementWindow = "7d" | "14d" | "30d" | "final";
export type AttributionModel = "click_through" | "view_through" | "click_and_view";
export type RiskLevel = "LOW" | "MEDIUM" | "HIGH";
export type OptimizationObjective =
  | "maximize_expected_engagements"
  | "maximize_expected_impressions"
  | "maximize_engagement_rate";

export interface PageResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface ApiErrorDetail {
  field?: string;
  message?: string;
  type?: string;
  code?: string;
  severity?: string;
  solver_status?: string;
  is_synthetic?: boolean;
  data_source?: string;
  [key: string]: unknown;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    request_id?: string | null;
    details?: ApiErrorDetail[] | null;
  };
}

export interface HealthResponse {
  status: string;
  service?: string;
  version?: string;
  environment?: string;
}

// ---------------------------------------------------------------------------
// Brands
// ---------------------------------------------------------------------------

export interface Brand {
  id: string;
  name: string;
  slug: string;
  industry: string;
  primary_region: string;
  brand_safety_tier: BrandSafetyTier;
  typical_monthly_budget_usd: string | null;
  currency: "USD";
  is_synthetic: boolean;
  data_source: DataSource;
  seed_version: string | null;
  created_at: string;
  updated_at: string;
}

export interface BrandCreate {
  name: string;
  slug: string;
  industry: string;
  primary_region: string;
  brand_safety_tier: BrandSafetyTier;
  typical_monthly_budget_usd?: string | null;
  currency?: "USD";
}

// ---------------------------------------------------------------------------
// Creators, Profiles & Metric Snapshots
// ---------------------------------------------------------------------------

export interface CreatorPlatformProfile {
  id: string;
  creator_id: string;
  platform: Platform;
  handle: string;
  profile_url: string | null;
  niche: string;
  tier: CreatorTier;
  estimated_fee_usd: string;
  min_fee_usd: string | null;
  max_fee_usd: string | null;
  currency: "USD";
  is_verified_account: boolean;
  is_active: boolean;
  is_synthetic: boolean;
  data_source: DataSource;
  seed_version: string | null;
  created_at: string;
  updated_at: string;
}

export interface Creator {
  id: string;
  external_key: string;
  display_name: string;
  primary_category: string;
  country_code: string;
  primary_language: string;
  brand_safety_score: string | null;
  is_active: boolean;
  is_synthetic: boolean;
  data_source: DataSource;
  seed_version: string | null;
  created_at: string;
  updated_at: string;
}

export interface CreatorDetail extends Creator {
  profiles: CreatorPlatformProfile[];
}

export interface CreatorCreate {
  external_key: string;
  display_name: string;
  primary_category: string;
  country_code: string;
  primary_language: string;
  brand_safety_score?: string | null;
  is_active?: boolean;
}

export interface CreatorPlatformProfileCreate {
  platform: Platform;
  handle: string;
  profile_url?: string | null;
  niche: string;
  tier: CreatorTier;
  estimated_fee_usd: string;
  min_fee_usd?: string | null;
  max_fee_usd?: string | null;
  currency?: "USD";
  is_verified_account?: boolean;
  is_active?: boolean;
}

export interface MetricSnapshot {
  id: string;
  profile_id: string;
  captured_at: string;
  followers_count: number;
  follower_growth_rate_30d: string | null;
  avg_views: number;
  avg_likes: number;
  avg_comments: number;
  avg_shares: number;
  engagement_rate: string;
  posts_last_30d: number;
  engagement_volatility: string | null;
  audience_authenticity_score: string | null;
  suspicious_spike_flag: boolean;
  audience_summary: Record<string, unknown> | null;
  is_synthetic: boolean;
  data_source: DataSource;
  seed_version: string | null;
  created_at: string;
}

export interface MetricSnapshotCreate {
  captured_at: string;
  followers_count: number;
  follower_growth_rate_30d?: string | null;
  avg_views: number;
  avg_likes: number;
  avg_comments: number;
  avg_shares?: number;
  engagement_rate: string;
  posts_last_30d: number;
  engagement_volatility?: string | null;
  audience_authenticity_score?: string | null;
  suspicious_spike_flag?: boolean;
  audience_summary?: Record<string, unknown> | null;
}

// ---------------------------------------------------------------------------
// Campaigns, Participations & Results
// ---------------------------------------------------------------------------

export interface Campaign {
  id: string;
  brand_id: string;
  external_key: string;
  name: string;
  objective: CampaignObjective;
  status: CampaignStatus;
  target_category: string;
  target_region: string;
  target_platform: Platform | null;
  budget_usd: string;
  risk_ceiling: string;
  currency: "USD";
  start_date: string;
  end_date: string;
  notes: string | null;
  is_synthetic: boolean;
  data_source: DataSource;
  seed_version: string | null;
  created_at: string;
  updated_at: string;
}

export interface CampaignCreate {
  brand_id: string;
  external_key: string;
  name: string;
  objective: CampaignObjective;
  status?: CampaignStatus;
  target_category: string;
  target_region: string;
  target_platform?: Platform | null;
  budget_usd: string;
  risk_ceiling?: string;
  currency?: "USD";
  start_date: string;
  end_date: string;
  notes?: string | null;
}

export interface CampaignUpdate {
  name?: string;
  objective?: CampaignObjective;
  status?: CampaignStatus;
  target_category?: string;
  target_region?: string;
  target_platform?: Platform | null;
  budget_usd?: string;
  risk_ceiling?: string;
  start_date?: string;
  end_date?: string;
  notes?: string | null;
}

export interface CampaignParticipation {
  id: string;
  campaign_id: string;
  creator_id: string;
  profile_id: string;
  baseline_snapshot_id: string | null;
  status: ParticipationStatus;
  agreed_fee_usd: string;
  deliverables_count: number;
  content_format: ContentFormat;
  is_exclusive: boolean;
  currency: "USD";
  is_synthetic: boolean;
  data_source: DataSource;
  seed_version: string | null;
  created_at: string;
  updated_at: string;
}

export interface ParticipationCreate {
  creator_id: string;
  profile_id: string;
  baseline_snapshot_id?: string | null;
  status?: ParticipationStatus;
  agreed_fee_usd: string;
  deliverables_count: number;
  content_format: ContentFormat;
  is_exclusive?: boolean;
  currency?: "USD";
}

export interface ParticipationUpdate {
  status?: ParticipationStatus;
  agreed_fee_usd?: string;
  deliverables_count?: number;
  content_format?: ContentFormat;
  is_exclusive?: boolean;
}

export interface CampaignResult {
  id: string;
  participation_id: string;
  measurement_window: MeasurementWindow;
  is_final: boolean;
  measured_at: string;
  attribution_model: AttributionModel;
  impressions: number;
  reach: number;
  engagements: number;
  clicks: number;
  click_through_conversions: number;
  view_through_conversions: number;
  conversions: number;
  attributed_revenue_usd: string;
  estimated_emv_usd: string | null;
  currency: "USD";
  is_synthetic: boolean;
  data_source: DataSource;
  seed_version: string | null;
  created_at: string;
  updated_at: string;
}

export interface CampaignResultCreate {
  measurement_window: MeasurementWindow;
  is_final: boolean;
  measured_at: string;
  attribution_model?: AttributionModel;
  impressions: number;
  reach: number;
  engagements: number;
  clicks: number;
  click_through_conversions?: number;
  view_through_conversions?: number;
  conversions: number;
  attributed_revenue_usd: string;
  estimated_emv_usd?: string | null;
  currency?: "USD";
}

// ---------------------------------------------------------------------------
// ML Prediction & Risk Assessment (M3.7)
// ---------------------------------------------------------------------------

export interface CreatorPredictionRequest {
  creator_id?: string | null;
  campaign_id?: string | null;
  as_of_date?: string | null;
  snapshot_captured_at?: string | null;
  followers?: number | null;
  follower_growth_rate_30d?: number | null;
  avg_views?: number | null;
  avg_likes?: number | null;
  avg_comments?: number | null;
  avg_shares?: number | null;
  engagement_rate?: number | null;
  posts_last_30d?: number | null;
  engagement_volatility?: number | null;
  audience_authenticity_score?: number | null;
  brand_safety_score?: number | null;
  trust_score?: number | null;
  audience_relevance_score?: number | null;
  estimated_fee_usd?: number | null;
  deliverables_count?: number | null;
  historical_campaign_count?: number | null;
  historical_avg_engagement_rate?: number | null;
  historical_avg_ctr?: number | null;
  historical_avg_conversion_rate?: number | null;
  historical_avg_roas?: number | null;
  platform?: string | null;
  tier?: string | null;
  primary_category?: string | null;
  niche?: string | null;
  country_code?: string | null;
  primary_language?: string | null;
  campaign_objective?: string | null;
  campaign_target_category?: string | null;
  campaign_target_region?: string | null;
}

export interface CreatorPredictionResponse {
  target: string;
  predicted_value: number;
  model_version: string;
  algorithm?: string | null;
  is_preliminary: boolean;
  is_synthetic: boolean;
  prediction_interval_low?: number | null;
  prediction_interval_high?: number | null;
  residual_std_error?: number | null;
  uncertainty_method?: string | null;
}

export interface CampaignCreatorInput extends CreatorPredictionRequest {
  creator_id?: string | null;
  agreed_fee_usd?: number | null;
}

export interface CampaignInput {
  campaign_id?: string | null;
  budget_usd?: number | null;
  risk_ceiling?: number | null;
  duration_days?: number | null;
  start_date?: string | null;
  end_date?: string | null;
  objective?: string | null;
  target_category?: string | null;
  target_region?: string | null;
  target_platform?: string | null;
  currency?: string | null;
  total_estimated_creator_fees_usd?: number | null;
}

export interface CampaignPredictionRequest {
  campaign: CampaignInput;
  creators: CampaignCreatorInput[];
}

export interface CampaignCreatorPredictionItem {
  creator_id: string | null;
  raw_predicted_engagement_rate: number;
  predicted_engagement_rate: number;
  prediction_interval_low?: number | null;
  prediction_interval_high?: number | null;
  was_clipped: boolean;
  avg_views: number | null;
  deliverables_count: number | null;
  expected_impressions: number | null;
  expected_engagements: number | null;
  fee_usd: number | null;
}

export interface CampaignPredictionResponse {
  campaign_id: string | null;
  campaign_model_version: string;
  creator_model_version: string;
  is_preliminary: boolean;
  is_synthetic: boolean;
  impressions_formula: string;
  rate_basis: "impressions_weighted" | "unweighted_creator_mean" | "unavailable";
  creator_count: number;
  predicted_creator_count: number;
  impressions_creator_count: number;
  expected_impressions: number | null;
  expected_engagements: number | null;
  expected_engagements_low?: number | null;
  expected_engagements_high?: number | null;
  expected_engagement_rate: number | null;
  expected_engagement_rate_low?: number | null;
  expected_engagement_rate_high?: number | null;
  residual_std_error?: number | null;
  uncertainty_method?: string | null;
  uncertainty_note?: string | null;
  expected_cpm_usd: number | null;
  expected_cost_per_engagement_usd: number | null;
  campaign_context: Record<string, string | number | null>;
  creator_predictions: CampaignCreatorPredictionItem[];
  warnings: string[];
}

export interface RiskFactorResponse {
  score: number;
  level: RiskLevel;
  status: "assessed" | "insufficient_data";
  weight: number;
  weighted_score: number;
  metric_name: string;
  metric_value: number | null;
  thresholds: Record<string, unknown>;
  explanation: string;
  basis?: string | null;
  hhi?: number | null;
  max_share?: number | null;
  reasons?: string[] | null;
}

export interface CampaignRiskResponse {
  campaign_id: string | null;
  risk_model_version: string;
  thresholds_version: string;
  campaign_model_version: string | null;
  creator_model_version: string | null;
  is_preliminary: boolean;
  is_synthetic: boolean;
  overall_risk_score: number;
  overall_risk_level: RiskLevel;
  level_thresholds: Record<string, number>;
  risk_ceiling: number | null;
  exceeds_risk_ceiling: boolean | null;
  risk_factors: Record<string, RiskFactorResponse>;
  summary: string;
  warnings: string[];
}

export interface RegressionMetricSet {
  mae?: number | null;
  rmse?: number | null;
  r2?: number | null;
  n_samples?: number | null;
}

export interface ModelComparisonCandidate {
  algorithm: string;
  holdout_test?: RegressionMetricSet | null;
  campaign_group_cv?: RegressionMetricSet | null;
}

export interface ModelEvaluationSummary {
  evaluation_version: string;
  data_mode: "synthetic" | "real";
  is_synthetic: boolean;
  is_preliminary: boolean;
  is_production_ready: boolean;
  model_status: string;
  sample_sizes: Record<string, number | null>;
  leakage_controls: Record<string, unknown>;
  creator_model: {
    model_version?: string;
    algorithm?: string;
    baseline_algorithm?: string;
    target_name?: string;
    evaluation_data_type?: string;
    dataset_version?: string | null;
    sample_sizes?: Record<string, number | null>;
    holdout?: {
      test_metrics?: RegressionMetricSet;
      baseline_test_metrics?: RegressionMetricSet;
      comparison_vs_baseline?: {
        beats_baseline_mae?: boolean;
        beats_baseline_rmse?: boolean;
        mae_improvement_pct?: number;
      };
    };
    campaign_group_cv?: {
      n_splits?: number | null;
      campaign_overlap_count?: number | null;
      baseline?: RegressionMetricSet | null;
      model?: RegressionMetricSet | null;
      ridge?: RegressionMetricSet | null;
      xgboost?: RegressionMetricSet | null;
    } | null;
    model_comparison?: {
      winner?: string;
      selection_criterion?: string;
      xgboost_available?: boolean;
      xgboost_version?: string | null;
      reliable_cv?: boolean;
      sample_size_warning?: string | null;
      candidates?: Record<string, ModelComparisonCandidate>;
    } | null;
    uncertainty?: {
      method?: string;
      residual_std_error?: number | null;
      z_score?: number | null;
      n_residuals?: number | null;
      note?: string;
    } | null;
    split_strategy?: {
      strategy?: string;
      train_campaign_count?: number;
      test_campaign_count?: number;
      campaign_overlap_count?: number;
      creator_overlap_count?: number;
      strictly_chronological?: boolean;
      train_start_range?: [string, string] | null;
      train_end_range?: [string, string] | null;
      test_start_range?: [string, string] | null;
      test_end_range?: [string, string] | null;
      note?: string;
    } | null;
    residual_diagnostics?: {
      oof_validation?: { within_interval_pct?: number | null; mean?: number | null; rmse?: number | null } | null;
      temporal_holdout?: { within_interval_pct?: number | null; mean?: number | null; rmse?: number | null } | null;
    } | null;
  };
  campaign_prediction: {
    campaign_count?: number;
    campaigns_with_final_targets?: number;
    metrics?: Record<string, unknown>;
    note?: string;
  };
  risk_summary: {
    n_campaigns?: number;
    risk_level_distribution?: Record<string, number>;
    exceeds_risk_ceiling_count?: number;
    within_risk_ceiling_count?: number;
  };
  limitations: string[];
}

// ---------------------------------------------------------------------------
// Optimization (M4.6)
// ---------------------------------------------------------------------------

export interface ConstraintIssue {
  code: string;
  severity: "error" | "warning";
  field: string;
  message: string;
}

export interface CampaignConstraintConfig {
  total_budget_usd: number;
  currency?: "USD";
  min_creators?: number;
  max_creators?: number | null;
  min_allocation_per_creator_usd?: number | null;
  max_allocation_per_creator_usd?: number | null;
  max_budget_share_per_creator?: number | null;
  max_risk_score?: number | null;
  max_risk_level?: RiskLevel | null;
  allowed_platforms?: Platform[] | null;
  required_categories?: string[] | null;
  allowed_countries?: string[] | null;
  required_language?: string | null;
  max_mega_creators?: number | null;
  min_trust_score?: number | null;
  require_active?: boolean;
  exclude_suspicious_spike?: boolean;
  min_deliverables_per_creator?: number | null;
  max_deliverables_per_creator?: number | null;
  campaign_duration_days?: number | null;
  start_date?: string | null;
  end_date?: string | null;
}

export interface CandidateCreatorInput {
  creator_id: string;
  platform: Platform;
  primary_category: string;
  niche?: string | null;
  tier?: CreatorTier | null;
  country_code?: string | null;
  primary_language?: string | null;
  is_active?: boolean;
  suspicious_spike_flag?: boolean | null;
  estimated_fee_usd: number;
  min_fee_usd?: number | null;
  max_fee_usd?: number | null;
  deliverables_count?: number;
  snapshot_captured_at?: string | null;
  followers?: number | null;
  follower_growth_rate_30d?: number | null;
  avg_views?: number | null;
  avg_likes?: number | null;
  avg_comments?: number | null;
  avg_shares?: number | null;
  engagement_rate?: number | null;
  posts_last_30d?: number | null;
  engagement_volatility?: number | null;
  audience_authenticity_score?: number | null;
  brand_safety_score?: number | null;
  trust_score?: number | null;
  historical_campaign_count?: number | null;
  historical_avg_engagement_rate?: number | null;
  historical_avg_ctr?: number | null;
  historical_avg_conversion_rate?: number | null;
  historical_avg_roas?: number | null;
  is_synthetic?: boolean;
}

export interface OptimizationProblemInput {
  campaign_id?: string | null;
  campaign_objective?: CampaignObjective | null;
  target_region?: string | null;
  optimization_objective: OptimizationObjective;
  constraints: CampaignConstraintConfig;
  candidates: CandidateCreatorInput[];
  is_synthetic: boolean;
  data_source: string;
}

export interface CreatorAllocationBreakdown {
  creator_id: string;
  profile: Record<string, string | number | null>;
  allocated_budget_usd: number;
  budget_allocation_percentage: number;
  predicted_impressions: number | null;
  predicted_engagements: number | null;
  predicted_engagement_rate: number | null;
  risk_indicators: Record<string, number | boolean | null>;
}

export interface AllocationSummary {
  selected_creator_count: number;
  total_spending_usd: number;
  remaining_budget_usd: number;
  expected_impressions: number | null;
  expected_engagements: number | null;
  expected_engagement_rate: number | null;
}

export interface CreatorAllocationPlan {
  campaign_id: string | null;
  optimization_objective: string;
  feasible: boolean;
  allocation_breakdown: CreatorAllocationBreakdown[];
  summary: AllocationSummary;
  solver_status: string;
  objective_value: number | null;
  campaign_risk_assessment: CampaignRiskResponse | null;
  warnings: ConstraintIssue[];
  is_synthetic: boolean;
  data_source: string;
}

export interface AlternativeScenario {
  scenario_name: string;
  objective: string;
  status: string;
  explanation?: string | null;
  selected_creators: CreatorAllocationBreakdown[];
  summary: AllocationSummary;
  risk_information?: CampaignRiskResponse | null;
  constraint_validation?: Record<string, unknown>;
  solver_status: string;
  objective_value?: number | null;
  warnings: ConstraintIssue[];
  [key: string]: unknown;
}

export interface AlternativeScenarioSet {
  campaign_id?: string | null;
  total_campaign_budget_usd: number;
  campaign_constraints?: Record<string, unknown>;
  scenarios: AlternativeScenario[];
  is_synthetic: boolean;
  data_source: string;
  [key: string]: unknown;
}

export interface ScenarioRank {
  rank: number;
  scenario_name: string;
  value: number;
}

export interface ObjectiveScenarioRanking {
  objective: string;
  metric: string;
  ranked_scenarios: ScenarioRank[];
  strongest_scenario_names: string[];
}

export interface ScenarioMetricComparison {
  scenario_name: string;
  status: string;
  is_recommendation_eligible: boolean;
  constraint_valid: boolean;
  constraint_explanation?: string | null;
  expected_impressions?: number | null;
  expected_impressions_difference_from_baseline?: number | null;
  expected_engagements?: number | null;
  expected_engagements_difference_from_baseline?: number | null;
  expected_engagement_rate?: number | null;
  expected_engagement_rate_difference_from_baseline?: number | null;
  total_allocated_budget_usd: number;
  allocated_budget_difference_from_baseline_usd?: number | null;
  remaining_budget_usd: number;
  selected_creator_count: number;
  budget_utilization_percentage: number;
  campaign_risk_score?: number | null;
  campaign_risk_level?: string | null;
  [key: string]: unknown;
}

export interface ScenarioComparisonResult {
  campaign_id?: string | null;
  baseline_scenario_name?: string | null;
  total_campaign_budget_usd: number;
  objective_rankings: ObjectiveScenarioRanking[];
  metric_comparisons: ScenarioMetricComparison[];
  risk_trade_offs: Array<Record<string, unknown>>;
  warnings: Array<{ code?: string; message?: string } | string | ConstraintIssue>;
  is_synthetic: boolean;
  data_source: string;
  prediction_label?: string;
  [key: string]: unknown;
}

// ---------------------------------------------------------------------------
// LangGraph Agent Workflow (M5)
// ---------------------------------------------------------------------------

export interface CampaignAnalysisRequest {
  prediction_request: CampaignPredictionRequest;
  optimization_problem: OptimizationProblemInput;
  is_synthetic: boolean;
  data_source: string;
}

export interface CreatorPerformanceExplanation {
  creator_id: string;
  allocated_budget_usd: number;
  budget_allocation_percentage: number;
  predicted_impressions: number | null;
  predicted_engagements: number | null;
  predicted_engagement_rate: number | null;
  explanation: string;
}

export interface GroundedRecommendationExplanation {
  fact_id: string;
  text: string;
}

export type EvidenceSource =
  | "m3_4_prediction"
  | "m3_5_campaign_risk"
  | "m3_creator_risk"
  | "m4_3_allocation"
  | "m4_3_risk"
  | "request_provenance"
  | "workflow_recommendation";

export type ExplanationFactCategory =
  | "creator_performance"
  | "budget"
  | "risk"
  | "prediction"
  | "suggestion"
  | "caveat"
  | "provenance";

export interface EvidenceEntry {
  fact_id: string;
  category: ExplanationFactCategory;
  source: EvidenceSource;
  text: string;
  is_synthetic: boolean;
  is_preliminary: boolean;
  mandatory: boolean;
  entity_id: string | null;
  data_origin: string;
}

export interface EvidenceLedger {
  entries: EvidenceEntry[];
  is_synthetic: boolean;
  is_preliminary: boolean;
  data_source: string;
  provenance_label: string;
}

export type WorkflowNodeName =
  | "validate_campaign_input"
  | "predict_campaign"
  | "assess_campaign_risk"
  | "optimize_budget"
  | "generate_recommendation";

export interface NodeTiming {
  node: WorkflowNodeName;
  status: "ok" | "failed";
  duration_ms: number;
  error_category: string | null;
}

export interface CreatorRiskItem {
  creator_id: string;
  risk_score?: number | null;
  risk_level?: RiskLevel | null;
  explanation?: string | null;
  supporting_metrics?: Record<string, number>;
  source?: string;
  is_preliminary?: boolean;
  is_synthetic?: boolean | null;
}

export interface CreatorRiskAssessment {
  creator_risks: CreatorRiskItem[];
  risk_model_version?: string | null;
  is_preliminary?: boolean;
  is_synthetic?: boolean | null;
  warnings?: string[];
}

export interface RecommendationSummary {
  selected_creator_ids: string[];
  total_allocated_budget_usd: number;
  remaining_budget_usd: number;
  key_points: string[];
  caveats: string[];
  creator_explanations: CreatorPerformanceExplanation[];
  budget_explanation: string | null;
  risk_explanations: string[];
  actionable_suggestions: string[];
  is_preliminary: boolean;
  is_synthetic: boolean;
  data_source: string;
  provenance_label: string;
  adapter_name: string;
  adapter_explanations: GroundedRecommendationExplanation[];
  adapter_warning: string | null;
  evidence_ledger?: EvidenceLedger | null;
  creator_risk_assessment?: CreatorRiskAssessment | null;
}

export interface CampaignExplanationRequest {
  allocation_plan: CreatorAllocationPlan;
  campaign_prediction?: CampaignPredictionResponse | null;
  risk_assessment?: CampaignRiskResponse | null;
  creator_risk_assessment?: CreatorRiskAssessment | null;
  total_budget_usd?: number | null;
  is_synthetic?: boolean | null;
  data_source?: string | null;
  adapter_name?: string | null;
}

export interface CampaignExplanationResponse {
  status: "completed" | "failed";
  campaign_id: string | null;
  is_synthetic: boolean;
  is_preliminary: boolean;
  data_source: string;
  provenance_label: string;
  warnings: string[];
  errors: string[];
  recommendation: RecommendationSummary | null;
  node_timings: NodeTiming[];
}

export interface CampaignAnalysisState {
  request: CampaignAnalysisRequest;
  status: "pending" | "validated" | "predicted" | "risk_assessed" | "optimized" | "completed" | "failed";
  warnings: string[];
  errors: string[];
  campaign_prediction: CampaignPredictionResponse | null;
  risk_assessment: CampaignRiskResponse | null;
  allocation_plan: CreatorAllocationPlan | null;
  recommendation: RecommendationSummary | null;
  node_timings?: NodeTiming[];
}

// ---------------------------------------------------------------------------
// Authentication & Session Lifecycle (M7 + P1)
// ---------------------------------------------------------------------------

export type UserRole = "admin" | "brand";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  brand_id: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface AuthTokenResponse {
  user: AuthUser;
  access_token: string;
  refresh_token: string;
  token_type: "bearer";
  expires_in_seconds: number;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RegisterRequest {
  email: string;
  full_name: string;
  password: string;
  brand_name: string;
  brand_industry?: string;
  brand_primary_region?: string;
  brand_safety_tier?: BrandSafetyTier;
}

export interface RefreshRequest {
  refresh_token: string;
}

export interface LogoutRequest {
  refresh_token?: string | null;
}

export interface LogoutResponse {
  status: "ok";
  revoked_sessions: number;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}
