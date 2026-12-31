import { apiRequest, type QueryParams } from "@/lib/api/client";
import type {
  AlternativeScenarioSet,
  AuthTokenResponse,
  AuthUser,
  Brand,
  BrandCreate,
  Campaign,
  CampaignAnalysisRequest,
  CampaignAnalysisState,
  CampaignCreate,
  CampaignExplanationRequest,
  CampaignExplanationResponse,
  CampaignParticipation,
  CampaignPredictionRequest,
  CampaignPredictionResponse,
  CampaignResult,
  CampaignResultCreate,
  CampaignRiskResponse,
  CampaignUpdate,
  ChangePasswordRequest,
  Creator,
  CreatorCreate,
  CreatorDetail,
  CreatorPlatformProfile,
  CreatorPlatformProfileCreate,
  CreatorPredictionRequest,
  CreatorPredictionResponse,
  CreatorAllocationPlan,
  HealthResponse,
  LoginRequest,
  LogoutRequest,
  LogoutResponse,
  MetricSnapshot,
  MetricSnapshotCreate,
  ModelEvaluationSummary,
  OptimizationProblemInput,
  PageResponse,
  ParticipationCreate,
  ParticipationUpdate,
  RefreshRequest,
  RegisterRequest,
  ScenarioComparisonResult,
} from "@/lib/api/types";

export * from "@/lib/api/client";
export * from "@/lib/api/types";

// Health & Readiness
export const getHealth = () => apiRequest<HealthResponse>("/health", { timeoutMs: 5_000 });
export const getReady = () => apiRequest<HealthResponse>("/ready", { timeoutMs: 5_000 });

// Brands
export const listBrands = (query?: QueryParams) =>
  apiRequest<PageResponse<Brand>>("/brands", { query });
export const createBrand = (payload: BrandCreate) =>
  apiRequest<Brand>("/brands", { method: "POST", body: payload });
export const deleteBrand = (brandId: string) =>
  apiRequest<void>(`/brands/${brandId}`, { method: "DELETE" });

// Creators & Profiles
export const listCreators = (query?: QueryParams) =>
  apiRequest<PageResponse<Creator>>("/creators", { query });
export const getCreator = (creatorId: string) =>
  apiRequest<CreatorDetail>(`/creators/${creatorId}`);
export const createCreator = (payload: CreatorCreate) =>
  apiRequest<Creator>("/creators", { method: "POST", body: payload });
export const deactivateCreator = (creatorId: string) =>
  apiRequest<Creator>(`/creators/${creatorId}/deactivate`, { method: "POST" });

export const listCreatorProfiles = (creatorId: string, query?: QueryParams) =>
  apiRequest<PageResponse<CreatorPlatformProfile>>(`/creators/${creatorId}/profiles`, { query });
export const createCreatorProfile = (creatorId: string, payload: CreatorPlatformProfileCreate) =>
  apiRequest<CreatorPlatformProfile>(`/creators/${creatorId}/profiles`, {
    method: "POST",
    body: payload,
  });
export const deactivateCreatorProfile = (profileId: string) =>
  apiRequest<CreatorPlatformProfile>(`/creator-profiles/${profileId}/deactivate`, {
    method: "POST",
  });

// Metric Snapshots (append-only)
export const listProfileSnapshots = (profileId: string, query?: QueryParams) =>
  apiRequest<PageResponse<MetricSnapshot>>(`/creator-profiles/${profileId}/snapshots`, { query });
export const createProfileSnapshot = (profileId: string, payload: MetricSnapshotCreate) =>
  apiRequest<MetricSnapshot>(`/creator-profiles/${profileId}/snapshots`, {
    method: "POST",
    body: payload,
  });

// Campaigns
export const listCampaigns = (query?: QueryParams) =>
  apiRequest<PageResponse<Campaign>>("/campaigns", { query });
export const getCampaign = (campaignId: string) =>
  apiRequest<Campaign>(`/campaigns/${campaignId}`);
export const createCampaign = (payload: CampaignCreate) =>
  apiRequest<Campaign>("/campaigns", { method: "POST", body: payload });
export const updateCampaign = (campaignId: string, payload: CampaignUpdate) =>
  apiRequest<Campaign>(`/campaigns/${campaignId}`, { method: "PATCH", body: payload });
export const deleteCampaign = (campaignId: string) =>
  apiRequest<void>(`/campaigns/${campaignId}`, { method: "DELETE" });

// Participations
export const listCampaignParticipations = (campaignId: string, query?: QueryParams) =>
  apiRequest<PageResponse<CampaignParticipation>>(`/campaigns/${campaignId}/participations`, {
    query,
  });
