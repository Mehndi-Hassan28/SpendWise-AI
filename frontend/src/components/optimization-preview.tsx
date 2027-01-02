"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRight, CheckCircle2, ChevronDown, Layers, Sparkles } from "lucide-react";
import {
  allocateBudget,
  ApiError,
  compareScenarios,
  generateScenarios,
  getErrorMessage,
  type AlternativeScenarioSet,
  type CreatorAllocationPlan,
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
import { useWorkflow } from "@/components/workflow/workflow-context";
import {
  hasPlatformProfile,
  resolveWorkflowCreatorSelection,
} from "@/lib/workflow-creator-selection";
import { resolveCampaignOptimizationRestrictions } from "@/lib/workflow-optimization-restrictions";
import { ChartCard } from "@/components/ui/chart-card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { StatCard } from "@/components/ui/stat-card";
import { ProvenanceTag } from "@/components/workbench/provenance-tag";

const OBJECTIVES: Array<{ value: OptimizationObjective; label: string }> = [
  { value: "maximize_expected_engagements", label: "Maximize engagements" },
  { value: "maximize_expected_impressions", label: "Maximize impressions" },
  { value: "maximize_engagement_rate", label: "Maximize engagement rate" },
];
const PLATFORMS: Platform[] = ["instagram", "youtube", "tiktok", "x", "twitch"];

export function OptimizationPreview() {
  const {
    loadingData,
    dataError,
    creatorBundles,
    activeCampaign,
    selectedCreatorIds,
    ensureCreatorBundles,
    refreshSharedData,
  } = useWorkflow();

  const [budgetOverride, setBudgetOverride] = useState("15000");
  const [objective, setObjective] = useState<OptimizationObjective>("maximize_expected_engagements");
  const [minCreators, setMinCreators] = useState("1");
  const [maxCreators, setMaxCreators] = useState("5");
  const [maxRiskScore, setMaxRiskScore] = useState("0.35");
  const [maxRiskLevel, setMaxRiskLevel] = useState<RiskLevel | "">("");
  const [maxShare, setMaxShare] = useState("0.60");
  const [allowedPlatforms, setAllowedPlatforms] = useState<Platform[]>([]);
  const [excludeSpike, setExcludeSpike] = useState(false);

  const [showConstraints, setShowConstraints] = useState(false);

  const [running, setRunning] = useState(false);
  const [runningScenarios, setRunningScenarios] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [infeasibleDetails, setInfeasibleDetails] = useState<string[]>([]);

  const [plan, setPlan] = useState<CreatorAllocationPlan | null>(null);
  const [scenarioSet, setScenarioSet] = useState<AlternativeScenarioSet | null>(null);
  const [comparison, setComparison] = useState<ScenarioComparisonResult | null>(null);
  const [comparisonError, setComparisonError] = useState<string | null>(null);

  const resultsRef = useRef<HTMLDivElement | null>(null);
  const [scrollSeq, setScrollSeq] = useState(0);

  useEffect(() => {
    if (scrollSeq === 0 || !resultsRef.current) return;
    resultsRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [scrollSeq]);

  // Sync budget & risk ceiling automatically from the shared active campaign.
  useEffect(() => {
    if (activeCampaign) {
      setBudgetOverride(String(toNumber(activeCampaign.budget_usd)));
      setMaxRiskScore(String(toNumber(activeCampaign.risk_ceiling)));
    }
  }, [activeCampaign]);

  const effectiveBundles = useMemo(() => {
    if (selectedCreatorIds.length > 0) {
      return creatorBundles.filter((b) => selectedCreatorIds.includes(b.creator.id));
    }
    return creatorBundles;
  }, [creatorBundles, selectedCreatorIds]);

  function buildProblem(sourceBundles = effectiveBundles): OptimizationProblemInput | null {
    const restrictions = resolveCampaignOptimizationRestrictions(
      activeCampaign?.target_platform,
      activeCampaign?.target_category,
      allowedPlatforms,
    );
    if (!restrictions.ok) {
      setErrorMsg(restrictions.error);
      return null;
    }

    const candidates = sourceBundles
      .map((b) => {
        const profile = b.creator.profiles.find((p) => p.is_active) ?? b.creator.profiles[0];
        if (!profile) return null;
        return buildOptimizationCandidate(b.creator, profile, b.snapshotByProfile[profile.id] ?? null);
      })
      .filter((x): x is NonNullable<typeof x> => x !== null);

    if (candidates.length === 0) {
      setErrorMsg("No eligible creators with platform profiles found. Shortlist creators in Influencer Intel first.");
      return null;
    }

    const parsedBudget = Number.parseFloat(budgetOverride.trim());
    if (!Number.isFinite(parsedBudget) || parsedBudget <= 0) {
      setErrorMsg("Enter a positive total budget (USD).");
      return null;
    }
    const parsedMinCreators = minCreators.trim() === "" ? 1 : Number(minCreators.trim());
    if (!Number.isInteger(parsedMinCreators) || parsedMinCreators < 1) {
      setErrorMsg("Minimum creators must be a whole number of at least 1.");
      return null;
    }
    const parsedMaxCreators = maxCreators.trim() === "" ? null : Number(maxCreators.trim());
    if (parsedMaxCreators !== null && (!Number.isInteger(parsedMaxCreators) || parsedMaxCreators < parsedMinCreators)) {
      setErrorMsg("Maximum creators must be greater than or equal to minimum creators.");
      return null;
    }
    const parsedMaxRisk = maxRiskScore.trim() === "" ? null : Number.parseFloat(maxRiskScore.trim());
    if (parsedMaxRisk !== null && (!Number.isFinite(parsedMaxRisk) || parsedMaxRisk < 0 || parsedMaxRisk > 1)) {
      setErrorMsg("Max risk score must be between 0 and 1.");
      return null;
    }
    const parsedMaxShare = maxShare.trim() === "" ? null : Number.parseFloat(maxShare.trim());
    if (parsedMaxShare !== null && (!Number.isFinite(parsedMaxShare) || parsedMaxShare < 0.05 || parsedMaxShare > 1)) {
      setErrorMsg("Max share per creator must be between 0.05 and 1.");
      return null;
    }

    const anySynthetic = (activeCampaign?.is_synthetic ?? false) || candidates.some((c) => c.is_synthetic);

    return {
      campaign_id: activeCampaign?.external_key ?? "ad-hoc-opt",
      campaign_objective: activeCampaign?.objective ?? "conversions",
      target_region: activeCampaign?.target_region ?? "US",
      optimization_objective: objective,
      constraints: {
        total_budget_usd: parsedBudget,
        currency: "USD",
        min_creators: parsedMinCreators,
        max_creators: parsedMaxCreators,
        max_risk_score: parsedMaxRisk,
        max_risk_level: maxRiskLevel || null,
        max_budget_share_per_creator: parsedMaxShare,
        allowed_platforms: restrictions.allowedPlatforms,
        required_categories: restrictions.requiredCategories,
        start_date: activeCampaign?.start_date ?? null,
        end_date: activeCampaign?.end_date ?? null,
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
    let sourceBundles = effectiveBundles;
    try {
      if (selectedCreatorIds.length > 0) {
        sourceBundles = await ensureCreatorBundles(selectedCreatorIds);
      }
    } catch (err) {
      setErrorMsg(getErrorMessage(err));
      setScrollSeq((n) => n + 1);
      return;
    }
    const selection = resolveWorkflowCreatorSelection(
      sourceBundles,
      selectedCreatorIds,
      sourceBundles.length,
      hasPlatformProfile,
    );
    if (selection.missingIds.length > 0) {
      setErrorMsg(`${selection.missingIds.length} selected creator(s) have no platform profile. Update the shortlist and try again.`);
      setScrollSeq((n) => n + 1);
      return;
    }
    const problem = buildProblem(selection.bundles);
    if (!problem) {
      setScrollSeq((n) => n + 1);
      return;
    }

    setRunning(true);
    try {
      const res = await allocateBudget(problem);
      setPlan(res.result);
      setScrollSeq((n) => n + 1);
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
      setScrollSeq((n) => n + 1);
    } finally {
      setRunning(false);
    }
  }

  async function handleScenarios() {
    setErrorMsg(null);
    setComparisonError(null);
    setInfeasibleDetails([]);
    let sourceBundles = effectiveBundles;
    try {
      if (selectedCreatorIds.length > 0) {
        sourceBundles = await ensureCreatorBundles(selectedCreatorIds);
      }
    } catch (err) {
      setErrorMsg(getErrorMessage(err));
      setScrollSeq((n) => n + 1);
      return;
    }
    const selection = resolveWorkflowCreatorSelection(
      sourceBundles,
      selectedCreatorIds,
      sourceBundles.length,
      hasPlatformProfile,
    );
    if (selection.missingIds.length > 0) {
      setErrorMsg(`${selection.missingIds.length} selected creator(s) have no platform profile. Update the shortlist and try again.`);
      setScrollSeq((n) => n + 1);
      return;
    }
    const problem = buildProblem(selection.bundles);
    if (!problem) {
      setScrollSeq((n) => n + 1);
      return;
    }

    setRunningScenarios(true);
    try {
      const scenRes = await generateScenarios(problem);
      setScenarioSet(scenRes.result);
      if (scenRes.result.scenarios.length > 0) {
        try {
          const cmpRes = await compareScenarios(scenRes.result);
          setComparison(cmpRes.result);
        } catch (err) {
          setComparison(null);
          setComparisonError(getErrorMessage(err));
        }
      } else {
        setComparison(null);
      }
      setScrollSeq((n) => n + 1);
    } catch (err) {
      setScenarioSet(null);
      setComparison(null);
      setErrorMsg(getErrorMessage(err));
      setScrollSeq((n) => n + 1);
    } finally {
      setRunningScenarios(false);
    }
  }

  function togglePlatform(p: Platform) {
    setAllowedPlatforms((prev) => (prev.includes(p) ? prev.filter((item) => item !== p) : [...prev, p]));
  }

  const planTotalBudget = plan ? plan.summary.total_spending_usd + plan.summary.remaining_budget_usd : 0;
  const utilizationPct = plan && planTotalBudget > 0 ? Math.min(100, (plan.summary.total_spending_usd / planTotalBudget) * 100) : 0;

  return (
    <div className="section-stack">
      {dataError && (
        <ErrorState title="Could not load inputs" message={dataError} onRetry={() => void refreshSharedData()} />
      )}

      {loadingData && creatorBundles.length === 0 ? (
        <LoadingState label="Loading optimization workspace" rows={4} />
      ) : (
        <>
          <section className="panel">
            <div className="card-heading">
              <div>
                <h2>OR-Tools budget allocation</h2>
                <p>
                  {selectedCreatorIds.length > 0
                    ? `Optimizing across your ${effectiveBundles.length} shortlisted creator(s)`
                    : `Optimizing across all ${effectiveBundles.length} loaded active creators`}
                  {activeCampaign ? ` for "${activeCampaign.name}".` : "."}
                </p>
              </div>
              <div className="sw-action-group">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => void handleScenarios()}
                  disabled={runningScenarios || (selectedCreatorIds.length === 0 && effectiveBundles.length === 0)}
                >
                  <Layers size={14} /> {runningScenarios ? "Comparing…" : "Compare scenarios"}
                </button>
                <button
                  type="button"
                  className="primary-button"
                  onClick={() => void handleOptimize()}
                  disabled={running || (selectedCreatorIds.length === 0 && effectiveBundles.length === 0)}
                >
                  <Sparkles size={14} /> {running ? "Optimizing…" : "Optimize budget"}
                </button>
              </div>
            </div>

            <div className="form-grid-3 sw-mt-4">
              <label className="form-field">
                Goal
                <select value={objective} onChange={(e) => setObjective(e.target.value as OptimizationObjective)}>
                  {OBJECTIVES.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              </label>
              <label className="form-field">
                Total budget (USD)
                <input type="number" min="1" step="100" value={budgetOverride} onChange={(e) => setBudgetOverride(e.target.value)} />
              </label>
              <div className="form-field" style={{ justifyContent: "flex-end" }}>
                <Link className="secondary-button" href="/ai-studio/influencer-intel">
                  Adjust creator shortlist ({selectedCreatorIds.length || "all"}) <ArrowRight size={14} />
                </Link>
              </div>
            </div>

            <div className="sw-mt-4">
              <button
                type="button"
                className="sw-disclosure-btn"
                onClick={() => setShowConstraints((v) => !v)}
                aria-expanded={showConstraints}
              >
                <ChevronDown size={14} className={showConstraints ? "sw-rotated" : ""} />
                Advanced constraints
              </button>

              {showConstraints && (
                <div className="sw-inline-panel sw-mt-3">
                  <div className="form-grid-3">
                    <label className="form-field">
                      Min creators
                      <input type="number" min="1" value={minCreators} onChange={(e) => setMinCreators(e.target.value)} />
                    </label>
                    <label className="form-field">
                      Max creators
                      <input type="number" min="1" value={maxCreators} onChange={(e) => setMaxCreators(e.target.value)} />
                    </label>
                    <label className="form-field">
                      Max risk score (0–1)
                      <input type="number" min="0" max="1" step="0.05" value={maxRiskScore} onChange={(e) => setMaxRiskScore(e.target.value)} />
                    </label>
                    <label className="form-field">
                      Max risk level
                      <select value={maxRiskLevel} onChange={(e) => setMaxRiskLevel(e.target.value as RiskLevel | "")}>
                        <option value="">Any level</option>
                        <option value="LOW">LOW</option>
                        <option value="MEDIUM">MEDIUM</option>
                        <option value="HIGH">HIGH</option>
                      </select>
                    </label>
                    <label className="form-field">
                      Max share per creator (0–1)
                      <input type="number" min="0.05" max="1" step="0.05" value={maxShare} onChange={(e) => setMaxShare(e.target.value)} />
                    </label>
                    <div className="form-field" style={{ justifyContent: "flex-end" }}>
                      <label className="checkbox-row">
                        <input type="checkbox" checked={excludeSpike} onChange={(e) => setExcludeSpike(e.target.checked)} />
                        Exclude spike flags
                      </label>
                    </div>
                  </div>
                  <div className="sw-mt-3">
                    <span className="table-muted">Allowed platforms (none selected = any)</span>
                    <div className="chip-row sw-mt-2">
                      {PLATFORMS.map((p) => (
                        <label key={p} className={`chip checkbox-row${allowedPlatforms.includes(p) ? " sw-chip-active" : ""}`}>
                          <input type="checkbox" checked={allowedPlatforms.includes(p)} onChange={() => togglePlatform(p)} />
                          {p}
                        </label>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </section>

          <div ref={resultsRef} className="notification-anchor section-stack">
            {errorMsg && (
              <div className="section-stack">
                <ErrorState
                  title={infeasibleDetails.length > 0 ? "No feasible allocation" : "Optimization failed"}
                  message={errorMsg}
                />
                {infeasibleDetails.length > 0 && (
                  <section className="panel">
                    <h3 className="sw-subheading" style={{ marginTop: 0 }}>Constraint issues</h3>
                    <ul className="list-clean">
                      {infeasibleDetails.map((msg, i) => (
                        <li key={i}>
                          <AlertTriangle size={13} className="sw-inline-icon" />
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
                    Solver status <strong>{plan.solver_status}</strong> — allocated{" "}
                    <strong>{formatUsd(plan.summary.total_spending_usd)}</strong> across{" "}
                    <strong>{plan.summary.selected_creator_count} creator(s)</strong> ({utilizationPct.toFixed(1)}% of budget).
                  </div>
                  <ProvenanceTag isSynthetic={plan.is_synthetic} isPreliminary dataSource={plan.data_source} />
                </div>

                <div className="stats-grid">
                  <StatCard title="Allocated spend" value={formatUsd(plan.summary.total_spending_usd)} change={`${utilizationPct.toFixed(1)}%`} note="budget used" icon={Sparkles} tone="mint" />
                  <StatCard title="Remaining budget" value={formatUsd(plan.summary.remaining_budget_usd)} change="buffer" note="unallocated" icon={Layers} tone="indigo" />
                  <StatCard title="Exp. impressions" value={formatCompact(plan.summary.expected_impressions)} change={`${plan.summary.selected_creator_count} creators`} note="predicted (prelim.)" icon={Sparkles} tone="blue" />
                  <StatCard title="Exp. engagements" value={formatCompact(plan.summary.expected_engagements)} change={formatPercent(plan.summary.expected_engagement_rate)} note="predicted ER" icon={CheckCircle2} tone="purple" />
                </div>

                <ChartCard title="Allocation breakdown" description="Selected creators and estimated share of budget (predicted, preliminary)">
                  <div className="progress-track sw-mb-4" style={{ height: 8 }}>
                    <i style={{ width: `${utilizationPct}%` }} />
                  </div>
                  <div className="data-table-scroll">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Creator</th>
                          <th>Platform</th>
                          <th>Allocated</th>
                          <th>Share</th>
                          <th>Exp. impr.</th>
                          <th>Pred ER</th>
                        </tr>
                      </thead>
                      <tbody>
                        {plan.allocation_breakdown.map((item) => (
                          <tr key={item.creator_id}>
                            <td><strong>{item.creator_id}</strong></td>
                            <td>{String(item.profile.platform ?? "—")}</td>
                            <td><strong>{formatUsd(item.allocated_budget_usd)}</strong></td>
                            <td>{item.budget_allocation_percentage.toFixed(1)}%</td>
                            <td>{formatCompact(item.predicted_impressions)}</td>
                            <td>{formatPercent(item.predicted_engagement_rate)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="sw-mt-4">
                    <Link className="secondary-button btn-sm" href="/ai-studio/trend-scout">
                      View recommendations in Trend Scout <ArrowRight size={13} />
                    </Link>
                  </div>
                </ChartCard>
              </>
            )}

            {scenarioSet && (
              <section className="panel">
                <div className="card-heading">
                  <div>
                    <h2>Scenario comparison ({scenarioSet.scenarios.length})</h2>
                    <p>Alternative allocations generated by OR-Tools under varied constraints.</p>
                  </div>
                </div>
                {scenarioSet.scenarios.length === 0 ? (
                  <EmptyState title="No scenarios returned" description="Adjust constraints and try again." />
                ) : (
                  <div className="data-table-scroll sw-mt-3">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Scenario</th>
                          <th>Solver</th>
                          <th>Creators</th>
                          <th>Spend</th>
                          <th>Exp. eng. (pred.)</th>
                          <th>Pred ER</th>
                        </tr>
                      </thead>
                      <tbody>
                        {scenarioSet.scenarios.map((s, idx) => (
                          <tr key={`${s.scenario_name}-${idx}`}>
                            <td><strong>{s.scenario_name}</strong></td>
                            <td>{s.solver_status}</td>
                            <td>{s.summary.selected_creator_count}</td>
                            <td>{formatUsd(s.summary.total_spending_usd)}</td>
                            <td>{formatCompact(s.summary.expected_engagements)}</td>
                            <td>{formatPercent(s.summary.expected_engagement_rate)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {comparisonError && (
                  <div className="sw-mt-3">
                    <ErrorState title="Could not compare scenarios" message={comparisonError} />
                  </div>
                )}
                {comparison && comparison.objective_rankings.length > 0 && (
                  <div className="chip-row sw-mt-3">
                    {comparison.objective_rankings.map((rank) => (
                      <span key={rank.objective} className="chip">
                        <strong>{rank.metric.replaceAll("_", " ")}:</strong>{" "}
                        {rank.strongest_scenario_names.length > 0 ? rank.strongest_scenario_names.join(", ") : "none"}
                      </span>
                    ))}
                  </div>
                )}
              </section>
            )}
          </div>
        </>
      )}
    </div>
  );
}

