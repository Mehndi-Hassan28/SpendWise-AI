"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AlertTriangle, CheckCircle2, Layers, RefreshCw, Sparkles } from "lucide-react";
import {
  allocateBudget,
  ApiError,
  compareScenarios,
  generateScenarios,
  getCreator,
  getErrorMessage,
  listCampaignParticipations,
  listCampaigns,
  listCreators,
  listProfileSnapshots,
  type AlternativeScenarioSet,
  type Campaign,
  type CreatorAllocationPlan,
  type CreatorDetail,
  type MetricSnapshot,
  type OptimizationObjective,
  type OptimizationProblemInput,
  type Platform,
  type RiskLevel,
  type ScenarioComparisonResult,
} from "@/lib/api";
import {
  buildOptimizationCandidate,
  formatCompact,
  formatPercent,
  formatUsd,
  toNumber,
} from "@/lib/workbench-utils";
import { ChartCard } from "@/components/ui/chart-card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { StatCard } from "@/components/ui/stat-card";
import { ProvenanceTag } from "@/components/workbench/provenance-tag";
import { MotionReveal } from "@/components/ui/motion-reveal";

interface CreatorBundle {
  creator: CreatorDetail;
  snapshotByProfile: Record<string, MetricSnapshot | null>;
}

const OBJECTIVES: Array<{ value: OptimizationObjective; label: string }> = [
  { value: "maximize_expected_engagements", label: "Maximize expected engagements" },
  { value: "maximize_expected_impressions", label: "Maximize expected impressions" },
  { value: "maximize_engagement_rate", label: "Maximize engagement rate" },
];
const PLATFORMS: Platform[] = ["instagram", "youtube", "tiktok", "x", "twitch"];

