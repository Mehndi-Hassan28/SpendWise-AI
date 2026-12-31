"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AIOrbFallback } from "@/components/agents/ai-orb-fallback";
import { LazyAIOrb } from "@/components/agents/ai-orb-lazy";
import type { AgentId } from "@/components/agents/types";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import {
  analyzeCampaignWithAgent,
  explainCampaignWithAgent,
  getCreator,
  getErrorMessage,
  listCampaignParticipations,
  listCampaigns,
  listCreators,
  listProfileSnapshots,
  type Campaign,
  type CampaignAnalysisState,
  type CampaignExplanationResponse,
  type CreatorDetail,
  type MetricSnapshot,
  type OptimizationObjective,
} from "@/lib/api";
import {
  buildCreatorPredictionInput,
  buildOptimizationCandidate,
  campaignDurationDays,
  formatCompact,
  formatPercent,
  formatUsd,
  toNumber,
} from "@/lib/workbench-utils";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { ProvenanceTag } from "@/components/workbench/provenance-tag";

interface CreatorBundle {
  creator: CreatorDetail;
  snapshotByProfile: Record<string, MetricSnapshot | null>;
}

const PIPELINE_ORDER = [
  { key: "validate_campaign_input", label: "Validate Inputs" },
  { key: "predict_campaign", label: "M3.4 Predict" },
  { key: "assess_campaign_risk", label: "M3.5 Risk" },
  { key: "optimize_budget", label: "M4.3 Optimize" },
  { key: "generate_recommendation", label: "M5 Recommend" },
];

const STATUS_INDEX: Record<CampaignAnalysisState["status"], number> = {
  pending: -1,
  validated: 0,
  predicted: 1,
  risk_assessed: 2,
  optimized: 3,
  completed: 4,
  failed: -2,
};

