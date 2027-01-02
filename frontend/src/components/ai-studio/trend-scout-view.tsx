"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  DollarSign,
  Info,
  PieChart,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Users,
  Wallet,
} from "lucide-react";
import {
  analyzeCampaignWithAgent,
  explainCampaignWithAgent,
  getErrorMessage,
  type CampaignAnalysisState,
  type CampaignExplanationResponse,
  type CreatorAllocationBreakdown,
  type OptimizationObjective,
  type RiskLevel,
} from "@/lib/api";
import {
  buildCreatorPredictionInput,
  buildOptimizationCandidate,
  campaignDurationDays,
  formatCompact,
  formatCount,
  formatPercent,
  formatUsd,
  toNumber,
} from "@/lib/workbench-utils";
import { useWorkflow } from "@/components/workflow/workflow-context";
import {
  hasPlatformProfile,
  resolveWorkflowCreatorSelection,
  selectCampaignCategoryBundles,
} from "@/lib/workflow-creator-selection";
import { resolveCampaignOptimizationRestrictions } from "@/lib/workflow-optimization-restrictions";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { StatCard } from "@/components/ui/stat-card";
import { ProvenanceTag } from "@/components/workbench/provenance-tag";

const OBJECTIVE_LABELS: Record<OptimizationObjective, string> = {
  maximize_expected_engagements: "Maximize expected engagements",
  maximize_expected_impressions: "Maximize expected impressions",
  maximize_engagement_rate: "Maximize engagement rate",
};

const PIPELINE_ORDER = [
  { key: "validate_campaign_input", label: "Input validation" },
  { key: "predict_campaign", label: "ML prediction" },
  { key: "assess_campaign_risk", label: "Risk assessment" },
  { key: "optimize_budget", label: "Budget optimization" },
  { key: "generate_recommendation", label: "Recommendation" },
];

const NODE_LABELS: Record<string, string> = {
  validate_campaign_input: "Input validation",
  predict_campaign: "ML prediction",
  assess_campaign_risk: "Risk assessment",
  optimize_budget: "Budget optimization",
  generate_recommendation: "Recommendation",
  explain_recommendation: "Recommendation explanation",
};

const STATUS_INDEX: Record<CampaignAnalysisState["status"], number> = {
  pending: -1,
  validated: 0,
  predicted: 1,
  risk_assessed: 2,
  optimized: 3,
  completed: 4,
  failed: -2,
};

function humanizeText(text: string): string {
  return text
    .replace(/\bM4\.4\b/g, "Scenario comparison")
    .replace(/\bM4\.3\b/g, "Budget optimization")
    .replace(/\bM4\.1\b/g, "Input validation")
    .replace(/\bM3\.5\b/g, "Risk assessment")
    .replace(/\bM3\.4\b/g, "ML prediction")
    .replace(/\bM3\.3\b/g, "ML prediction")
    .replace(/\bM5(?:-B)?\b/g, "Recommendation")
    .replaceAll(">=", "≥")
    .replace(/\b([a-z]+_[a-z_]+)\b/g, (m) => m.replaceAll("_", " "));
}

function riskBadgeClass(level: RiskLevel): string {
  if (level === "LOW") return "status-active";
  if (level === "MEDIUM") return "status-paused";
  return "status-at-risk";
}

function creatorRiskFromIndicators(
  indicators: CreatorAllocationBreakdown["risk_indicators"] | undefined,
): { label: string; cls: string } | null {
  if (!indicators) return null;
  if (indicators.suspicious_spike_flag === true) {
    return { label: "HIGH", cls: "status-at-risk" };
  }
  const trust = typeof indicators.trust_score === "number" ? indicators.trust_score : null;
  const safety = typeof indicators.brand_safety_score === "number" ? indicators.brand_safety_score : null;
  const auth = typeof indicators.audience_authenticity_score === "number" ? indicators.audience_authenticity_score : null;

  let score: number | null = trust;
  if (score === null) {
    const parts = [safety, auth].filter((v): v is number => v !== null);
    if (parts.length > 0) score = parts.reduce((a, b) => a + b, 0) / parts.length;
  }
  if (score === null) return null;
  if (score >= 0.85) return { label: "LOW", cls: "status-active" };
  if (score >= 0.7) return { label: "MEDIUM", cls: "status-paused" };
  return { label: "HIGH", cls: "status-at-risk" };
}

function formatRiskFactorTitle(key: string): string {
  const map: Record<string, string> = {
    budget_overrun_risk: "Budget overrun risk",
    creator_concentration_risk: "Creator concentration risk",
    data_sufficiency_risk: "Data completeness",
    low_engagement_risk: "Low engagement risk",
  };
  return map[key] ?? key.replaceAll("_", " ");
}

