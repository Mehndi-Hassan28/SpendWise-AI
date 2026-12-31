"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AlertTriangle, RefreshCw, ShieldCheck, Sparkles } from "lucide-react";
import {
  assessCampaignRisk,
  getCreator,
  getErrorMessage,
  getEvaluationSummary,
  listCampaignParticipations,
  listCampaigns,
  listCreators,
  listProfileSnapshots,
  predictCampaign,
  type Campaign,
  type CampaignPredictionRequest,
  type CampaignPredictionResponse,
  type CampaignRiskResponse,
  type CreatorDetail,
  type MetricSnapshot,
  type ModelEvaluationSummary,
  type RiskLevel,
} from "@/lib/api";
import {
  buildCreatorPredictionInput,
  campaignDurationDays,
  formatCompact,
  formatPercent,
  formatUsd,
  toNumber,
} from "@/lib/workbench-utils";
import { ChartCard } from "@/components/ui/chart-card";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";
import { StatCard } from "@/components/ui/stat-card";
import { ProvenanceTag } from "@/components/workbench/provenance-tag";

interface CreatorBundle {
  creator: CreatorDetail;
  snapshotByProfile: Record<string, MetricSnapshot | null>;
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

export function RiskAnalysis() {
  const searchParams = useSearchParams();
  const initialCampaignId = searchParams.get("campaign_id") ?? "";
  const initialCreatorsParam = searchParams.get("creators") ?? "";

  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [totalCampaigns, setTotalCampaigns] = useState(0);
  const [bundles, setBundles] = useState<CreatorBundle[]>([]);
  const [totalCreators, setTotalCreators] = useState(0);
  const [evalSummary, setEvalSummary] = useState<ModelEvaluationSummary | null>(null);
  const [evalError, setEvalError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [selectedCampaignId, setSelectedCampaignId] = useState(initialCampaignId);
  const [selectedCreatorIds, setSelectedCreatorIds] = useState<string[]>(
    initialCreatorsParam ? initialCreatorsParam.split(",").filter(Boolean) : [],
  );
  const [budgetOverride, setBudgetOverride] = useState("15000");
  const [riskCeilingOverride, setRiskCeilingOverride] = useState("0.35");

  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [prediction, setPrediction] = useState<CampaignPredictionResponse | null>(null);
  const [risk, setRisk] = useState<CampaignRiskResponse | null>(null);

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

      const loadedBundles = await Promise.all(
        creatorRes.items.slice(0, 20).map(async (c) => {
          const detail = await getCreator(c.id);
          const snapPairs = await Promise.all(
            detail.profiles.map(async (p) => {
              const res = await listProfileSnapshots(p.id, {
                limit: 1,
                sort_by: "captured_at",
                sort_order: "desc",
              });
              return [p.id, res.items[0] ?? null] as const;
            }),
          );
          return { creator: detail, snapshotByProfile: Object.fromEntries(snapPairs) };
        }),
      );
      setBundles(loadedBundles);

      if (activeCampId && !initialCreatorsParam) {
        const parts = await listCampaignParticipations(activeCampId, { limit: 50 });
        if (parts.items.length > 0) {
          setSelectedCreatorIds(parts.items.map((p) => p.creator_id));
        } else {
          setSelectedCreatorIds(loadedBundles.slice(0, 3).map((b) => b.creator.id));
        }
      } else if (selectedCreatorIds.length === 0) {
        setSelectedCreatorIds(loadedBundles.slice(0, 3).map((b) => b.creator.id));
      }

      setEvalError(null);
      try {
        setEvalSummary(await getEvaluationSummary());
      } catch (err) {
        setEvalSummary(null);
        setEvalError(getErrorMessage(err));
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
      setBudgetOverride(String(toNumber(selectedCampaign.budget_usd)));
      setRiskCeilingOverride(String(toNumber(selectedCampaign.risk_ceiling)));
    }
  }, [selectedCampaign]);

