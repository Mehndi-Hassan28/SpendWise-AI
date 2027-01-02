"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { ArrowRight, BarChart3, ChevronDown, Info, ShieldCheck, Sparkles } from "lucide-react";
import {
  assessCampaignRisk,
  getErrorMessage,
  getEvaluationSummary,
  listCampaignParticipations,
  listCampaignResults,
  predictCampaign,
  type CampaignParticipation,
  type CampaignPredictionRequest,
  type CampaignPredictionResponse,
  type CampaignResult,
  type CampaignRiskResponse,
  type ModelEvaluationSummary,
  type RiskLevel,
} from "@/lib/api";
import {
  buildCreatorPredictionInput,
  campaignDurationDays,
  formatCompact,
  formatCount,
  formatDateShort,
  formatPercent,
  formatUsd,
  toNumber,
} from "@/lib/workbench-utils";
import { useWorkflow } from "@/components/workflow/workflow-context";
import { ChartCard } from "@/components/ui/chart-card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { StatCard } from "@/components/ui/stat-card";
import { ProvenanceTag } from "@/components/workbench/provenance-tag";
import {
  hasPlatformProfile,
  resolveWorkflowCreatorSelection,
} from "@/lib/workflow-creator-selection";

function formatFactorLabel(key: string): string {
  const labels: Record<string, string> = {
    creator_concentration_risk: "Creator Concentration Risk",
    budget_overrun_risk: "Budget Overrun Risk",
    data_sufficiency_risk: "Data Sufficiency Risk",
    low_engagement_risk: "Low Engagement Risk",
  };
  return labels[key] ?? key.replaceAll("_", " ");
}

function formatAuditText(text: string): string {
  return text
    .replaceAll("creator_concentration_risk", "Creator Concentration Risk")
    .replaceAll("expected_impressions_share", "expected impressions share")
    .replaceAll(">=", "≥");
}

function riskTone(level: RiskLevel): string {
  if (level === "LOW") return "risk-low";
  if (level === "MEDIUM") return "risk-medium";
  return "risk-high";
}

function riskBadgeClass(level: RiskLevel): string {
  if (level === "LOW") return "status-active";
  if (level === "MEDIUM") return "status-paused";
  return "status-at-risk";
}