export function TrendScoutView() {
  const {
    loadingData,
    dataError,
    creatorBundles,
    activeCampaign,
    selectedCreatorIds,
    ensureCreatorBundles,
    refreshSharedData,
  } = useWorkflow();

  const [objective, setObjective] = useState<OptimizationObjective>("maximize_expected_engagements");
  const [customBudget, setCustomBudget] = useState("15000");
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [result, setResult] = useState<CampaignAnalysisState | null>(null);
  const [showDetails, setShowDetails] = useState(false);

  const [explaining, setExplaining] = useState(false);
  const [explainError, setExplainError] = useState<string | null>(null);
  const [explainResult, setExplainResult] = useState<CampaignExplanationResponse | null>(null);

  const resultsRef = useRef<HTMLDivElement | null>(null);
  const [scrollSeq, setScrollSeq] = useState(0);

  useEffect(() => {
    if (scrollSeq === 0 || !resultsRef.current) return;
    resultsRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [scrollSeq]);

  // Lookup map so external_key IDs from the backend render as readable creator names.
  const creatorMetaByKey = useMemo(() => {
    const map = new Map<string, { name: string; platform?: string; tier?: string }>();
    for (const b of creatorBundles) {
      const profile = b.creator.profiles.find((p) => p.is_active) ?? b.creator.profiles[0];
      const info = {
        name: b.creator.display_name,
        platform: profile?.platform,
        tier: profile?.tier,
      };
      if (b.creator.external_key) map.set(b.creator.external_key, info);
      map.set(b.creator.id, info);
    }
    return map;
  }, [creatorBundles]);

  // Honest category benchmarks computed directly from observed DB snapshots (never fabricated).
  const categorySignals = useMemo(() => {
    const map = new Map<string, { count: number; erSum: number; erCount: number; authSum: number; authCount: number; feeSum: number; spikes: number }>();
    for (const b of creatorBundles) {
      const profile = b.creator.profiles.find((p) => p.is_active) ?? b.creator.profiles[0];
      if (!profile) continue;
      const snap = b.snapshotByProfile[profile.id] ?? null;
      const cat = b.creator.primary_category || "other";
      const cur = map.get(cat) ?? { count: 0, erSum: 0, erCount: 0, authSum: 0, authCount: 0, feeSum: 0, spikes: 0 };
      cur.count += 1;
      cur.feeSum += toNumber(profile.estimated_fee_usd);
      if (snap?.engagement_rate != null) {
        cur.erSum += toNumber(snap.engagement_rate);
        cur.erCount += 1;
      }
      if (snap?.audience_authenticity_score != null) {
        cur.authSum += toNumber(snap.audience_authenticity_score);
        cur.authCount += 1;
      }
      if (snap?.suspicious_spike_flag) cur.spikes += 1;
      map.set(cat, cur);
    }
    return Array.from(map.entries())
      .map(([category, v]) => ({
        category,
        count: v.count,
        avgEr: v.erCount > 0 ? v.erSum / v.erCount : null,
        avgAuth: v.authCount > 0 ? v.authSum / v.authCount : null,
        avgFee: v.count > 0 ? v.feeSum / v.count : 0,
        spikes: v.spikes,
      }))
      .sort((a, b) => (b.avgEr ?? 0) - (a.avgEr ?? 0));
  }, [creatorBundles]);

  const audienceRisks = useMemo(() => {
    let spikeCount = 0;
    let lowSafetyCount = 0;
    let missingSnapshots = 0;
    for (const b of creatorBundles) {
      const profile = b.creator.profiles.find((p) => p.is_active) ?? b.creator.profiles[0];
      const snap = profile ? b.snapshotByProfile[profile.id] ?? null : null;
      if (!snap) missingSnapshots += 1;
      if (snap?.suspicious_spike_flag) spikeCount += 1;
      if (b.creator.brand_safety_score != null && toNumber(b.creator.brand_safety_score) < 0.75) {
        lowSafetyCount += 1;
      }
    }
    return { spikeCount, lowSafetyCount, missingSnapshots };
  }, [creatorBundles]);

  const anySynthetic = useMemo(
    () => (activeCampaign?.is_synthetic ?? false) || creatorBundles.some((b) => b.creator.is_synthetic),
    [activeCampaign, creatorBundles],
  );

  async function runStrategy() {
    setRunError(null);
    setExplainError(null);
    setExplainResult(null);
    setResult(null);
    setShowDetails(false);

    let availableBundles = creatorBundles;
    if (selectedCreatorIds.length > 0) {
      try {
        availableBundles = await ensureCreatorBundles(selectedCreatorIds);
      } catch (err) {
        setRunError(getErrorMessage(err));
        setScrollSeq((n) => n + 1);
        return;
      }
    }

    const selected = resolveWorkflowCreatorSelection(
      availableBundles,
      selectedCreatorIds,
      8,
      hasPlatformProfile,
    );
    if (selected.missingIds.length > 0) {
      setRunError(
        `${selected.missingIds.length} shortlisted creator(s) could not be loaded. Refresh the workspace and try again.`,
      );
      setScrollSeq((n) => n + 1);
      return;
    }

    const pool = selectedCreatorIds.length > 0
      ? selected.bundles
      : selectCampaignCategoryBundles(availableBundles, activeCampaign?.target_category, 8);
    const chosen = pool;

    const predCreators = [];
    const optCandidates = [];
    for (const b of chosen) {
      const profile = b.creator.profiles.find((p) => p.is_active) ?? b.creator.profiles[0];
      if (!profile) continue;
      const snap = b.snapshotByProfile[profile.id] ?? null;
      predCreators.push(buildCreatorPredictionInput(b.creator, profile, snap, activeCampaign));
      optCandidates.push(buildOptimizationCandidate(b.creator, profile, snap));
    }
    if (predCreators.length === 0) {
      setRunError("No active creators with platform profiles are available.");
      setScrollSeq((n) => n + 1);
      return;
    }

    const totalBudget = activeCampaign ? toNumber(activeCampaign.budget_usd) : Number.parseFloat(customBudget.trim());
    if (!Number.isFinite(totalBudget) || totalBudget <= 0) {
      setRunError("Enter a valid positive budget (USD).");
      setScrollSeq((n) => n + 1);
      return;
    }
    const riskCap = activeCampaign ? toNumber(activeCampaign.risk_ceiling) : 0.45;
    const syntheticFlag = (activeCampaign?.is_synthetic ?? false) || optCandidates.some((c) => c.is_synthetic);
    const dataSource = syntheticFlag ? "synthetic" : "manual";
    const restrictions = resolveCampaignOptimizationRestrictions(
      activeCampaign?.target_platform,
      activeCampaign?.target_category,
    );
    if (!restrictions.ok) {
      setRunError(restrictions.error);
      setScrollSeq((n) => n + 1);
      return;
    }

    setRunning(true);
    try {
      const state = await analyzeCampaignWithAgent({
        prediction_request: {
          campaign: {
            campaign_id: activeCampaign?.external_key ?? "trend-scout-analysis",
            budget_usd: totalBudget,
            risk_ceiling: riskCap,
            duration_days: activeCampaign ? campaignDurationDays(activeCampaign) : 30,
            start_date: activeCampaign?.start_date ?? null,
            end_date: activeCampaign?.end_date ?? null,
            objective: activeCampaign?.objective ?? "awareness",
            target_category: activeCampaign?.target_category ?? null,
            target_region: activeCampaign?.target_region ?? null,
            target_platform: activeCampaign?.target_platform ?? null,
            currency: "USD",
            total_estimated_creator_fees_usd: predCreators.reduce((s, c) => s + (c.agreed_fee_usd ?? 0), 0),
          },
          creators: predCreators,
        },
        optimization_problem: {
          campaign_id: activeCampaign?.external_key ?? "trend-scout-analysis",
          campaign_objective: activeCampaign?.objective ?? "awareness",
          target_region: activeCampaign?.target_region ?? "US",
          optimization_objective: objective,
          constraints: {
            total_budget_usd: totalBudget,
            currency: "USD",
            min_creators: 1,
            max_risk_score: riskCap,
            require_active: true,
            allowed_platforms: restrictions.allowedPlatforms,
            required_categories: restrictions.requiredCategories,
            start_date: activeCampaign?.start_date ?? null,
            end_date: activeCampaign?.end_date ?? null,
          },
          candidates: optCandidates,
          is_synthetic: syntheticFlag,
          data_source: dataSource,
        },
        is_synthetic: syntheticFlag,
        data_source: dataSource,
      });
      setResult(state);
      setScrollSeq((n) => n + 1);
    } catch (err) {
      setRunError(getErrorMessage(err));
      setScrollSeq((n) => n + 1);
    } finally {
      setRunning(false);
    }
  }

  async function refreshExplanation() {
    if (!result?.allocation_plan) return;
    setExplainError(null);
    setExplaining(true);
    try {
      const response = await explainCampaignWithAgent({
        allocation_plan: result.allocation_plan,
        campaign_prediction: result.campaign_prediction,
        risk_assessment: result.risk_assessment,
        creator_risk_assessment: result.recommendation?.creator_risk_assessment ?? null,
        total_budget_usd: result.request.optimization_problem.constraints.total_budget_usd,
        is_synthetic: result.allocation_plan.is_synthetic,
        data_source: result.allocation_plan.data_source,
      });
      setExplainResult(response);
    } catch (err) {
      setExplainError(getErrorMessage(err));
    } finally {
      setExplaining(false);
    }
  }

  const activeRecommendation = explainResult?.recommendation ?? result?.recommendation ?? null;
  const activeNodeTimings = explainResult?.node_timings?.length
    ? explainResult.node_timings
    : result?.node_timings ?? [];
  const workflowWarnings = Array.from(new Set([...(result?.warnings ?? []), ...(explainResult?.warnings ?? [])]));
  const completedIdx = result ? STATUS_INDEX[result.status] : -1;

  // Derived strictly from real workflow response values (never fabricated).
  const allocationPlan = result?.allocation_plan ?? null;
  const summary = allocationPlan?.summary ?? null;
  const totalBudget = result?.request.optimization_problem.constraints.total_budget_usd ?? null;
  const allocatedBudget = summary?.total_spending_usd ?? activeRecommendation?.total_allocated_budget_usd ?? null;
  const remainingBudget = summary?.remaining_budget_usd ?? activeRecommendation?.remaining_budget_usd ?? null;
  const selectedCount = summary?.selected_creator_count ?? allocationPlan?.allocation_breakdown.length ?? null;
  const utilizationPct =
    totalBudget !== null && totalBudget > 0 && allocatedBudget !== null
      ? Math.min(100, Math.max(0, (allocatedBudget / totalBudget) * 100))
      : null;

  const activeRisk = allocationPlan?.campaign_risk_assessment ?? result?.risk_assessment ?? null;
  const sortedRiskFactors = useMemo(() => {
    if (!activeRisk) return [];
    const weight: Record<RiskLevel, number> = { HIGH: 0, MEDIUM: 1, LOW: 2 };
    return Object.entries(activeRisk.risk_factors)
      .map(([key, factor]) => ({ key, ...factor }))
      .sort((a, b) => weight[a.level] - weight[b.level]);
  }, [activeRisk]);

  const strategyObjective = result?.request.optimization_problem.optimization_objective;
  const strategyObjectiveLabel = strategyObjective
    ? OBJECTIVE_LABELS[strategyObjective] ?? strategyObjective.replaceAll("_", " ")
    : "—";

  const cleanedSuggestions = useMemo(() => {
    const raw = activeRecommendation?.actionable_suggestions ?? [];
    return Array.from(new Set(raw.map((s) => humanizeText(s.trim())).filter(Boolean)));
  }, [activeRecommendation]);

  return (
    <div className="section-stack">
      {dataError && (
        <ErrorState title="Could not load workspace data" message={dataError} onRetry={() => void refreshSharedData()} />
      )}

      {loadingData && creatorBundles.length === 0 ? (
        <LoadingState label="Loading observed creator & category signals" rows={4} />
      ) : (
        <>
          <section className="panel">
            <div className="card-heading">
              <div>
                <h2>Category opportunities &amp; benchmarks</h2>
                <p>Observed metrics computed from your active creator catalog (no fabricated live social trends).</p>
              </div>
              <ProvenanceTag isSynthetic={anySynthetic} dataSource={anySynthetic ? "synthetic" : "manual"} />
            </div>

            {categorySignals.length === 0 ? (
              <EmptyState title="No creator benchmarks yet" description="Add creators and snapshots to surface category trends and opportunities." />
            ) : (
              <div className="data-table-scroll sw-mt-3">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Category</th>
                      <th>Creators</th>
                      <th>Avg ER (observed)</th>
                      <th>Avg authenticity</th>
                      <th>Avg fee</th>
                      <th>Spike flags</th>
                    </tr>
                  </thead>
                  <tbody>
                    {categorySignals.map((sig) => {
                      const matchesCampaign = activeCampaign?.target_category.toLowerCase() === sig.category.toLowerCase();
                      return (
                        <tr key={sig.category} className={matchesCampaign ? "sw-row-highlight" : undefined}>
                          <td>
                            <strong>{sig.category}</strong>
                            {matchesCampaign && <span className="table-muted"> · campaign target</span>}
                          </td>
                          <td>{sig.count}</td>
                          <td>{sig.avgEr !== null ? formatPercent(sig.avgEr) : "—"}</td>
                          <td>{sig.avgAuth !== null ? formatPercent(sig.avgAuth, 0) : "—"}</td>
                          <td>{formatUsd(sig.avgFee)}</td>
                          <td>{sig.spikes > 0 ? <span className="prov-badge prov-preliminary">{sig.spikes} flagged</span> : "0"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            <div className="chip-row sw-mt-4">
              <span className="chip">
                <TrendingUp size={13} className="sw-inline-icon" />
                {categorySignals[0] ? `Top ER: ${categorySignals[0].category} (${formatPercent(categorySignals[0].avgEr)})` : "No leader yet"}
              </span>
              <span className="chip">
                <ShieldCheck size={13} className="sw-inline-icon" />
                Low safety (&lt;75%): {audienceRisks.lowSafetyCount}
              </span>
              <span className="chip">Suspicious spikes: {audienceRisks.spikeCount}</span>
              <span className="chip">Missing snapshots: {audienceRisks.missingSnapshots}</span>
            </div>
          </section>

          <section className="panel">
            <div className="card-heading">
              <div>
                <h2>AI strategy &amp; recommendations</h2>
                <p>
                  {activeCampaign
                    ? `Using "${activeCampaign.name}" (${formatUsd(activeCampaign.budget_usd)} budget · ${selectedCreatorIds.length > 0 ? `${selectedCreatorIds.length} shortlisted creators` : "auto-matched creators"}).`
                    : "Runs across your loaded creators. Select a campaign above to tailor budget and risk targets."}
                </p>
              </div>
              <button
                type="button"
                className="primary-button"
                onClick={() => void runStrategy()}
                disabled={running || creatorBundles.length === 0}
              >
                <Sparkles size={15} /> {running ? "Generating…" : "Generate recommendations"}
              </button>
            </div>

            <div className="form-grid-3 sw-mt-4">
              <label className="form-field">
                Strategic goal
                <select value={objective} onChange={(e) => setObjective(e.target.value as OptimizationObjective)}>
                  <option value="maximize_expected_engagements">Maximize expected engagements</option>
                  <option value="maximize_expected_impressions">Maximize expected impressions</option>
                  <option value="maximize_engagement_rate">Maximize engagement rate</option>
                </select>
              </label>
              {!activeCampaign && (
                <label className="form-field">
                  Exploratory budget (USD)
                  <input type="number" min="1" step="100" value={customBudget} onChange={(e) => setCustomBudget(e.target.value)} />
                </label>
              )}
              <div className="form-field" style={{ justifyContent: "flex-end" }}>
                <Link className="secondary-button" href="/ai-studio/influencer-intel">
                  Compare creators <ArrowRight size={14} />
                </Link>
              </div>
            </div>
          </section>

          <div ref={resultsRef} className="notification-anchor section-stack">
            {runError && <ErrorState title="Could not generate recommendations" message={runError} />}

            {result && (
              <>
                {result.errors.length > 0 && (
                  <ErrorState
                    title="Workflow completed with errors"
                    message={result.errors.map((e) => humanizeText(e)).join(" • ")}
                  />
                )}

                {/* 1. Strategic Overview */}
                <section className="panel">
                  <div className="card-heading">
                    <div>
                      <h2>Strategic overview</h2>
                      <p>Preliminary plan grounded in ML prediction, risk assessment, and budget optimization.</p>
                      {!activeCampaign && (
                        <p className="sw-muted-helper">
                          Using exploratory budget — select a campaign above to sync a saved campaign budget.
                        </p>
                      )}
                    </div>
                    <ProvenanceTag
                      isSynthetic={activeRecommendation?.is_synthetic ?? result.request.is_synthetic}
                      isPreliminary={activeRecommendation?.is_preliminary ?? true}
                      dataSource={activeRecommendation?.data_source ?? result.request.data_source}
                    />
                  </div>

                  <div className="stats-grid sw-mt-4" style={{ marginBottom: 0 }}>
                    <StatCard
                      title="Total campaign budget"
                      value={totalBudget !== null ? formatUsd(totalBudget, true) : "—"}
                      change={activeCampaign ? activeCampaign.objective : "custom"}
                      note="available budget"
                      icon={Wallet}
                      tone="indigo"
                    />
                    <StatCard
                      title="Allocated budget"
                      value={allocatedBudget !== null ? formatUsd(allocatedBudget, true) : "—"}
                      change={utilizationPct !== null ? `${utilizationPct.toFixed(1)}%` : "—"}
                      note="of total budget"
                      icon={DollarSign}
                      tone="mint"
                    />
                    <StatCard
                      title="Remaining budget"
                      value={remainingBudget !== null ? formatUsd(remainingBudget, true) : "—"}
                      change={utilizationPct !== null ? `${(100 - utilizationPct).toFixed(1)}%` : "—"}
                      note={remainingBudget === 0 ? "fully allocated" : "unallocated buffer"}
                      icon={PieChart}
                      tone="blue"
                    />
                    <StatCard
                      title="Selected creators"
                      value={selectedCount !== null ? String(selectedCount) : "—"}
                      change={activeRisk ? `${activeRisk.overall_risk_level} risk` : "pending risk"}
                      note={allocationPlan ? allocationPlan.solver_status.toLowerCase() : "plan status"}
                      icon={Users}
                      tone="purple"
                    />
                  </div>

                  {utilizationPct !== null && (
                    <div className="sw-mt-4">
                      <div className="sw-between sw-mb-2">
                        <span className="table-muted">Budget utilization</span>
                        <strong className="sw-utilization-label">{utilizationPct.toFixed(1)}%</strong>
                      </div>
                      <div className="progress-track" style={{ height: 8, maxWidth: "100%" }}>
                        <i style={{ width: `${utilizationPct}%` }} />
                      </div>
                    </div>
                  )}

                  {summary && (
                    <div className="sw-forecast-strip sw-mt-4">
                      <div>
                        <span>Predicted impressions</span>
                        <strong>{summary.expected_impressions !== null ? formatCount(Math.round(summary.expected_impressions)) : "—"}</strong>
                      </div>
                      <div>
                        <span>Predicted engagements</span>
                        <strong>{summary.expected_engagements !== null ? formatCount(Math.round(summary.expected_engagements)) : "—"}</strong>
                      </div>
                      <div>
                        <span>Predicted engagement rate</span>
                        <strong>{summary.expected_engagement_rate !== null ? formatPercent(summary.expected_engagement_rate) : "—"}</strong>
                      </div>
                      <div>
                        <span>Overall risk</span>
                        <strong>
                          {activeRisk ? (
                            <span className={`status-badge ${riskBadgeClass(activeRisk.overall_risk_level)}`}>
                              <i /> {activeRisk.overall_risk_level} ({Math.round(activeRisk.overall_risk_score * 100)}%)
                            </span>
                          ) : "—"}
                        </strong>
                      </div>
                    </div>
                  )}
                </section>

                {/* 2. Recommended Creator Allocation */}
                {allocationPlan && (
                  <section className="panel">
                    <div className="card-heading">
                      <div>
                        <h2>Recommended creator allocation</h2>
                        <p>Preliminary estimates per selected creator. Missing fields display &ldquo;&mdash;&rdquo;.</p>
                      </div>
                    </div>
                    {allocationPlan.allocation_breakdown.length === 0 ? (
                      <EmptyState title="No creators allocated" description="Adjust constraints or budget and run the strategy again." />
                    ) : (
                      <div className="data-table-scroll sw-mt-3">
                        <table className="data-table sw-alloc-table">
                          <thead>
                            <tr>
                              <th>Creator</th>
                              <th className="sw-num">Allocated</th>
                              <th className="sw-num">Budget %</th>
                              <th className="sw-num">Pred. impressions</th>
                              <th className="sw-num">Pred. engagements</th>
                              <th className="sw-num">Pred. ER</th>
                              <th>Risk</th>
                            </tr>
                          </thead>
                          <tbody>
                            {allocationPlan.allocation_breakdown.map((item) => {
                              const meta = creatorMetaByKey.get(item.creator_id);
                              const platform = typeof item.profile?.platform === "string" ? item.profile.platform : meta?.platform;
                              const tier = typeof item.profile?.tier === "string" ? item.profile.tier : meta?.tier;
                              const risk = creatorRiskFromIndicators(item.risk_indicators);
                              return (
                                <tr key={item.creator_id}>
                                  <td>
                                    <strong>{meta?.name ?? item.creator_id}</strong>
                                    <div className="table-muted">
                                      {meta?.name ? `${item.creator_id}` : ""}
                                      {platform ? `${meta?.name ? " · " : ""}${platform}` : ""}
                                      {tier ? ` · ${tier}` : ""}
                                    </div>
                                  </td>
                                  <td className="sw-num"><strong>{formatUsd(item.allocated_budget_usd, true)}</strong></td>
                                  <td className="sw-num">
                                    {Number.isFinite(item.budget_allocation_percentage)
                                      ? `${item.budget_allocation_percentage.toFixed(1)}%`
                                      : "—"}
                                  </td>
                                  <td className="sw-num">
                                    {item.predicted_impressions !== null ? formatCompact(item.predicted_impressions) : "—"}
                                  </td>
                                  <td className="sw-num">
                                    {item.predicted_engagements !== null ? formatCompact(item.predicted_engagements) : "—"}
                                  </td>
                                  <td className="sw-num">
                                    {item.predicted_engagement_rate !== null ? formatPercent(item.predicted_engagement_rate) : "—"}
                                  </td>
                                  <td>
                                    {risk ? (
                                      <span className={`status-badge ${risk.cls}`}>
                                        <i /> {risk.label}
                                      </span>
                                    ) : (
                                      <span className="table-muted">—</span>
                                    )}
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </section>
                )}

                {/* 3. Why this strategy? */}
                {activeRecommendation && (
                  <section className="panel">
                    <div className="card-heading">
                      <div>
                        <h2>Why this strategy?</h2>
                        <p>Clear summary built strictly from the workflow&rsquo;s optimization and risk outputs.</p>
                      </div>
                    </div>

                    <div className="sw-why-grid sw-mt-4">
                      <div className="sw-why-item">
                        <span className="sw-why-label"><TrendingUp size={13} /> Objective</span>
                        <p>
                          Optimized to <strong>{strategyObjectiveLabel.toLowerCase()}</strong>
                          {allocationPlan?.solver_status ? ` (solver status: ${allocationPlan.solver_status.toLowerCase()}).` : "."}
                        </p>
                      </div>
                      <div className="sw-why-item">
                        <span className="sw-why-label"><CheckCircle2 size={13} /> Allocation summary</span>
                        <p>
                          {selectedCount !== null && allocatedBudget !== null && totalBudget !== null
                            ? `Selected ${selectedCount} creator${selectedCount === 1 ? "" : "s"} using ${formatUsd(allocatedBudget, true)} of ${formatUsd(totalBudget, true)}.`
                            : "No allocation summary returned."}
                          {summary?.expected_engagements != null && summary?.expected_engagement_rate != null
                            ? ` Estimated output: ${formatCount(Math.round(summary.expected_engagements))} engagements (${formatPercent(summary.expected_engagement_rate)} ER, preliminary).`
                            : ""}
                        </p>
                      </div>
                    </div>

                    {remainingBudget !== null && remainingBudget > 0 && (
                      <div className="banner-warning sw-mt-3" style={{ marginBottom: 0 }}>
                        <Info size={16} />
                        <span>
                          <strong>{formatUsd(remainingBudget, true)} remains unallocated</strong> under the current budget and creator constraints. Keep it as a buffer or adjust constraints in Budget Optimization.
                        </span>
                      </div>
                    )}

                    {sortedRiskFactors.length > 0 && (
                      <div className="sw-mt-4">
                        <h3 className="sw-subheading" style={{ marginTop: 0 }}>
                          <ShieldAlert size={14} className="sw-inline-icon" /> Campaign risk highlights
                        </h3>
                        <div className="sw-risk-list">
                          {sortedRiskFactors.map((factor) => (
                            <div key={factor.key} className="sw-risk-row">
                              <div className="sw-between">
                                <strong>{formatRiskFactorTitle(factor.key)}</strong>
                                <span className={`status-badge ${riskBadgeClass(factor.level)}`}>
                                  <i /> {factor.level}
                                </span>
                              </div>
                              <p>{humanizeText(factor.explanation)}</p>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {(() => {
                      const assessment = activeRecommendation.creator_risk_assessment;
                      const creatorRisks = assessment?.creator_risks ?? [];
                      if (!assessment || creatorRisks.length === 0) return null;
                      const metricLabels: Record<string, string> = {
                        engagement_volatility: "Engagement volatility",
                        trust_deficit: "Trust deficit",
                        authenticity_deficit: "Authenticity deficit",
                        brand_safety_deficit: "Brand safety deficit",
                        historical_rate_cv: "Historical ER coefficient of variation",
                        suspicious_spike_penalty: "Suspicious spike penalty",
                      };
                      return (
                        <div className="sw-mt-4">
                          <h3 className="sw-subheading" style={{ marginTop: 0 }}>
                            <ShieldAlert size={14} className="sw-inline-icon" /> Creator historical risk (distinct from campaign risk)
                          </h3>
                          <div className="sw-risk-list">
                            {creatorRisks.map((item) => (
                              <div key={item.creator_id} className="sw-risk-row">
                                <div className="sw-between">
                                  <strong>{creatorMetaByKey.get(item.creator_id)?.name ?? item.creator_id}</strong>
                                  {item.risk_level ? (
                                    <span className={`status-badge ${riskBadgeClass(item.risk_level)}`}>
                                      <i /> {item.risk_level}
                                    </span>
                                  ) : <span className="status-badge status-draft"><i /> Insufficient data</span>}
                                </div>
                                <p>
                                  {item.risk_score != null ? `Risk score ${formatPercent(item.risk_score)}. ` : "No risk score was returned. "}
                                  {item.explanation ? humanizeText(item.explanation) : ""}
                                </p>
                                {item.supporting_metrics && Object.keys(item.supporting_metrics).length > 0 && (
                                  <dl className="sw-dl sw-mt-2">
                                    {Object.entries(item.supporting_metrics).map(([key, value]) => (
                                      <div key={key}>
                                        <dt>{metricLabels[key] ?? key.replaceAll("_", " ")}</dt>
                                        <dd>{Number.isFinite(value) ? value.toFixed(3) : "—"}</dd>
                                      </div>
                                    ))}
                                  </dl>
                                )}
                                <div className="prov-row">
                                  {typeof (item.is_synthetic ?? assessment.is_synthetic) === "boolean" && (
                                    <span
                                      className={`prov-badge ${(item.is_synthetic ?? assessment.is_synthetic) ? "prov-synthetic" : "prov-manual"}`}
                                    >
                                      {(item.is_synthetic ?? assessment.is_synthetic) ? "Synthetic inputs" : "Non-synthetic inputs"}
                                    </span>
                                  )}
                                  {(item.is_preliminary ?? assessment.is_preliminary ?? true) && (
                                    <span className="prov-badge prov-preliminary">Preliminary assessment</span>
                                  )}
                                </div>
                              </div>
                            ))}
                          </div>
                          {assessment.warnings?.map((warning, index) => (
                            <p className="table-muted" key={`${index}-${warning}`}>{humanizeText(warning)}</p>
                          ))}
                        </div>
                      );
                    })()}

                    {cleanedSuggestions.length > 0 && (
                      <div className="sw-mt-4">
                        <h3 className="sw-subheading" style={{ marginTop: 0 }}>Suggested next steps</h3>
                        <ul className="list-clean">
                          {cleanedSuggestions.map((sg, i) => <li key={i}>{sg}</li>)}
                        </ul>
                      </div>
                    )}

                    <div className="sw-action-cards-row sw-mt-4">
                      <div className="sw-action-hint">
                        <Link className="primary-button btn-sm" href="/ai-studio/budget-optimization">
                          Refine in Budget Optimization <ArrowRight size={13} />
                        </Link>
                        <span className="table-muted">Adjust budget limits, creator caps, and compare allocation scenarios.</span>
                      </div>
                      <div className="sw-action-hint">
                        <Link className="secondary-button btn-sm" href="/ai-studio/campaign-auditor">
                          Open Campaign Auditor <ArrowRight size={13} />
                        </Link>
                        <span className="table-muted">Compare observed campaign results against forecast and risk factors.</span>
                      </div>
                    </div>
                  </section>
                )}

                {/* 4. Collapsed Technical Details & Evidence */}
                <section className="panel">
                  <button
                    type="button"
                    className="sw-disclosure-btn"
                    onClick={() => setShowDetails((v) => !v)}
                    aria-expanded={showDetails}
                  >
                    <ChevronDown size={14} className={showDetails ? "sw-rotated" : ""} />
                    View technical details &amp; evidence
                  </button>

                  {showDetails && (
                    <div className="section-stack sw-mt-4">
                      <div>
                        <h3 className="sw-subheading" style={{ marginTop: 0 }}>Workflow execution status</h3>
                        <div className="pipeline-steps">
                          {PIPELINE_ORDER.map((step, i) => {
                            const done = result.status === "completed" || completedIdx >= i;
                            const failedHere =
                              result.status === "failed" &&
                              ((i === 0 && !result.campaign_prediction) ||
                                (i === 1 && result.campaign_prediction === null) ||
                                (i === 2 && result.campaign_prediction !== null && result.risk_assessment === null) ||
                                (i === 3 && result.risk_assessment !== null && (!result.allocation_plan || !result.allocation_plan.feasible)));
                            return (
                              <div key={step.key} className={`pipeline-step ${failedHere ? "fail" : done ? "done" : ""}`}>
                                <small>{failedHere ? "Failed" : done ? "Completed" : "Pending"}</small>
                                <strong>{step.label}</strong>
                              </div>
                            );
                          })}
                        </div>
                      </div>

                      {result.allocation_plan && (
                        <div>
                          <button type="button" className="secondary-button btn-sm" onClick={() => void refreshExplanation()} disabled={explaining}>
                            {explaining ? "Refreshing…" : "Refresh deterministic explanation"}
                          </button>
                        </div>
                      )}

                      {explainError && <ErrorState title="Explanation refresh failed" message={explainError} />}

                      {workflowWarnings.length > 0 && (
                        <div className="banner-warning" style={{ marginBottom: 0 }}>
                          <AlertTriangle size={15} />
                          <span>{workflowWarnings.join(" • ")}</span>
                        </div>
                      )}

                      {activeNodeTimings.length > 0 && (
                        <div>
                          <h3 className="sw-subheading" style={{ marginTop: 0 }}>Step timings</h3>
                          <div className="data-table-scroll">
                            <table className="data-table">
                              <thead>
                                <tr>
                                  <th>Step</th>
                                  <th>Status</th>
                                  <th className="sw-num">Duration</th>
                                </tr>
                              </thead>
                              <tbody>
                                {activeNodeTimings.map((t, idx) => (
                                  <tr key={`${t.node}-${idx}`}>
                                    <td><strong>{NODE_LABELS[t.node] ?? t.node}</strong></td>
                                    <td>{t.status}</td>
                                    <td className="sw-num">{t.duration_ms.toFixed(1)} ms</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}

                      {activeRecommendation?.adapter_name && (
                        <p className="table-muted" style={{ margin: 0 }}>
                          Explanation adapter: <strong>{activeRecommendation.adapter_name}</strong>
                          {activeRecommendation.adapter_name === "deterministic_mock" || activeRecommendation.adapter_name === "deterministic_fallback"
                            ? " (offline deterministic evidence selector — no external LLM call made)."
                            : " (grounded evidence-ID selector)."}
                        </p>
                      )}

                      {activeRecommendation?.evidence_ledger && activeRecommendation.evidence_ledger.entries.length > 0 && (
                        <div>
                          <h3 className="sw-subheading" style={{ marginTop: 0 }}>
                            Evidence ledger ({activeRecommendation.evidence_ledger.entries.length} entries)
                          </h3>
                          <div className="data-table-scroll">
                            <table className="data-table">
                              <thead>
                                <tr>
                                  <th>Fact ID</th>
                                  <th>Source</th>
                                  <th>Category</th>
                                  <th>Entity</th>
                                </tr>
                              </thead>
                              <tbody>
                                {activeRecommendation.evidence_ledger.entries.slice(0, 30).map((e) => (
                                  <tr key={e.fact_id}>
                                    <td><strong>{e.fact_id}</strong></td>
                                    <td>{e.source}</td>
                                    <td>{e.category}</td>
                                    <td>{e.entity_id ?? "—"}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}

                      {activeRecommendation?.caveats && activeRecommendation.caveats.length > 0 && (
                        <div>
                          <h3 className="sw-subheading" style={{ marginTop: 0 }}>Caveats &amp; provenance</h3>
                          <ul className="list-clean">
                            {activeRecommendation.caveats.map((c, i) => <li key={i}>{c}</li>)}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}
                </section>
              </>
            )}
          </div>
        </>
      )}
    </div>
  );
}