export function AgentWorkspacePreview({ initialAgent = "trend-scout" }: { initialAgent?: AgentId; showAgentTabs?: boolean }) {
  const searchParams = useSearchParams();
  const initialCampaignId = searchParams.get("campaign_id") ?? "";

  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [totalCampaigns, setTotalCampaigns] = useState(0);
  const [bundles, setBundles] = useState<CreatorBundle[]>([]);
  const [totalCreators, setTotalCreators] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [selectedCampaignId, setSelectedCampaignId] = useState(initialCampaignId);
  const [selectedCreatorIds, setSelectedCreatorIds] = useState<string[]>([]);
  const [objective, setObjective] = useState<OptimizationObjective>("maximize_expected_engagements");
  const [budgetOverride, setBudgetOverride] = useState("15000");
  const [riskCeiling, setRiskCeiling] = useState("0.35");

  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [result, setResult] = useState<CampaignAnalysisState | null>(null);

  const [explaining, setExplaining] = useState(false);
  const [explainError, setExplainError] = useState<string | null>(null);
  const [explainResult, setExplainResult] = useState<CampaignExplanationResponse | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const [campRes, creatorRes] = await Promise.all([
        listCampaigns({ limit: 100, sort_by: "start_date", sort_order: "desc" }),
        listCreators({ is_active: true, limit: 30, sort_by: "display_name", sort_order: "asc" }),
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
        creatorRes.items.slice(0, 20).map(async (c) => {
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

      if (activeCampId) {
        const parts = await listCampaignParticipations(activeCampId, { limit: 50 });
        if (parts.items.length > 0) {
          setSelectedCreatorIds(parts.items.map((p) => p.creator_id));
        } else {
          setSelectedCreatorIds(loaded.map((b) => b.creator.id));
        }
      } else {
        setSelectedCreatorIds(loaded.map((b) => b.creator.id));
      }
    } catch (err) {
      setLoadError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [selectedCampaignId]);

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
      setBudgetOverride(String(toNumber(selectedCampaign.budget_usd)));
      setRiskCeiling(String(toNumber(selectedCampaign.risk_ceiling)));
    }
  }, [selectedCampaign]);

  async function runWorkflow() {
    setRunError(null);
    setExplainError(null);
    setExplainResult(null);
    setResult(null);
    const chosen = bundles.filter((b) => selectedCreatorIds.includes(b.creator.id));
    const predCreators = [];
    const optCandidates = [];
    for (const b of chosen) {
      const profile = b.creator.profiles.find((p) => p.is_active) ?? b.creator.profiles[0];
      if (!profile) continue;
      const snap = b.snapshotByProfile[profile.id] ?? null;
      predCreators.push(buildCreatorPredictionInput(b.creator, profile, snap, selectedCampaign));
      optCandidates.push(buildOptimizationCandidate(b.creator, profile, snap));
    }
    if (predCreators.length === 0) {
      setRunError("Select at least one creator with a platform profile.");
      return;
    }

    const budgetText = budgetOverride.trim();
    const totalBudget = budgetText === "" ? Number.NaN : Number.parseFloat(budgetText);
    if (!Number.isFinite(totalBudget) || totalBudget <= 0) {
      setRunError("Enter a positive finite campaign budget (USD).");
      return;
    }

    const riskText = riskCeiling.trim();
    const riskCap = riskText === "" ? Number.NaN : Number.parseFloat(riskText);
    if (!Number.isFinite(riskCap) || riskCap < 0 || riskCap > 1) {
      setRunError("Enter a valid risk ceiling between 0 and 1 (inclusive).");
      return;
    }

    const anySynthetic =
      (selectedCampaign?.is_synthetic ?? false) || optCandidates.some((c) => c.is_synthetic);
    const dataSource = anySynthetic ? "synthetic" : "manual";

    setRunning(true);
    try {
      const state = await analyzeCampaignWithAgent({
        prediction_request: {
          campaign: {
            campaign_id: selectedCampaign?.external_key ?? "agent-analysis",
            budget_usd: totalBudget,
            risk_ceiling: riskCap,
            duration_days: selectedCampaign ? campaignDurationDays(selectedCampaign) : 30,
            start_date: selectedCampaign?.start_date ?? null,
            end_date: selectedCampaign?.end_date ?? null,
            objective: selectedCampaign?.objective ?? "conversions",
            target_category: selectedCampaign?.target_category ?? null,
            target_region: selectedCampaign?.target_region ?? null,
            target_platform: selectedCampaign?.target_platform ?? null,
            currency: "USD",
            total_estimated_creator_fees_usd: predCreators.reduce(
              (s, c) => s + (c.agreed_fee_usd ?? 0),
              0,
            ),
          },
          creators: predCreators,
        },
        optimization_problem: {
          campaign_id: selectedCampaign?.external_key ?? "agent-analysis",
          campaign_objective: selectedCampaign?.objective ?? "conversions",
          target_region: selectedCampaign?.target_region ?? "US",
          optimization_objective: objective,
          constraints: {
            total_budget_usd: totalBudget,
            currency: "USD",
            min_creators: 1,
            max_risk_score: riskCap,
            require_active: true,
          },
          candidates: optCandidates,
          is_synthetic: anySynthetic,
          data_source: dataSource,
        },
        is_synthetic: anySynthetic,
        data_source: dataSource,
      });
      setResult(state);
    } catch (err) {
      setRunError(getErrorMessage(err));
    } finally {
      setRunning(false);
    }
  }

  async function runDecoupledExplain() {
    if (!result?.allocation_plan) return;
    setExplainError(null);
    setExplaining(true);
    try {
      const response = await explainCampaignWithAgent({
        allocation_plan: result.allocation_plan,
        campaign_prediction: result.campaign_prediction,
        risk_assessment: result.risk_assessment,
        total_budget_usd: result.request.optimization_problem.constraints.total_budget_usd,
        is_synthetic: result.allocation_plan.is_synthetic,
        data_source: result.allocation_plan.data_source,
      });
      setExplainResult(response);
    } catch (err) {
      setExplainResult(null);
      setExplainError(getErrorMessage(err));
    } finally {
      setExplaining(false);
    }
  }

  function toggleCreator(id: string) {
    setSelectedCreatorIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }

  const completedIdx = result ? STATUS_INDEX[result.status] : -1;
  const activeRecommendation = explainResult?.recommendation ?? result?.recommendation ?? null;
  const activeNodeTimings = explainResult?.node_timings?.length
    ? explainResult.node_timings
    : result?.node_timings ?? [];
  const workflowWarnings = Array.from(
    new Set([...(result?.warnings ?? []), ...(explainResult?.warnings ?? [])]),
  );

  return (
    <div className="section-stack">
      <div className="banner-info agent-analysis-banner">
        <Bot size={16} aria-hidden="true" />
        <div className="agent-analysis-copy">
          <strong>Connected to live LangGraph workflow (POST /api/v1/agents/analyze).</strong>{" "}
          Executes M4.1 validation, M3.4 prediction, M3.5 risk assessment, M4.3 OR-Tools optimization, and deterministic allow-listed explanation grounding (no paid LLM key required).
        </div>
        <div className="agent-orb-wrap" role="img" aria-label={`${initialAgent.replaceAll("-", " ")} agent visual`}>
          <AIOrbFallback />
          <LazyAIOrb agentId={initialAgent} />
          <span className="agent-shell-icon"><Bot size={17} /></span>
        </div>
      </div>

      {loadError && <ErrorState title="Could not load inputs" message={loadError} onRetry={() => void loadData()} />}

      {loading ? (
        <LoadingState label="Loading campaigns and creators" rows={4} />
      ) : (
        <>
          <section className="panel">
            <div className="card-heading">
              <div>
                <h2>Run Campaign Analysis Agent</h2>
                <p>Select a campaign and creator pool to execute the end-to-end LangGraph state graph.</p>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button type="button" className="secondary-button" onClick={() => void loadData()}>
                  <RefreshCw size={14} /> Refresh
                </button>
                <button
                  type="button"
                  className="primary-button"
                  onClick={() => void runWorkflow()}
                  disabled={running || bundles.length === 0}
                >
                  <Sparkles size={15} /> {running ? "Running Agent…" : "Run LangGraph Analysis"}
                </button>
              </div>
            </div>

            <div className="form-grid-3" style={{ marginTop: 14 }}>
              <label className="form-field">
                Campaign
                <select value={selectedCampaignId} onChange={(e) => setSelectedCampaignId(e.target.value)}>
                  <option value="">Custom analysis</option>
                  {campaigns.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({formatUsd(c.budget_usd)})
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                Budget (USD)
                <input type="number" min="1" step="100" value={budgetOverride} onChange={(e) => setBudgetOverride(e.target.value)} />
              </label>
              <label className="form-field">
                Risk Ceiling (0–1)
                <input type="number" min="0" max="1" step="0.05" value={riskCeiling} onChange={(e) => setRiskCeiling(e.target.value)} />
              </label>
              <label className="form-field">
                Objective
                <select value={objective} onChange={(e) => setObjective(e.target.value as OptimizationObjective)}>
                  <option value="maximize_expected_engagements">Maximize expected engagements</option>
                  <option value="maximize_expected_impressions">Maximize expected impressions</option>
                  <option value="maximize_engagement_rate">Maximize engagement rate</option>
                </select>
              </label>
            </div>

            <div style={{ marginTop: 12 }}>
              <span className="table-muted">
                Candidate creators ({selectedCreatorIds.length} selected · showing {bundles.length} of {totalCreators} active):
              </span>
              {(bundles.length < totalCreators || campaigns.length < totalCampaigns) && (
                <div className="banner-info" style={{ marginTop: 8, marginBottom: 4 }}>
                  <AlertTriangle size={14} aria-hidden="true" />
                  <span>
                    Loaded {campaigns.length}/{totalCampaigns} campaigns and the first {bundles.length}/{totalCreators} active creators. Narrow or manage your catalog in Creator Discovery to inspect all records.
                  </span>
                </div>
              )}
              <div className="chip-row" style={{ marginTop: 6 }}>
                {bundles.map((b) => (
                  <label
                    key={b.creator.id}
                    className="chip checkbox-row"
                    style={{
                      borderColor: selectedCreatorIds.includes(b.creator.id) ? "var(--teal)" : undefined,
                      background: selectedCreatorIds.includes(b.creator.id) ? "var(--teal-soft)" : undefined,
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

          {runError && <ErrorState title="Agent execution failed" message={runError} />}

          {result && (
            <>
              <section className="panel">
                <div className="card-heading" style={{ marginBottom: 12 }}>
                  <div>
                    <h2>Workflow Execution Trace</h2>
                    <p>Final state: <strong>{result.status}</strong></p>
                  </div>
                  <ProvenanceTag
                    isSynthetic={result.recommendation?.is_synthetic ?? result.request.is_synthetic}
                    isPreliminary={result.recommendation?.is_preliminary ?? true}
                    dataSource={result.recommendation?.data_source ?? result.request.data_source}
                  />
                </div>

                <div className="pipeline-steps">
                  {PIPELINE_ORDER.map((step, i) => {
                    const done = result.status === "completed" || (completedIdx >= i);
                    const failedHere =
                      result.status === "failed" &&
                      ((i === 0 && !result.campaign_prediction) ||
                        (i === 1 && result.campaign_prediction === null) ||
                        (i === 2 && result.campaign_prediction !== null && result.risk_assessment === null) ||
                        (i === 3 && result.risk_assessment !== null && (!result.allocation_plan || !result.allocation_plan.feasible)));
                    return (
                      <div key={step.key} className={`pipeline-step ${failedHere ? "fail" : done ? "done" : ""}`}>
                        <small>Step {i + 1}</small>
                        <strong>{step.label}</strong>
                      </div>
                    );
                  })}
                </div>

                {result.errors.length > 0 && (
                  <div style={{ marginTop: 12 }}>
                    <ErrorState title="Workflow stopped with errors" message={result.errors.join(" • ")} />
                  </div>
                )}

                {workflowWarnings.length > 0 && (
                  <div className="banner-warning" style={{ marginTop: 12 }}>
                    <AlertTriangle size={15} aria-hidden="true" />
                    <div>
                      <strong>Workflow warnings:</strong> {workflowWarnings.join(" • ")}
                    </div>
                  </div>
                )}

                {activeNodeTimings.length > 0 && (
                  <div style={{ marginTop: 12 }}>
                    <h3 style={{ margin: "0 0 6px", fontSize: 12.5 }}>
                      Node Execution Timings {explainResult?.node_timings?.length ? "(from M5-B re-explain)" : ""}
                    </h3>
                    <div className="data-table-scroll">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Node</th>
                            <th>Status</th>
                            <th>Duration (ms)</th>
                            <th>Error Category</th>
                          </tr>
                        </thead>
                        <tbody>
                          {activeNodeTimings.map((timing, idx) => (
                            <tr key={`${timing.node}-${idx}`}>
                              <td><strong>{timing.node}</strong></td>
                              <td>{timing.status}</td>
                              <td>{timing.duration_ms.toFixed(2)} ms</td>
                              <td>{timing.error_category ?? "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </section>

              {activeRecommendation && (
                <div className="split-grid">
                  <section className="panel">
                    <div className="card-heading">
                      <div>
                        <h2>
                          <Sparkles size={15} style={{ display: "inline", marginRight: 6, color: "var(--teal)" }} />
                          Grounded Recommendations
                        </h2>
                        <p>Adapter: {activeRecommendation.adapter_name} · {activeRecommendation.provenance_label}</p>
                      </div>
                      {result.allocation_plan && (
                        <button
                          type="button"
                          className="secondary-button btn-sm"
                          onClick={() => void runDecoupledExplain()}
                          disabled={explaining}
                        >
                          <RefreshCw size={13} /> {explaining ? "Re-explaining…" : "Re-explain (M5-B)"}
                        </button>
                      )}
                    </div>

                    {activeRecommendation.adapter_warning && (
                      <div style={{ marginTop: 12 }}>
                        <ErrorState title="Adapter fallback warning" message={activeRecommendation.adapter_warning} />
                      </div>
                    )}

                    {explainError && (
                      <div style={{ marginTop: 12 }}>
                        <ErrorState
                          title="Decoupled explanation failed"
                          message={explainError}
                          onRetry={() => void runDecoupledExplain()}
                        />
                      </div>
                    )}

                    {explainResult?.status === "failed" && explainResult.errors.length > 0 && (
                      <div style={{ marginTop: 12 }}>
                        <ErrorState
                          title="POST /agents/explain stopped with errors"
                          message={explainResult.errors.join(" • ")}
                          onRetry={() => void runDecoupledExplain()}
                        />
                      </div>
                    )}

                    {explainResult && explainResult.status === "completed" && (
                      <div className="banner-info" style={{ marginTop: 12 }}>
                        <ShieldCheck size={16} />
                        <span>
                          <strong>POST /agents/explain:</strong> status <strong>{explainResult.status}</strong>
                          {explainResult.recommendation
                            ? ` · adapter ${explainResult.recommendation.adapter_name} · ${explainResult.recommendation.evidence_ledger?.entries.length ?? 0} ledger entries`
                            : ""}
                          {explainResult.node_timings[0]
                            ? ` (${explainResult.node_timings[0].duration_ms.toFixed(2)} ms)`
                            : ""}
                        </span>
                      </div>
                    )}

                    <div className="banner-success" style={{ marginTop: 12 }}>
                      <CheckCircle2 size={16} />
                      <span>
                        {activeRecommendation.budget_explanation ??
                          `Allocated ${formatUsd(activeRecommendation.total_allocated_budget_usd)}, remaining ${formatUsd(activeRecommendation.remaining_budget_usd)}.`}
                      </span>
                    </div>

                    <h3 style={{ margin: "12px 0 6px", fontSize: 12.5 }}>Key Findings</h3>
                    <ul className="list-clean">
                      {activeRecommendation.key_points.map((pt, i) => (
                        <li key={i}>{pt}</li>
                      ))}
                    </ul>

                    {activeRecommendation.actionable_suggestions.length > 0 && (
                      <>
                        <h3 style={{ margin: "14px 0 6px", fontSize: 12.5 }}>Actionable Suggestions</h3>
                        <ul className="list-clean">
                          {activeRecommendation.actionable_suggestions.map((sg, i) => (
                            <li key={i}>{sg}</li>
                          ))}
                        </ul>
                      </>
                    )}
                  </section>

                  <div className="section-stack">
                    <section className="panel">
                      <div className="card-heading">
                        <div>
                          <h2>
                            <ShieldCheck size={15} style={{ display: "inline", marginRight: 6, color: "var(--violet)" }} />
                            Risk Explanations &amp; Evidence
                          </h2>
                          <p>Allow-listed fact references from upstream M3/M4 outputs</p>
                        </div>
                      </div>
                      {activeRecommendation.risk_explanations.length === 0 ? (
                        <EmptyState title="No risk explanations" description="Upstream risk output did not include narrative explanations." />
                      ) : (
                        <ul className="list-clean">
                          {activeRecommendation.risk_explanations.map((rx, i) => (
                            <li key={i}>{rx}</li>
                          ))}
                        </ul>
                      )}

                      {activeRecommendation.adapter_explanations.length > 0 && (
                        <>
                          <h3 style={{ margin: "14px 0 6px", fontSize: 12.5 }}>Grounded Adapter Evidence</h3>
                          <ul className="list-clean">
                            {activeRecommendation.adapter_explanations.map((ev) => (
                              <li key={ev.fact_id}>
                                <strong>{ev.fact_id}:</strong> {ev.text}
                              </li>
                            ))}
                          </ul>
                        </>
                      )}
                    </section>

                    {result.allocation_plan && (
                      <section className="panel">
                        <h2>Selected Roster</h2>
                        <div className="data-table-scroll">
                          <table className="data-table">
                            <thead>
                              <tr>
                                <th>Creator</th>
                                <th>Allocated</th>
                                <th>Exp. Impr.</th>
                                <th>Pred ER</th>
                              </tr>
                            </thead>
                            <tbody>
                              {result.allocation_plan.allocation_breakdown.map((item) => (
                                <tr key={item.creator_id}>
                                  <td><strong>{item.creator_id}</strong></td>
                                  <td>{formatUsd(item.allocated_budget_usd)}</td>
                                  <td>{formatCompact(item.predicted_impressions)}</td>
                                  <td>{formatPercent(item.predicted_engagement_rate)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </section>
                    )}

                    {activeRecommendation.evidence_ledger && activeRecommendation.evidence_ledger.entries.length > 0 && (
                      <section className="panel">
                        <div className="card-heading">
                          <div>
                            <h2>Evidence Ledger ({activeRecommendation.evidence_ledger.entries.length})</h2>
                            <p>{activeRecommendation.evidence_ledger.provenance_label}</p>
                          </div>
                          <ProvenanceTag
                            isSynthetic={activeRecommendation.evidence_ledger.is_synthetic}
                            isPreliminary={activeRecommendation.evidence_ledger.is_preliminary}
                            dataSource={activeRecommendation.evidence_ledger.data_source}
                          />
                        </div>
                        <div className="data-table-scroll">
                          <table className="data-table">
                            <thead>
                              <tr>
                                <th>Fact ID</th>
                                <th>Source</th>
                                <th>Category</th>
                                <th>Entity</th>
                                <th>Flags</th>
                              </tr>
                            </thead>
                            <tbody>
                              {activeRecommendation.evidence_ledger.entries.slice(0, 40).map((entry) => (
                                <tr key={entry.fact_id}>
                                  <td><strong>{entry.fact_id}</strong></td>
                                  <td>{entry.source}</td>
                                  <td>{entry.category}</td>
                                  <td>{entry.entity_id ?? "—"}</td>
                                  <td>{entry.mandatory ? "mandatory" : "optional"}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                        {activeRecommendation.evidence_ledger.entries.length > 40 && (
                          <p className="table-muted" style={{ marginTop: 8 }}>
                            Showing first 40 of {activeRecommendation.evidence_ledger.entries.length} ledger entries.
                          </p>
                        )}
                      </section>
                    )}

                    {activeRecommendation.caveats.length > 0 && (
                      <section className="panel">
                        <h2>
                          <AlertTriangle size={14} style={{ display: "inline", marginRight: 6, color: "var(--amber)" }} />
                          Caveats &amp; Limitations
                        </h2>
                        <ul className="list-clean">
                          {activeRecommendation.caveats.map((c, i) => (
                            <li key={i}>{c}</li>
                          ))}
                        </ul>
                      </section>
                    )}
                  </div>
                </div>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