export const createCampaignParticipation = (campaignId: string, payload: ParticipationCreate) =>
  apiRequest<CampaignParticipation>(`/campaigns/${campaignId}/participations`, {
    method: "POST",
    body: payload,
  });
export const updateCampaignParticipation = (
  participationId: string,
  payload: ParticipationUpdate,
) =>
  apiRequest<CampaignParticipation>(`/campaign-participations/${participationId}`, {
    method: "PATCH",
    body: payload,
  });
export const deleteCampaignParticipation = (participationId: string) =>
  apiRequest<void>(`/campaign-participations/${participationId}`, { method: "DELETE" });

// Results (immutable)
export const listCampaignResults = (campaignId: string, query?: QueryParams) =>
  apiRequest<PageResponse<CampaignResult>>(`/campaigns/${campaignId}/results`, { query });
export const createParticipationResult = (
  participationId: string,
  payload: CampaignResultCreate,
) =>
  apiRequest<CampaignResult>(`/campaign-participations/${participationId}/results`, {
    method: "POST",
    body: payload,
  });

// ML Predictions & Risk (M3.7)
export const predictCreator = (payload: CreatorPredictionRequest) =>
  apiRequest<CreatorPredictionResponse>("/ml/predict/creator", {
    method: "POST",
    body: payload,
  });
export const predictCampaign = (payload: CampaignPredictionRequest) =>
  apiRequest<CampaignPredictionResponse>("/ml/predict/campaign", {
    method: "POST",
    body: payload,
  });
export const assessCampaignRisk = (payload: CampaignPredictionRequest) =>
  apiRequest<CampaignRiskResponse>("/ml/assess/risk", {
    method: "POST",
    body: payload,
  });
export const getEvaluationSummary = () =>
  apiRequest<ModelEvaluationSummary>("/ml/evaluation/summary");

// Budget Optimization (M4.6)
export const allocateBudget = (problem: OptimizationProblemInput) =>
  apiRequest<{ result: CreatorAllocationPlan; is_preliminary: boolean; prediction_label: string }>(
    "/optimization/allocate",
    { method: "POST", body: { problem }, timeoutMs: 45_000 },
  );
export const generateScenarios = (problem: OptimizationProblemInput) =>
  apiRequest<{ result: AlternativeScenarioSet; is_preliminary: boolean; prediction_label: string }>(
    "/optimization/scenarios",
    { method: "POST", body: { problem }, timeoutMs: 60_000 },
  );
export const compareScenarios = (scenarios: AlternativeScenarioSet) =>
  apiRequest<{ result: ScenarioComparisonResult; is_preliminary: boolean }>(
    "/optimization/compare",
    { method: "POST", body: { scenarios }, timeoutMs: 30_000 },
  );

// LangGraph Agent Workflow (M5)
export const analyzeCampaignWithAgent = (payload: CampaignAnalysisRequest) =>
  apiRequest<CampaignAnalysisState>("/agents/analyze", {
    method: "POST",
    body: payload,
    timeoutMs: 60_000,
  });

export const explainCampaignWithAgent = (payload: CampaignExplanationRequest) =>
  apiRequest<CampaignExplanationResponse>("/agents/explain", {
    method: "POST",
    body: payload,
    timeoutMs: 30_000,
  });

// Authentication & Session Lifecycle (M7 + P1)
export const registerUser = (payload: RegisterRequest) =>
  apiRequest<AuthTokenResponse>("/auth/register", {
    method: "POST",
    body: payload,
    skipAuthRefresh: true,
  });

export const loginUser = (payload: LoginRequest) =>
  apiRequest<AuthTokenResponse>("/auth/login", {
    method: "POST",
    body: payload,
    skipAuthRefresh: true,
  });

export const refreshAuthTokens = (payload: RefreshRequest) =>
  apiRequest<AuthTokenResponse>("/auth/refresh", {
    method: "POST",
    body: payload,
    skipAuthRefresh: true,
  });

export const logoutSession = (payload: LogoutRequest = {}) =>
  apiRequest<LogoutResponse>("/auth/logout", {
    method: "POST",
    body: payload,
    skipAuthRefresh: true,
  });

export const logoutAllSessions = () =>
  apiRequest<LogoutResponse>("/auth/logout-all", {
    method: "POST",
  });

export const changePassword = (payload: ChangePasswordRequest) =>
  apiRequest<AuthTokenResponse>("/auth/change-password", {
    method: "POST",
    body: payload,
  });

export const getCurrentUser = () =>
  apiRequest<AuthUser>("/auth/me");