  async function runAnalysis() {
    setRunError(null);
    setPrediction(null);
    setRisk(null);
    const chosen = bundles.filter((b) => selectedCreatorIds.includes(b.creator.id));
    if (chosen.length === 0) {
      setRunError("Select at least one creator with an active platform profile.");
      return;
    }

    const creatorsInput = chosen
      .map((b) => {
        const profile = b.creator.profiles.find((p) => p.is_active) ?? b.creator.profiles[0];
        if (!profile) return null;
        return buildCreatorPredictionInput(
          b.creator,
          profile,
          b.snapshotByProfile[profile.id] ?? null,
          selectedCampaign,
        );
      })
      .filter((x): x is NonNullable<typeof x> => x !== null);

    if (creatorsInput.length === 0) {
      setRunError("Selected creators have no platform profiles yet.");
      return;
    }

    const budgetText = budgetOverride.trim();
    const parsedBudget = budgetText === "" ? Number.NaN : Number.parseFloat(budgetText);
    if (!Number.isFinite(parsedBudget) || parsedBudget <= 0) {
      setRunError("Enter a positive finite campaign budget (USD).");
      return;
    }

    const riskText = riskCeilingOverride.trim();
    const parsedRiskCeiling = riskText === "" ? Number.NaN : Number.parseFloat(riskText);
    if (!Number.isFinite(parsedRiskCeiling) || parsedRiskCeiling < 0 || parsedRiskCeiling > 1) {
      setRunError("Enter a valid risk ceiling between 0 and 1 (inclusive).");
      return;
    }

    const totalFees = creatorsInput.reduce((s, c) => s + (c.agreed_fee_usd ?? 0), 0);
    const payload: CampaignPredictionRequest = {
      campaign: {
        campaign_id: selectedCampaign?.external_key ?? "ad-hoc-analysis",
        budget_usd: parsedBudget,
        risk_ceiling: parsedRiskCeiling,
        duration_days: selectedCampaign ? campaignDurationDays(selectedCampaign) : 30,
        start_date: selectedCampaign?.start_date ?? null,
        end_date: selectedCampaign?.end_date ?? null,
        objective: selectedCampaign?.objective ?? "conversions",
        target_category: selectedCampaign?.target_category ?? null,
        target_region: selectedCampaign?.target_region ?? null,
        target_platform: selectedCampaign?.target_platform ?? null,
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
    } catch (err) {
      setRunError(getErrorMessage(err));
    } finally {
      setRunning(false);
    }
  }

  function toggleCreator(id: string) {
    setSelectedCreatorIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }

  const gaugeRadius = 56;
  const gaugeCirc = 2 * Math.PI * gaugeRadius;
  const gaugeProgress = risk ? Math.min(1, Math.max(0, risk.overall_risk_score)) : 0;
  const gaugeColor =
    risk?.overall_risk_level === "HIGH"
      ? "#fb7185"
      : risk?.overall_risk_level === "MEDIUM"
        ? "#f59e0b"
        : "#34d399";

  return (
    <main className="dashboard-content">
      <PageHeader
        eyebrow="M3.7 ML PREDICTION & RISK ASSESSMENT"
        title="Performance Forecast & Risk Analysis"
        description="Run live creator-level Ridge predictions, campaign-level forecasts, and heuristic risk scoring against real PostgreSQL records."
        action={
          <button type="button" className="secondary-button" onClick={() => void loadData()} disabled={loading}>
            <RefreshCw size={14} /> Refresh Data
          </button>
        }
      />

      {loadError && <ErrorState title="Could not load inputs" message={loadError} onRetry={() => void loadData()} />}

      {loading ? (
        <LoadingState label="Loading campaigns and creator snapshots" rows={4} />
      ) : (
        <div className="section-stack">
          <section className="panel">
            <div className="card-heading">
              <div>
                <h2>Configure Analysis</h2>
                <p>Calls POST /api/v1/ml/predict/campaign and POST /api/v1/ml/assess/risk</p>
              </div>
              <button
                type="button"
                className="primary-button"
                onClick={() => void runAnalysis()}
                disabled={running || bundles.length === 0}
              >
                <Sparkles size={15} /> {running ? "Running ML…" : "Predict & Assess Risk"}
              </button>
            </div>

            {runError && (
              <div style={{ marginTop: 12 }}>
                <ErrorState title="Analysis failed" message={runError} />
              </div>
            )}

            <div className="form-grid-3" style={{ marginTop: 14 }}>
              <label className="form-field">
                Campaign Context
                <select
                  value={selectedCampaignId}
                  onChange={(e) => setSelectedCampaignId(e.target.value)}
                >
                  <option value="">Ad-hoc analysis (no DB campaign)</option>
                  {campaigns.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({formatUsd(c.budget_usd)})
                    </option>
                  ))}
                </select>
              </label>
              <label className="form-field">
                Campaign Budget (USD)
                <input
                  type="number"
                  min="1"
                  step="100"
                  value={budgetOverride}
                  onChange={(e) => setBudgetOverride(e.target.value)}
                />
              </label>
              <label className="form-field">
                Risk Ceiling (0–1)
                <input
                  type="number"
                  min="0"
                  max="1"
                  step="0.05"
                  value={riskCeilingOverride}
                  onChange={(e) => setRiskCeilingOverride(e.target.value)}
                />
              </label>
            </div>

            <div style={{ marginTop: 14 }}>
              <div className="table-muted" style={{ marginBottom: 8 }}>
                Select creators ({selectedCreatorIds.length} selected · showing {bundles.length} of {totalCreators} active):
              </div>
              {(bundles.length < totalCreators || campaigns.length < totalCampaigns) && (
                <div className="banner-info" style={{ marginBottom: 8 }}>
                  <AlertTriangle size={14} aria-hidden="true" />
                  <span>
                    Loaded {campaigns.length}/{totalCampaigns} campaigns and the first {bundles.length}/{totalCreators} active creators. Manage the full catalog in Creator Discovery.
                  </span>
                </div>
              )}
              {bundles.length === 0 ? (
                <EmptyState title="No active creators found" description="Add creators and profiles in Creator Discovery first." />
              ) : (
                <div className="chip-row">
                  {bundles.map((b) => {
                    const checked = selectedCreatorIds.includes(b.creator.id);
                    return (
                      <label
                        key={b.creator.id}
                        className={`chip checkbox-row`}
                        style={{
                          padding: "5px 10px",
                          borderColor: checked ? "var(--teal)" : undefined,
                          background: checked ? "var(--teal-soft)" : undefined,
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleCreator(b.creator.id)}
                        />
                        {b.creator.display_name} ({b.creator.profiles.length} prof.)
                      </label>
                    );
                  })}
                </div>
              )}
            </div>
          </section>

          {prediction && risk && (
            <>
              <div className="banner-warning">
                <AlertTriangle size={16} />
                <div>
                  <strong>Preliminary Decision-Support Output.</strong>{" "}
                  Model {prediction.creator_model_version} / Risk {risk.risk_model_version}.{" "}
                  {prediction.is_synthetic ? "Trained on synthetic baseline data. " : ""}
                  Forecasts are pre-campaign estimates, not guaranteed results.
                </div>
              </div>

              <div className="stats-grid">
                <StatCard title="Expected Impressions" value={formatCompact(prediction.expected_impressions)} change={`${prediction.impressions_creator_count}/${prediction.creator_count}`} note="creators with views" icon={Sparkles} tone="blue" />
                <StatCard title="Expected Engagements" value={formatCompact(prediction.expected_engagements)} change={formatPercent(prediction.expected_engagement_rate)} note={prediction.rate_basis.replaceAll("_", " ")} icon={Sparkles} tone="mint" />
                <StatCard title="Expected CPM" value={formatUsd(prediction.expected_cpm_usd, true)} change={formatUsd(prediction.expected_cost_per_engagement_usd, true)} note="cost per engagement" icon={ShieldCheck} tone="indigo" />
                <StatCard
                  title="Overall Risk"
                  value={`${(risk.overall_risk_score * 100).toFixed(1)}%`}
                  change={risk.overall_risk_level}
                  note={risk.exceeds_risk_ceiling ? "exceeds ceiling" : "within ceiling"}
                  icon={ShieldCheck}
                  tone="purple"
                />
              </div>

              <div className="split-grid">
                <ChartCard
                  title="Risk Score Breakdown"
                  description={risk.summary}
                  action={<ProvenanceTag isSynthetic={risk.is_synthetic} isPreliminary={risk.is_preliminary} />}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 20, marginTop: 14, flexWrap: "wrap" }}>
                    <svg width="144" height="144" viewBox="0 0 144 144" role="img" aria-label="Overall risk gauge">
                      <circle cx="72" cy="72" r={gaugeRadius} fill="none" stroke="rgba(148,163,184,0.16)" strokeWidth="12" />
                      <circle
                        cx="72"
                        cy="72"
                        r={gaugeRadius}
                        fill="none"
                        stroke={gaugeColor}
                        strokeWidth="12"
                        strokeLinecap="round"
                        strokeDasharray={gaugeCirc}
                        strokeDashoffset={gaugeCirc * (1 - gaugeProgress)}
                        transform="rotate(-90 72 72)"
                      />
                      <text x="72" y="70" textAnchor="middle" fill="var(--text)" fontSize="22" fontWeight="700">
                        {Math.round(gaugeProgress * 100)}
                      </text>
                      <text x="72" y="90" textAnchor="middle" fill="var(--text-muted)" fontSize="10" fontWeight="600">
                        {risk.overall_risk_level}
                      </text>
                    </svg>
                    <div style={{ flex: 1, minWidth: 220 }}>
                      <div className="prov-row" style={{ marginBottom: 8 }}>
                        <span className={`status-badge ${riskBadgeClass(risk.overall_risk_level)}`}>
                          <i /> {risk.overall_risk_level}
                        </span>
                        {risk.risk_ceiling !== null && (
                          <span className="chip">Ceiling: {(risk.risk_ceiling * 100).toFixed(0)}%</span>
                        )}
                      </div>
                      <p className="panel-subtitle" style={{ marginTop: 0 }}>{risk.summary}</p>
                    </div>
                  </div>

                  <ul className="list-clean" style={{ marginTop: 14 }}>
                    {Object.entries(risk.risk_factors).map(([key, factor]) => (
                      <li key={key}>
                        <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                          <strong style={{ textTransform: "capitalize" }}>{key.replaceAll("_", " ")}</strong>
                          <span className={`status-badge ${riskBadgeClass(factor.level)}`}>
                            <i /> {factor.level} · {(factor.score * 100).toFixed(0)}%
                          </span>
                        </div>
                        <div className={`progress-track ${riskTone(factor.level)}`} style={{ margin: "6px 0" }}>
                          <i style={{ width: `${Math.min(100, Math.max(2, factor.score * 100))}%` }} />
                        </div>
                        <div className="table-muted">{factor.explanation}</div>
                      </li>
                    ))}
                  </ul>
                </ChartCard>

                <ChartCard
                  title="Per-Creator Predictions"
                  description={`Formula: ${prediction.impressions_formula}`}
                  action={<ProvenanceTag isSynthetic={prediction.is_synthetic} isPreliminary={prediction.is_preliminary} />}
                >
                  <div className="data-table-scroll">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Creator</th>
                          <th>Pred ER</th>
                          <th>Exp. Impr.</th>
                          <th>Exp. Eng.</th>
                          <th>Fee</th>
                        </tr>
                      </thead>
                      <tbody>
                        {prediction.creator_predictions.map((cp, idx) => (
                          <tr key={`${cp.creator_id ?? idx}`}>
                            <td>
                              <strong>{cp.creator_id ?? `Creator ${idx + 1}`}</strong>
                              {cp.was_clipped && <div className="table-muted">clipped</div>}
                            </td>
                            <td>{formatPercent(cp.predicted_engagement_rate)}</td>
                            <td>{formatCompact(cp.expected_impressions)}</td>
                            <td>{formatCompact(cp.expected_engagements)}</td>
                            <td>{formatUsd(cp.fee_usd)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {(prediction.warnings.length > 0 || risk.warnings.length > 0) && (
                    <ul className="list-clean">
                      {Array.from(new Set([...prediction.warnings, ...risk.warnings])).map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  )}
                </ChartCard>
              </div>
            </>
          )}

          {evalSummary ? (
            <section className="panel">
              <div className="card-heading">
                <div>
                  <h2>Model Evaluation Summary</h2>
                  <p>GET /api/v1/ml/evaluation/summary · {evalSummary.model_status}</p>
                </div>
                <ProvenanceTag isSynthetic={evalSummary.is_synthetic} isPreliminary={evalSummary.is_preliminary} />
              </div>
              <div className="stats-grid" style={{ marginTop: 12, marginBottom: 0 }}>
                <StatCard
                  title="Holdout MAE"
                  value={evalSummary.creator_model.holdout?.test_metrics?.mae != null ? `${(evalSummary.creator_model.holdout.test_metrics.mae * 100).toFixed(2)} pts` : "—"}
                  change={evalSummary.creator_model.holdout?.comparison_vs_baseline?.beats_baseline_mae ? "beats baseline" : "baseline ref"}
                  note="Ridge regression"
                  icon={Sparkles}
                  tone="mint"
                />
                <StatCard
                  title="Holdout RMSE"
                  value={evalSummary.creator_model.holdout?.test_metrics?.rmse != null ? `${(evalSummary.creator_model.holdout.test_metrics.rmse * 100).toFixed(2)} pts` : "—"}
                  change={evalSummary.creator_model.holdout?.test_metrics?.n_samples != null ? `n=${evalSummary.creator_model.holdout.test_metrics.n_samples}` : "holdout"}
                  note="test split"
                  icon={ShieldCheck}
                  tone="blue"
                />
                <StatCard
                  title="Holdout R²"
                  value={evalSummary.creator_model.holdout?.test_metrics?.r2 != null ? evalSummary.creator_model.holdout.test_metrics.r2.toFixed(3) : "—"}
                  change={evalSummary.data_mode}
                  note="variance explained"
                  icon={Sparkles}
                  tone="purple"
                />
                <StatCard
                  title="Production Ready"
                  value={evalSummary.is_production_ready ? "Yes" : "No"}
                  change={evalSummary.evaluation_version}
                  note="preliminary status"
                  icon={AlertTriangle}
                  tone="indigo"
                />
              </div>
              {evalSummary.limitations.length > 0 && (
                <ul className="list-clean" style={{ marginTop: 12 }}>
                  {evalSummary.limitations.slice(0, 4).map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              )}
            </section>
          ) : evalError ? (
            <ErrorState
              title="Model evaluation summary unavailable"
              message={evalError}
              onRetry={() => void loadData()}
            />
          ) : null}
        </div>
      )}
    </main>
  );
}