export function OptimizationPreview() {
  const searchParams = useSearchParams();
  const initialCampaignId = searchParams.get("campaign_id") ?? "";
  const initialCreatorsParam = searchParams.get("creators") ?? "";

  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [totalCampaigns, setTotalCampaigns] = useState(0);
  const [bundles, setBundles] = useState<CreatorBundle[]>([]);
  const [totalCreators, setTotalCreators] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [selectedCampaignId, setSelectedCampaignId] = useState(initialCampaignId);
  const [selectedCreatorIds, setSelectedCreatorIds] = useState<string[]>(
    initialCreatorsParam ? initialCreatorsParam.split(",").filter(Boolean) : [],
  );

  const [budgetUsd, setBudgetUsd] = useState("15000");
  const [objective, setObjective] = useState<OptimizationObjective>("maximize_expected_engagements");
  const [minCreators, setMinCreators] = useState("1");
  const [maxCreators, setMaxCreators] = useState("5");
  const [maxRiskScore, setMaxRiskScore] = useState("0.35");
  const [maxRiskLevel, setMaxRiskLevel] = useState<RiskLevel | "">("");
  const [maxShare, setMaxShare] = useState("0.60");
  const [allowedPlatforms, setAllowedPlatforms] = useState<Platform[]>([]);
  const [excludeSpike, setExcludeSpike] = useState(false);

  const [running, setRunning] = useState(false);
  const [runningScenarios, setRunningScenarios] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [infeasibleDetails, setInfeasibleDetails] = useState<string[]>([]);

  const [plan, setPlan] = useState<CreatorAllocationPlan | null>(null);
  const [scenarioSet, setScenarioSet] = useState<AlternativeScenarioSet | null>(null);
  const [comparison, setComparison] = useState<ScenarioComparisonResult | null>(null);
  const [comparisonError, setComparisonError] = useState<string | null>(null);
  const [retryingCompare, setRetryingCompare] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const [campRes, creatorRes] = await Promise.all([
        listCampaigns({ limit: 100, sort_by: "start_date", sort_order: "desc" }),
        listCreators({ is_active: true, limit: 40, sort_by: "display_name", sort_order: "asc" }),
      ]);
      setCampaigns(campRes.items);
      setTotalCampaigns(campRes.total);
      setTotalCreators(creatorRes.total);
      const activeCampId =
        selectedCampaignId && campRes.items.some((c) => c.id === selectedCampaignId)
          ? selectedCampaignId
          : campRes.items[0]?.id ?? "";
      setSelectedCampaignId(activeCampId);

      const loaded = await Promise.all(
        creatorRes.items.slice(0, 25).map(async (c) => {
          const detail = await getCreator(c.id);
          const pairs = await Promise.all(
            detail.profiles.map(async (p) => {
              const res = await listProfileSnapshots(p.id, {
                limit: 1,
                sort_by: "captured_at",
                sort_order: "desc",
              });
              return [p.id, res.items[0] ?? null] as const;
            }),
          );
          return { creator: detail, snapshotByProfile: Object.fromEntries(pairs) };
        }),
      );
      setBundles(loaded);

      if (activeCampId && !initialCreatorsParam) {
        const parts = await listCampaignParticipations(activeCampId, { limit: 50 });
        if (parts.items.length > 0) {
          setSelectedCreatorIds(parts.items.map((p) => p.creator_id));
        } else {
          setSelectedCreatorIds(loaded.map((b) => b.creator.id));
        }
      } else if (selectedCreatorIds.length === 0) {
        setSelectedCreatorIds(loaded.map((b) => b.creator.id));
      }
    } catch (err) {
      setLoadError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [selectedCampaignId, initialCreatorsParam, selectedCreatorIds.length]);

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const selectedCampaign = useMemo(
    () => campaigns.find((c) => c.id === selectedCampaignId) ?? null,
    [campaigns, selectedCampaignId],
  );

  useEffect(() => {
    if (selectedCampaign) {
      setBudgetUsd(String(toNumber(selectedCampaign.budget_usd)));
      setMaxRiskScore(String(toNumber(selectedCampaign.risk_ceiling)));
    }
  }, [selectedCampaign]);

  function buildProblem(): OptimizationProblemInput | null {
    const chosen = bundles.filter((b) => selectedCreatorIds.includes(b.creator.id));
    const candidates = chosen
      .map((b) => {
        const profile = b.creator.profiles.find((p) => p.is_active) ?? b.creator.profiles[0];
        if (!profile) return null;
        return buildOptimizationCandidate(
          b.creator,
          profile,
          b.snapshotByProfile[profile.id] ?? null,
        );
      })
      .filter((x): x is NonNullable<typeof x> => x !== null);

    if (candidates.length === 0) {
      setErrorMsg("Select at least one creator with a platform profile.");
      return null;
    }

    const budgetText = budgetUsd.trim();
    const parsedBudget = budgetText === "" ? Number.NaN : Number.parseFloat(budgetText);
    if (!Number.isFinite(parsedBudget) || parsedBudget <= 0) {
      setErrorMsg("Enter a positive finite total budget (USD).");
      return null;
    }

    const minText = minCreators.trim();
    const parsedMinCreators = minText === "" ? 1 : Number(minText);
    if (!Number.isInteger(parsedMinCreators) || parsedMinCreators < 1) {
      setErrorMsg("Minimum creators must be a whole integer of at least 1.");
      return null;
    }

    const maxText = maxCreators.trim();
    const parsedMaxCreators = maxText === "" ? null : Number(maxText);
    if (parsedMaxCreators !== null && (!Number.isInteger(parsedMaxCreators) || parsedMaxCreators < parsedMinCreators)) {
      setErrorMsg("Maximum creators must be a whole integer greater than or equal to minimum creators.");
      return null;
    }

    const riskText = maxRiskScore.trim();
    const parsedMaxRisk = riskText === "" ? null : Number.parseFloat(riskText);
    if (parsedMaxRisk !== null && (!Number.isFinite(parsedMaxRisk) || parsedMaxRisk < 0 || parsedMaxRisk > 1)) {
      setErrorMsg("Max risk score must be between 0 and 1 (inclusive).");
      return null;
    }

    const shareText = maxShare.trim();
    const parsedMaxShare = shareText === "" ? null : Number.parseFloat(shareText);
    if (parsedMaxShare !== null && (!Number.isFinite(parsedMaxShare) || parsedMaxShare < 0.05 || parsedMaxShare > 1)) {
      setErrorMsg("Max budget share per creator must be between 0.05 and 1.");
      return null;
    }

    const anySynthetic =
      (selectedCampaign?.is_synthetic ?? false) || candidates.some((c) => c.is_synthetic);

    return {
      campaign_id: selectedCampaign?.external_key ?? "ad-hoc-opt",
      campaign_objective: selectedCampaign?.objective ?? "conversions",
      target_region: selectedCampaign?.target_region ?? "US",
      optimization_objective: objective,
      constraints: {
        total_budget_usd: parsedBudget,
        currency: "USD",
        min_creators: parsedMinCreators,
        max_creators: parsedMaxCreators,
        max_risk_score: parsedMaxRisk,
        max_risk_level: maxRiskLevel || null,
        max_budget_share_per_creator: parsedMaxShare,
        allowed_platforms: allowedPlatforms.length > 0 ? allowedPlatforms : null,
        require_active: true,
        exclude_suspicious_spike: excludeSpike,
      },
      candidates,
      is_synthetic: anySynthetic,
      data_source: anySynthetic ? "synthetic" : "manual",
    };
  }

  async function handleOptimize() {
    setErrorMsg(null);
    setInfeasibleDetails([]);
    const problem = buildProblem();
    if (!problem) return;

    setRunning(true);
    try {
      const res = await allocateBudget(problem);
      setPlan(res.result);
    } catch (err) {
      setPlan(null);
      if (err instanceof ApiError && err.code === "OPTIMIZATION_INFEASIBLE") {
        const msgs = (err.details ?? [])
          .map((d) => (typeof d.message === "string" ? d.message : null))
          .filter((x): x is string => x !== null);
        setErrorMsg(err.message);
        setInfeasibleDetails(msgs);
      } else {
        setErrorMsg(getErrorMessage(err));
      }
    } finally {
      setRunning(false);
    }
  }

  async function runComparison(targetScenarios: AlternativeScenarioSet) {
    setComparisonError(null);
    setRetryingCompare(true);
    try {
      const cmpRes = await compareScenarios(targetScenarios);
      setComparison(cmpRes.result);
    } catch (err) {
      setComparison(null);
      setComparisonError(getErrorMessage(err));
    } finally {
      setRetryingCompare(false);
    }
  }

  async function handleScenarios() {
    setErrorMsg(null);
    setComparisonError(null);
    setInfeasibleDetails([]);
    const problem = buildProblem();
    if (!problem) return;

    setRunningScenarios(true);
    try {
      const scenRes = await generateScenarios(problem);
      setScenarioSet(scenRes.result);
      if (scenRes.result.scenarios.length > 0) {
        await runComparison(scenRes.result);
      } else {
        setComparison(null);
      }
    } catch (err) {
      setScenarioSet(null);
      setComparison(null);
      setErrorMsg(getErrorMessage(err));
    } finally {
      setRunningScenarios(false);
    }
  }

  function togglePlatform(p: Platform) {
    setAllowedPlatforms((prev) =>
      prev.includes(p) ? prev.filter((item) => item !== p) : [...prev, p],
    );
  }

  function toggleCreator(id: string) {
    setSelectedCreatorIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }

  const planTotalBudget = plan
    ? plan.summary.total_spending_usd + plan.summary.remaining_budget_usd
    : 0;
  const utilizationPct =
    plan && planTotalBudget > 0
      ? Math.min(100, (plan.summary.total_spending_usd / planTotalBudget) * 100)
      : 0;

  return (
    <MotionReveal className="optimization-results-reveal"><div className="section-stack">
      {loadError && <ErrorState title="Could not load campaigns or creators" message={loadError} onRetry={() => void loadData()} />}

      {loading ? (
        <LoadingState label="Loading optimization inputs" rows={4} />
      ) : (
        <>
          <section className="panel">
            <div className="card-heading">
              <div>
                <h2>OR-Tools Budget Optimizer</h2>
                <p>Calls POST /api/v1/optimization/allocate, /scenarios, and /compare</p>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button type="button" className="secondary-button" onClick={() => void loadData()}>
                  <RefreshCw size={14} /> Refresh
                </button>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => void handleScenarios()}
                  disabled={runningScenarios || bundles.length === 0}
                >
                  <Layers size={14} /> {runningScenarios ? "Generating…" : "Compare Scenarios"}
                </button>
                <button
                  type="button"
                  className="primary-button"
                  onClick={() => void handleOptimize()}
                  disabled={running || bundles.length === 0}
                >
                  <Sparkles size={14} /> {running ? "Solving…" : "Run Optimization"}
                </button>
              </div>
            </div>

            <div className="form-grid-3" style={{ marginTop: 14 }}>
              <label className="form-field">
                Campaign Preset
                <select value={selectedCampaignId} onChange={(e) => setSelectedCampaignId(e.target.value)}>
                  <option value="">Custom problem</option>
                  {campaigns.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({formatUsd(c.budget_usd)})
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                Total Budget (USD)
                <input type="number" min="1" step="100" value={budgetUsd} onChange={(e) => setBudgetUsd(e.target.value)} />
              </label>
              <label className="form-field">
                Optimization Objective
                <select value={objective} onChange={(e) => setObjective(e.target.value as OptimizationObjective)}>
                  {OBJECTIVES.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                Min Creators
                <input type="number" min="1" value={minCreators} onChange={(e) => setMinCreators(e.target.value)} />
              </label>
              <label className="form-field">
                Max Creators
                <input type="number" min="1" value={maxCreators} onChange={(e) => setMaxCreators(e.target.value)} />
              </label>
              <label className="form-field">
                Max Risk Score (0–1)
                <input type="number" min="0" max="1" step="0.05" value={maxRiskScore} onChange={(e) => setMaxRiskScore(e.target.value)} />
              </label>
              <label className="form-field">
                Max Risk Level
                <select value={maxRiskLevel} onChange={(e) => setMaxRiskLevel(e.target.value as RiskLevel | "")}>
                  <option value="">No level cap</option>
                  <option value="LOW">LOW</option>
                  <option value="MEDIUM">MEDIUM</option>
                  <option value="HIGH">HIGH</option>
                </select>
              </label>
              <label className="form-field">
                Max Share / Creator (0–1)
                <input type="number" min="0.05" max="1" step="0.05" value={maxShare} onChange={(e) => setMaxShare(e.target.value)} />
              </label>
              <div className="form-field" style={{ justifyContent: "flex-end" }}>
                <label className="checkbox-row">
                  <input type="checkbox" checked={excludeSpike} onChange={(e) => setExcludeSpike(e.target.checked)} />
                  Exclude suspicious spikes
                </label>
              </div>
            </div>

            <div style={{ marginTop: 12 }}>
              <span className="table-muted">Allowed platforms (empty = any):</span>
              <div className="chip-row" style={{ marginTop: 6 }}>
                {PLATFORMS.map((p) => (
                  <label
                    key={p}
                    className="chip checkbox-row"
                    style={{
                      borderColor: allowedPlatforms.includes(p) ? "var(--teal)" : undefined,
                      background: allowedPlatforms.includes(p) ? "var(--teal-soft)" : undefined,
                    }}
                  >
                    <input type="checkbox" checked={allowedPlatforms.includes(p)} onChange={() => togglePlatform(p)} />
                    {p}
                  </label>
                ))}
              </div>
            </div>

            <div style={{ marginTop: 12 }}>
              <span className="table-muted">
                Candidate creators ({selectedCreatorIds.length} selected · showing {bundles.length} of {totalCreators} active):
              </span>
              {(bundles.length < totalCreators || campaigns.length < totalCampaigns) && (
                <div className="banner-info" style={{ marginTop: 8, marginBottom: 4 }}>
                  <AlertTriangle size={14} aria-hidden="true" />
                  <span>
                    Loaded {campaigns.length}/{totalCampaigns} campaigns and the first {bundles.length}/{totalCreators} active creators. Filter or review your roster in Creator Discovery to include additional creators.
                  </span>
                </div>
              )}
              <div className="chip-row" style={{ marginTop: 6 }}>
                {bundles.map((b) => (
                  <label
                    key={b.creator.id}
                    className="chip checkbox-row"
                    style={{
                      borderColor: selectedCreatorIds.includes(b.creator.id) ? "var(--violet)" : undefined,
                      background: selectedCreatorIds.includes(b.creator.id) ? "var(--violet-soft)" : undefined,
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={selectedCreatorIds.includes(b.creator.id)}
                      onChange={() => toggleCreator(b.creator.id)}
                    />
                    {b.creator.display_name}
                  </label>
                ))}
              </div>
            </div>
          </section>

          {errorMsg && (
            <div className="section-stack">
              <ErrorState
                title={infeasibleDetails.length > 0 ? "No feasible allocation found" : "Optimization error"}
                message={errorMsg}
              />
              {infeasibleDetails.length > 0 && (
                <section className="panel">
                  <h2>Constraint Issues</h2>
                  <ul className="list-clean">
                    {infeasibleDetails.map((msg, i) => (
                      <li key={i}>
                        <AlertTriangle size={13} style={{ display: "inline", marginRight: 6, color: "var(--amber)" }} />
                        {msg}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </div>
          )}

          {plan && (
            <>
              <div className="banner-success">
                <CheckCircle2 size={16} />
                <div style={{ flex: 1 }}>
                  <strong>Solver status: {plan.solver_status}</strong> — selected{" "}
                  {plan.summary.selected_creator_count} creator(s) totaling{" "}
                  {formatUsd(plan.summary.total_spending_usd)} ({utilizationPct.toFixed(1)}% utilization).
                </div>
                <ProvenanceTag isSynthetic={plan.is_synthetic} isPreliminary dataSource={plan.data_source} />
              </div>

              <div className="stats-grid">
                <StatCard title="Allocated Spend" value={formatUsd(plan.summary.total_spending_usd)} change={`${utilizationPct.toFixed(1)}%`} note="budget utilization" icon={Sparkles} tone="mint" />
                <StatCard title="Remaining Budget" value={formatUsd(plan.summary.remaining_budget_usd)} change="unallocated" note="available buffer" icon={Layers} tone="indigo" />
                <StatCard title="Expected Impressions" value={formatCompact(plan.summary.expected_impressions)} change={`${plan.summary.selected_creator_count} creators`} note="preliminary estimate" icon={Sparkles} tone="blue" />
                <StatCard title="Expected Engagements" value={formatCompact(plan.summary.expected_engagements)} change={formatPercent(plan.summary.expected_engagement_rate)} note="predicted ER" icon={CheckCircle2} tone="purple" />
              </div>

              <ChartCard title="Allocation Breakdown" description="Selected creators, share of total budget, and preliminary ML estimates">
                <div className="progress-track" style={{ height: 10, margin: "12px 0 16px" }}>
                  <i style={{ width: `${utilizationPct}%` }} />
                </div>

                <svg viewBox={`0 0 560 ${Math.max(70, plan.allocation_breakdown.length * 36 + 16)}`} className="svg-chart" role="img" aria-label="Creator budget allocation horizontal bars">
                  {plan.allocation_breakdown.map((item, idx) => {
                    const y = 12 + idx * 36;
                    const w = Math.max(8, (item.budget_allocation_percentage / 100) * 340);
                    return (
                      <g key={item.creator_id}>
                        <text x="6" y={y + 15} className="bar-label" fill="var(--text)">
                          {item.creator_id.slice(0, 18)}
                        </text>
                        <rect x="132" y={y + 3} width="340" height="18" rx="4" fill="rgba(148,163,184,0.12)" />
                        <rect x="132" y={y + 3} width={w} height="18" rx="4" fill={idx % 2 === 0 ? "#14b8a6" : "#8b5cf6"} />
                        <text x="480" y={y + 15} className="bar-value">
                          {formatUsd(item.allocated_budget_usd)} ({item.budget_allocation_percentage.toFixed(1)}%)
                        </text>
                      </g>
                    );
                  })}
                </svg>

                <div className="data-table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Creator</th>
                        <th>Platform</th>
                        <th>Tier</th>
                        <th>Allocated</th>
                        <th>Share</th>
                        <th>Exp. Impr.</th>
                        <th>Exp. Eng.</th>
                        <th>Pred ER</th>
                      </tr>
                    </thead>
                    <tbody>
                      {plan.allocation_breakdown.map((item) => (
                        <tr key={item.creator_id}>
                          <td><strong>{item.creator_id}</strong></td>
                          <td>{String(item.profile.platform ?? "—")}</td>
                          <td>{String(item.profile.tier ?? "—")}</td>
                          <td><strong>{formatUsd(item.allocated_budget_usd)}</strong></td>
                          <td>{item.budget_allocation_percentage.toFixed(1)}%</td>
                          <td>{formatCompact(item.predicted_impressions)}</td>
                          <td>{formatCompact(item.predicted_engagements)}</td>
                          <td>{formatPercent(item.predicted_engagement_rate)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {plan.warnings.length > 0 && (
                  <ul className="list-clean">
                    {plan.warnings.map((w, i) => (
                      <li key={i}><strong>{w.code}:</strong> {w.message}</li>
                    ))}
                  </ul>
                )}
              </ChartCard>
            </>
          )}

          {scenarioSet && (
            <section className="panel">
              <div className="card-heading">
                <div>
                  <h2>Alternative Scenarios ({scenarioSet.scenarios.length})</h2>
                  <p>Generated by POST /api/v1/optimization/scenarios &amp; compared via /compare</p>
                </div>
                <ProvenanceTag isSynthetic={scenarioSet.is_synthetic} isPreliminary dataSource={scenarioSet.data_source} />
              </div>
              {scenarioSet.scenarios.length === 0 ? (
                <EmptyState title="No scenarios returned" description="Adjust constraints to generate feasible alternatives." />
              ) : (
                <div className="data-table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Scenario</th>
                        <th>Scenario Status</th>
                        <th>Solver</th>
                        <th>Creators</th>
                        <th>Spend</th>
                        <th>Exp. Impr.</th>
                        <th>Exp. Eng.</th>
                        <th>Pred ER</th>
                      </tr>
                    </thead>
                    <tbody>
                      {scenarioSet.scenarios.map((s, idx) => (
                        <tr key={`${s.scenario_name}-${idx}`}>
                          <td><strong>{s.scenario_name}</strong></td>
                          <td>{s.status}</td>
                          <td>{s.solver_status}</td>
                          <td>{s.summary.selected_creator_count}</td>
                          <td>{formatUsd(s.summary.total_spending_usd)}</td>
                          <td>{formatCompact(s.summary.expected_impressions)}</td>
                          <td>{formatCompact(s.summary.expected_engagements)}</td>
                          <td>{formatPercent(s.summary.expected_engagement_rate)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {comparisonError && (
                <div style={{ marginTop: 12 }}>
                  <ErrorState
                    title="Scenario comparison failed"
                    message={comparisonError}
                    onRetry={retryingCompare ? undefined : () => void runComparison(scenarioSet)}
                  />
                </div>
              )}
              {comparison && (
                <div style={{ marginTop: 12 }} className="section-stack">
                  <div className="banner-info" style={{ marginBottom: 0 }}>
                    <span>
                      <strong>Comparison baseline:</strong> {comparison.baseline_scenario_name ?? "None"} ·{" "}
                      {comparison.metric_comparisons.length} scenario(s) compared
                      {comparison.prediction_label ? ` (${comparison.prediction_label.replaceAll("_", " ")})` : ""}.
                    </span>
                  </div>
                  {comparison.objective_rankings.length > 0 && (
                    <div className="chip-row">
                      {comparison.objective_rankings.map((rank) => (
                        <span key={rank.objective} className="chip">
                          <strong>{rank.metric.replaceAll("_", " ")}:</strong>{" "}
                          {rank.strongest_scenario_names.length > 0
                            ? rank.strongest_scenario_names.join(", ")
                            : "no eligible scenario"}
                        </span>
                      ))}
                    </div>
                  )}
                  {comparison.warnings.length > 0 && (
                    <ul className="list-clean">
                      {comparison.warnings.map((w, i) => (
                        <li key={i}>
                          {typeof w === "string"
                            ? w
                            : `${w.code ? `${w.code}: ` : ""}${w.message ?? "Comparison warning"}`}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </section>
          )}
        </>
      )}
    </div></MotionReveal>
  );
}