export function CampaignAuditorView() {
  const {
    activeCampaign,
    activeCampaignId,
    creatorBundles,
    selectedCreatorIds,
    ensureCreatorBundles,
    loadingData,
    dataError,
    refreshSharedData,
  } = useWorkflow();

  const [participations, setParticipations] = useState<CampaignParticipation[]>([]);
  const [results, setResults] = useState<CampaignResult[]>([]);
  const [loadingObserved, setLoadingObserved] = useState(false);
  const [observedError, setObservedError] = useState<string | null>(null);
  const observedRequestRef = useRef(0);

  const [evalSummary, setEvalSummary] = useState<ModelEvaluationSummary | null>(null);
  const [evalLoading, setEvalLoading] = useState(true);
  const [evalError, setEvalError] = useState<string | null>(null);
  const [showModelStats, setShowModelStats] = useState(false);

  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [prediction, setPrediction] = useState<CampaignPredictionResponse | null>(null);
  const [risk, setRisk] = useState<CampaignRiskResponse | null>(null);

  const auditRef = useRef<HTMLDivElement | null>(null);
  const [scrollSeq, setScrollSeq] = useState(0);

  useEffect(() => {
    if (scrollSeq === 0 || !auditRef.current) return;
    auditRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [scrollSeq]);

  const loadObserved = useCallback(async (campaignId: string) => {
    const requestId = ++observedRequestRef.current;
    if (!campaignId) {
      setParticipations([]);
      setResults([]);
      setObservedError(null);
      setLoadingObserved(false);
      return;
    }
    setLoadingObserved(true);
    setObservedError(null);
    setPrediction(null);
    setRisk(null);
    try {
      const [partRes, resRes] = await Promise.all([
        listCampaignParticipations(campaignId, { limit: 100 }),
        listCampaignResults(campaignId, { limit: 100, sort_by: "measured_at", sort_order: "asc" }),
      ]);
      if (requestId !== observedRequestRef.current) return;
      setParticipations(partRes.items);
      setResults(resRes.items);
    } catch (err) {
      if (requestId === observedRequestRef.current) {
        setObservedError(getErrorMessage(err));
      }
    } finally {
      if (requestId === observedRequestRef.current) {
        setLoadingObserved(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadObserved(activeCampaignId);
    return () => {
      observedRequestRef.current += 1;
    };
  }, [activeCampaignId, loadObserved]);

  const loadEvaluation = useCallback(async () => {
    setEvalLoading(true);
    setEvalError(null);
    try {
      const summary = await getEvaluationSummary();
      setEvalSummary(summary);
    } catch (err) {
      setEvalSummary(null);
      setEvalError(getErrorMessage(err));
    } finally {
      setEvalLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadEvaluation();
  }, [loadEvaluation]);

  const creatorNameMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const b of creatorBundles) map.set(b.creator.id, b.creator.display_name);
    return map;
  }, [creatorBundles]);

  const observedTotals = useMemo(() => {
    const committedSpend = participations.reduce((sum, p) => sum + toNumber(p.agreed_fee_usd), 0);
    const impressions = results.reduce((sum, r) => sum + r.impressions, 0);
    const engagements = results.reduce((sum, r) => sum + r.engagements, 0);
    const clicks = results.reduce((sum, r) => sum + r.clicks, 0);
    const conversions = results.reduce((sum, r) => sum + r.conversions, 0);
    const revenue = results.reduce((sum, r) => sum + toNumber(r.attributed_revenue_usd), 0);
    const er = impressions > 0 ? engagements / impressions : null;
    return { committedSpend, impressions, engagements, clicks, conversions, revenue, er };
  }, [participations, results]);

  const creatorRows = useMemo(() => {
    const resByPart = new Map<string, { impressions: number; engagements: number; conversions: number; revenue: number; count: number }>();
    for (const r of results) {
      const cur = resByPart.get(r.participation_id) ?? { impressions: 0, engagements: 0, conversions: 0, revenue: 0, count: 0 };
      cur.impressions += r.impressions;
      cur.engagements += r.engagements;
      cur.conversions += r.conversions;
      cur.revenue += toNumber(r.attributed_revenue_usd);
      cur.count += 1;
      resByPart.set(r.participation_id, cur);
    }
    return participations.map((p) => {
      const agg = resByPart.get(p.id) ?? { impressions: 0, engagements: 0, conversions: 0, revenue: 0, count: 0 };
      return {
        participation: p,
        name: creatorNameMap.get(p.creator_id) ?? p.creator_id.slice(0, 8),
        ...agg,
      };
    });
  }, [participations, results, creatorNameMap]);

  async function runAudit() {
    setRunError(null);
    setPrediction(null);
    setRisk(null);

    const candidateIds =
      participations.length > 0
        ? participations.map((p) => p.creator_id)
        : selectedCreatorIds.length > 0
          ? selectedCreatorIds
          : creatorBundles.slice(0, 5).map((b) => b.creator.id);

    let availableBundles = creatorBundles;
    if (candidateIds.length > 0) {
      try {
        availableBundles = await ensureCreatorBundles(candidateIds);
      } catch (err) {
        setRunError(getErrorMessage(err));
        setScrollSeq((n) => n + 1);
        return;
      }
    }
    const selection = resolveWorkflowCreatorSelection(
      availableBundles,
      candidateIds,
      0,
      hasPlatformProfile,
    );
    if (selection.missingIds.length > 0) {
      setRunError(
        `${selection.missingIds.length} campaign creator(s) could not be loaded. Refresh the workspace and try again.`,
      );
      setScrollSeq((n) => n + 1);
      return;
    }
    const chosenBundles = selection.bundles;
    if (chosenBundles.length === 0) {
      setRunError("No matching creator profiles loaded to run forecast and risk audit.");
      setScrollSeq((n) => n + 1);
      return;
    }

    const creatorsInput = chosenBundles
      .map((b) => {
        const profile = b.creator.profiles.find((p) => p.is_active) ?? b.creator.profiles[0];
        if (!profile) return null;
        const part = participations.find((p) => p.creator_id === b.creator.id);
        return buildCreatorPredictionInput(
          b.creator,
          profile,
          b.snapshotByProfile[profile.id] ?? null,
          activeCampaign,
          part?.deliverables_count ?? 1,
          part ? toNumber(part.agreed_fee_usd) : undefined,
        );
      })
      .filter((x): x is NonNullable<typeof x> => x !== null);

    const budget = activeCampaign ? toNumber(activeCampaign.budget_usd) : 15000;
    const riskCeiling = activeCampaign ? toNumber(activeCampaign.risk_ceiling) : 0.35;
    const totalFees = creatorsInput.reduce((s, c) => s + (c.agreed_fee_usd ?? 0), 0);

    const payload: CampaignPredictionRequest = {
      campaign: {
        campaign_id: activeCampaign?.external_key ?? "ad-hoc-audit",
        budget_usd: budget,
        risk_ceiling: riskCeiling,
        duration_days: activeCampaign ? campaignDurationDays(activeCampaign) : 30,
        start_date: activeCampaign?.start_date ?? null,
        end_date: activeCampaign?.end_date ?? null,
        objective: activeCampaign?.objective ?? "conversions",
        target_category: activeCampaign?.target_category ?? null,
        target_region: activeCampaign?.target_region ?? null,
        target_platform: activeCampaign?.target_platform ?? null,
        currency: "USD",
        total_estimated_creator_fees_usd: totalFees,
      },
      creators: creatorsInput,
    };

    setRunning(true);
    try {
      const [predRes, riskRes] = await Promise.all([
        predictCampaign(payload),
        assessCampaignRisk(payload),
      ]);
      setPrediction(predRes);
      setRisk(riskRes);
      setScrollSeq((n) => n + 1);
    } catch (err) {
      setRunError(getErrorMessage(err));
      setScrollSeq((n) => n + 1);
    } finally {
      setRunning(false);
    }
  }

  const gaugeRadius = 52;
  const gaugeCirc = 2 * Math.PI * gaugeRadius;
  const gaugeProgress = risk ? Math.min(1, Math.max(0, risk.overall_risk_score)) : 0;
  const gaugeColor =
    risk?.overall_risk_level === "HIGH"
      ? "#b9584f"
      : risk?.overall_risk_level === "MEDIUM"
        ? "#b48235"
        : "#173D32";

  return (
    <div className="section-stack">
      {dataError && (
        <ErrorState title="Could not load workspace data" message={dataError} onRetry={() => void refreshSharedData()} />
      )}
      {observedError && <ErrorState title="Could not load observed campaign results" message={observedError} />}

      {loadingData && creatorBundles.length === 0 ? (
        <LoadingState label="Loading campaign audit workspace" rows={4} />
      ) : (
        <>
          <section className="panel">
            <div className="card-heading">
              <div>
                <h2>
                  {activeCampaign ? `Observed performance: ${activeCampaign.name}` : "Campaign audit"}
                </h2>
                <p>
                  {activeCampaign
                    ? `Actual spend, participations, and recorded results (${formatDateShort(activeCampaign.start_date)} – ${formatDateShort(activeCampaign.end_date)}).`
                    : "Select a campaign in the bar above to audit actual results, or run a risk audit on your selected creators."}
                </p>
              </div>
              <div className="sw-action-group">
                {activeCampaign && (
                  <Link className="secondary-button btn-sm" href={`/campaigns/performance?campaign_id=${activeCampaign.id}`}>
                    Record results
                  </Link>
                )}
                <button type="button" className="primary-button btn-sm" onClick={() => void runAudit()} disabled={running}>
                  <Sparkles size={13} /> {running ? "Auditing…" : "Run risk & forecast audit"}
                </button>
              </div>
            </div>

            {activeCampaign && (
              loadingObserved ? (
                <div className="sw-mt-4"><LoadingState label="Loading recorded results" rows={2} /></div>
              ) : (
                <div className="sw-mt-4 section-stack">
                  <div className="stats-grid">
                    <StatCard
                      title="Committed spend"
                      value={formatUsd(observedTotals.committedSpend)}
                      change={formatUsd(activeCampaign.budget_usd)}
                      note="of campaign budget"
                      icon={BarChart3}
                      tone="indigo"
                    />
                    <StatCard
                      title="Impressions (obs.)"
                      value={formatCompact(observedTotals.impressions)}
                      change={`${results.length} records`}
                      note="observed results"
                      icon={BarChart3}
                      tone="blue"
                    />
                    <StatCard
                      title="Engagements (obs.)"
                      value={formatCompact(observedTotals.engagements)}
                      change={observedTotals.er !== null ? formatPercent(observedTotals.er) : "—"}
                      note="observed ER"
                      icon={Sparkles}
                      tone="mint"
                    />
                    <StatCard
                      title="Revenue (obs.)"
                      value={formatUsd(observedTotals.revenue)}
                      change={`${formatCount(observedTotals.conversions)} conv.`}
                      note="attributed"
                      icon={ShieldCheck}
                      tone="purple"
                    />
                  </div>

                  {creatorRows.length === 0 ? (
                    <EmptyState
                      title="No creators assigned yet"
                      description="Assign creators inside Campaigns to track creator-level spend and results."
                    />
                  ) : (
                    <div className="data-table-scroll">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Creator</th>
                            <th>Fee (obs.)</th>
                            <th>Status</th>
                            <th>Impressions</th>
                            <th>Engagements</th>
                            <th>Conversions</th>
                            <th>Revenue</th>
                          </tr>
                        </thead>
                        <tbody>
                          {creatorRows.map((row) => (
                            <tr key={row.participation.id}>
                              <td>
                                <strong>{row.name}</strong>
                                <div className="table-muted">{row.participation.content_format} · {row.count} result(s)</div>
                              </td>
                              <td>{formatUsd(row.participation.agreed_fee_usd)}</td>
                              <td>{row.participation.status}</td>
                              <td>{row.count > 0 ? formatCompact(row.impressions) : "—"}</td>
                              <td>{row.count > 0 ? formatCompact(row.engagements) : "—"}</td>
                              <td>{row.count > 0 ? formatCount(row.conversions) : "—"}</td>
                              <td>{row.count > 0 ? formatUsd(row.revenue) : "—"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )
            )}
          </section>

          <div ref={auditRef} className="notification-anchor section-stack">
            {runError && <ErrorState title="Audit failed" message={runError} />}

            {prediction && risk && (
              <>
                <div className="sw-neutral-note" role="note">
                  <Info size={16} aria-hidden="true" />
                  <span>
                    <strong>Preliminary forecast &amp; risk assessment.</strong>{" "}
                    ML predictions and risk scores are pre-campaign estimates — compare separately against observed results above.
                  </span>
                </div>

                {activeCampaign && results.length > 0 && (
                  <section className="panel">
                    <div className="card-heading">
                      <div>
                        <h2>Predicted vs. observed comparison</h2>
                        <p>Side-by-side view without mixing observed outcomes into model inputs.</p>
                      </div>
                      <ProvenanceTag isSynthetic={prediction.is_synthetic} isPreliminary />
                    </div>
                    <div className="data-table-scroll sw-mt-3">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Metric</th>
                            <th>Observed (actual)</th>
                            <th>Predicted (prelim.)</th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr>
                            <td><strong>Impressions</strong></td>
                            <td>{formatCompact(observedTotals.impressions)}</td>
                            <td>{formatCompact(prediction.expected_impressions)}</td>
                          </tr>
                          <tr>
                            <td><strong>Engagements</strong></td>
                            <td>{formatCompact(observedTotals.engagements)}</td>
                            <td>
                              {formatCompact(prediction.expected_engagements)}
                              {prediction.expected_engagements_low != null && prediction.expected_engagements_high != null && (
                                <div className="table-muted">
                                  {formatCompact(prediction.expected_engagements_low)}–{formatCompact(prediction.expected_engagements_high)}
                                </div>
                              )}
                            </td>
                          </tr>
                          <tr>
                            <td><strong>Engagement rate</strong></td>
                            <td>{observedTotals.er !== null ? formatPercent(observedTotals.er) : "—"}</td>
                            <td>
                              {formatPercent(prediction.expected_engagement_rate)}
                              {prediction.expected_engagement_rate_low != null && prediction.expected_engagement_rate_high != null && (
                                <div className="table-muted">
                                  {formatPercent(prediction.expected_engagement_rate_low)}–{formatPercent(prediction.expected_engagement_rate_high)}
                                </div>
                              )}
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}

                <div className="split-grid">
                  <ChartCard
                    title="Risk assessment"
                    description={formatAuditText(risk.summary)}
                    action={<ProvenanceTag isSynthetic={risk.is_synthetic} isPreliminary={risk.is_preliminary} />}
                  >
                    <div className="sw-gauge-row">
                      <svg width="132" height="132" viewBox="0 0 132 132" role="img" aria-label="Overall risk gauge">
                        <circle cx="66" cy="66" r={gaugeRadius} fill="none" stroke="#e4e9dc" strokeWidth="11" />
                        <circle
                          cx="66"
                          cy="66"
                          r={gaugeRadius}
                          fill="none"
                          stroke={gaugeColor}
                          strokeWidth="11"
                          strokeLinecap="round"
                          strokeDasharray={gaugeCirc}
                          strokeDashoffset={gaugeCirc * (1 - gaugeProgress)}
                          transform="rotate(-90 66 66)"
                        />
                        <text x="66" y="64" textAnchor="middle" fill="#292F2B" fontSize="22" fontWeight="700">
                          {Math.round(gaugeProgress * 100)}%
                        </text>
                        <text x="66" y="84" textAnchor="middle" fill="#68756c" fontSize="10" fontWeight="600">
                          {risk.overall_risk_level}
                        </text>
                      </svg>
                      <ul className="list-clean sw-flex-1">
                        {Object.entries(risk.risk_factors).map(([key, factor]) => (
                          <li key={key}>
                            <div className="sw-between">
                              <strong>{formatFactorLabel(key)}</strong>
                              <span className={`status-badge ${riskBadgeClass(factor.level)}`}>
                                <i /> {factor.level}
                              </span>
                            </div>
                            <div className={`progress-track ${riskTone(factor.level)}`} style={{ margin: "6px 0" }}>
                              <i style={{ width: `${Math.min(100, Math.max(2, factor.score * 100))}%` }} />
                            </div>
                            <div className="table-muted">{formatAuditText(factor.explanation)}</div>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </ChartCard>

                  <ChartCard title="Creator forecasts (predicted)" description={prediction.uncertainty_note ?? "Preliminary estimates per creator"}>
                    <div className="data-table-scroll">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Creator</th>
                            <th>Pred ER (interval)</th>
                            <th>Exp. impr.</th>
                            <th>Exp. eng.</th>
                            <th>Fee</th>
                          </tr>
                        </thead>
                        <tbody>
                          {prediction.creator_predictions.map((cp, idx) => (
                            <tr key={`${cp.creator_id ?? idx}`}>
                              <td><strong>{cp.creator_id ?? `Creator ${idx + 1}`}</strong></td>
                              <td>
                                {formatPercent(cp.predicted_engagement_rate)}
                                {cp.prediction_interval_low != null && cp.prediction_interval_high != null && (
                                  <div className="table-muted">
                                    {formatPercent(cp.prediction_interval_low)}–{formatPercent(cp.prediction_interval_high)}
                                  </div>
                                )}
                              </td>
                              <td>{formatCompact(cp.expected_impressions)}</td>
                              <td>{formatCompact(cp.expected_engagements)}</td>
                              <td>{formatUsd(cp.fee_usd)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <div className="sw-mt-3">
                      <Link className="primary-button btn-sm" href="/ai-studio/budget-optimization">
                        Optimize budget <ArrowRight size={13} />
                      </Link>
                    </div>
                  </ChartCard>
                </div>
              </>
            )}
          </div>

          <section className="panel">
              <button
                type="button"
                className="sw-disclosure-btn"
                onClick={() => setShowModelStats((v) => !v)}
                aria-expanded={showModelStats}
              >
                <ChevronDown size={14} className={showModelStats ? "sw-rotated" : ""} />
                Model evaluation details
              </button>
              {showModelStats && (
                <div className="section-stack sw-mt-4">
                  {evalLoading ? (
                    <LoadingState label="Loading model evaluation" rows={3} />
                  ) : evalError ? (
                    <ErrorState title="Could not load model evaluation" message={evalError} onRetry={() => void loadEvaluation()} />
                  ) : !evalSummary ? (
                    <EmptyState title="Model evaluation unavailable" description="The API returned no evaluation summary." />
                  ) : (
                    <>
                  <div className="stats-grid" style={{ marginBottom: 0 }}>
                    <StatCard
                      title="Holdout MAE"
                      value={evalSummary.creator_model.holdout?.test_metrics?.mae != null ? `${(evalSummary.creator_model.holdout.test_metrics.mae * 100).toFixed(2)} pts` : "—"}
                      change={evalSummary.creator_model.holdout?.comparison_vs_baseline?.beats_baseline_mae ? "beats baseline" : "baseline ref"}
                      note="temporal holdout"
                      icon={Sparkles}
                      tone="mint"
                    />
                    <StatCard
                      title="Holdout RMSE"
                      value={evalSummary.creator_model.holdout?.test_metrics?.rmse != null ? `${(evalSummary.creator_model.holdout.test_metrics.rmse * 100).toFixed(2)} pts` : "—"}
                      change={evalSummary.creator_model.holdout?.test_metrics?.n_samples != null ? `n=${evalSummary.creator_model.holdout.test_metrics.n_samples}` : "holdout"}
                      note={evalSummary.creator_model.algorithm ?? "selected model"}
                      icon={ShieldCheck}
                      tone="blue"
                    />
                    <StatCard
                      title="Holdout R²"
                      value={evalSummary.creator_model.holdout?.test_metrics?.r2 != null ? evalSummary.creator_model.holdout.test_metrics.r2.toFixed(3) : "—"}
                      change={evalSummary.data_mode}
                      note={evalSummary.is_synthetic ? "synthetic cohort only" : "real-data evaluation"}
                      icon={Sparkles}
                      tone="purple"
                    />
                    <StatCard
                      title="Status"
                      value={evalSummary.is_production_ready ? "Ready" : "Demo / Prelim."}
                      change={evalSummary.is_synthetic ? "Synthetic data" : "Evaluated"}
                      note={evalSummary.creator_model.dataset_version ?? evalSummary.evaluation_version}
                      icon={Info}
                      tone="indigo"
                    />
                  </div>

                  {evalSummary.creator_model.model_comparison?.candidates && (
                    <div className="data-table-scroll">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Candidate Model</th>
                          <th>
                            {evalSummary.creator_model.campaign_group_cv?.n_splits != null
                              ? `${evalSummary.creator_model.campaign_group_cv.n_splits}-fold Group CV RMSE`
                              : "Group CV RMSE"}
                          </th>
                            <th>CV R²</th>
                            <th>Holdout RMSE</th>
                            <th>Holdout R²</th>
                          </tr>
                        </thead>
                        <tbody>
                          {Object.entries(evalSummary.creator_model.model_comparison.candidates).map(([key, cand]) => {
                            const isWinner = evalSummary.creator_model.model_comparison?.winner === key;
                            return (
                              <tr key={key} className={isWinner ? "sw-row-highlight" : undefined}>
                                <td>
                                  <strong>{cand.algorithm}</strong>
                                  {isWinner && <span className="table-muted"> · selected</span>}
                                </td>
                                <td>{cand.campaign_group_cv?.rmse != null ? `${(cand.campaign_group_cv.rmse * 100).toFixed(3)} pts` : "—"}</td>
                                <td>{cand.campaign_group_cv?.r2 != null ? cand.campaign_group_cv.r2.toFixed(3) : "—"}</td>
                                <td>{cand.holdout_test?.rmse != null ? `${(cand.holdout_test.rmse * 100).toFixed(3)} pts` : "—"}</td>
                                <td>{cand.holdout_test?.r2 != null ? cand.holdout_test.r2.toFixed(3) : "—"}</td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {evalSummary.creator_model.split_strategy && (
                    <p className="table-muted" style={{ margin: 0 }}>
                      Validation split: <strong>{evalSummary.creator_model.split_strategy.strategy}</strong> ·{" "}
                      {evalSummary.creator_model.split_strategy.train_campaign_count ?? "—"} train /{" "}
                      {evalSummary.creator_model.split_strategy.test_campaign_count ?? "—"} test campaigns ·{" "}
                      campaign overlap: <strong>{evalSummary.creator_model.split_strategy.campaign_overlap_count ?? "—"}</strong> ·{" "}
                      creator overlap: <strong>{evalSummary.creator_model.split_strategy.creator_overlap_count ?? "—"}</strong>
                      {evalSummary.creator_model.uncertainty?.residual_std_error != null && (
                        <> · RSE: <strong>±{(evalSummary.creator_model.uncertainty.residual_std_error * 1.96 * 100).toFixed(2)} pts</strong></>
                      )}
                      {evalSummary.creator_model.residual_diagnostics?.temporal_holdout?.within_interval_pct != null && (
                        <> ({evalSummary.creator_model.residual_diagnostics.temporal_holdout.within_interval_pct.toFixed(1)}% holdout coverage)</>
                      )}
                    </p>
                  )}

                  {evalSummary.limitations.length > 0 && (
                    <ul className="list-clean">
                      {evalSummary.limitations.map((lim, i) => (
                        <li key={i}>{lim}</li>
                      ))}
                    </ul>
                  )}
                    </>
                  )}
                </div>
              )}
          </section>
        </>
      )}
    </div>
  );
}
