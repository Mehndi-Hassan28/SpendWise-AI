"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { ArrowDown, ArrowRight, ArrowUp, Search, Sparkles } from "lucide-react";
import {
  getErrorMessage,
  predictCreator,
  type CreatorPredictionResponse,
  type CreatorTier,
  type Platform,
} from "@/lib/api";
import {
  buildCreatorPredictionInput,
  formatCompact,
  formatPercent,
  formatUsd,
  toNumber,
} from "@/lib/workbench-utils";
import { useWorkflow } from "@/components/workflow/workflow-context";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { ProvenanceTag } from "@/components/workbench/provenance-tag";

const PLATFORMS: Platform[] = ["instagram", "youtube", "tiktok", "x", "twitch"];
const TIERS: CreatorTier[] = ["nano", "micro", "mid", "macro", "mega"];

function riskLabel(safety: number | null, auth: number | null, spike: boolean): { text: string; cls: string } {
  if (spike) return { text: "HIGH", cls: "status-at-risk" };
  const score = safety !== null && auth !== null ? 0.5 * safety + 0.5 * auth : safety ?? auth;
  if (score === null) return { text: "UNKNOWN", cls: "status-draft" };
  if (score >= 0.85) return { text: "LOW", cls: "status-active" };
  if (score >= 0.7) return { text: "MEDIUM", cls: "status-paused" };
  return { text: "HIGH", cls: "status-at-risk" };
}

export function InfluencerIntelView() {
  const {
    loadingData,
    dataError,
    creatorBundles,
    totalCreators,
    activeCampaign,
    selectedCreatorIds,
    toggleCreatorId,
    setSelectedCreatorIds,
    refreshSharedData,
  } = useWorkflow();

  const [search, setSearch] = useState("");
  const [platformFilter, setPlatformFilter] = useState<Platform | "">("");
  const [tierFilter, setTierFilter] = useState<CreatorTier | "">("");
  const [categoryFilter, setCategoryFilter] = useState("");

  const [predictions, setPredictions] = useState<Record<string, CreatorPredictionResponse>>({});
  const [predictingId, setPredictingId] = useState<string | null>(null);
  const [batchPredicting, setBatchPredicting] = useState(false);
  const [predError, setPredError] = useState<string | null>(null);

  const tableRef = useRef<HTMLDivElement | null>(null);
  const compareRef = useRef<HTMLDivElement | null>(null);
  const [scrollSeq, setScrollSeq] = useState(0);
  const [isCompareInView, setIsCompareInView] = useState(false);

  useEffect(() => {
    if (scrollSeq === 0 || !compareRef.current) return;
    compareRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [scrollSeq]);

  const categories = useMemo(
    () => Array.from(new Set(creatorBundles.map((b) => b.creator.primary_category).filter(Boolean))).sort(),
    [creatorBundles],
  );

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return creatorBundles
      .map((bundle) => {
        const profile = bundle.creator.profiles.find((p) => p.is_active) ?? bundle.creator.profiles[0] ?? null;
        const snapshot = profile ? bundle.snapshotByProfile[profile.id] ?? null : null;
        const safety = bundle.creator.brand_safety_score != null ? toNumber(bundle.creator.brand_safety_score) : null;
        const auth = snapshot?.audience_authenticity_score != null ? toNumber(snapshot.audience_authenticity_score) : null;
        const spike = Boolean(snapshot?.suspicious_spike_flag);
        return {
          bundle,
          creator: bundle.creator,
          profile,
          snapshot,
          safety,
          auth,
          spike,
          risk: riskLabel(safety, auth, spike),
        };
      })
      .filter((r) => {
        if (platformFilter && r.profile?.platform !== platformFilter) return false;
        if (tierFilter && r.profile?.tier !== tierFilter) return false;
        if (categoryFilter && r.creator.primary_category !== categoryFilter) return false;
        if (q) {
          const hay = `${r.creator.display_name} ${r.creator.primary_category} ${r.profile?.niche ?? ""} ${r.profile?.handle ?? ""}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });
  }, [creatorBundles, search, platformFilter, tierFilter, categoryFilter]);

  const selectedRows = useMemo(
    () => rows.filter((r) => selectedCreatorIds.includes(r.creator.id)),
    [rows, selectedCreatorIds],
  );

  // Smoothly scroll to the comparison section only when it first becomes available (< 2 -> >= 2),
  // avoiding disruptive jumps on every subsequent checkbox toggle.
  const prevSelectedCountRef = useRef<number>(selectedRows.length);
  const initializedCountRef = useRef<boolean>(false);

  useEffect(() => {
    if (!initializedCountRef.current) {
      if (!loadingData) {
        prevSelectedCountRef.current = selectedRows.length;
        initializedCountRef.current = true;
      }
      return;
    }
    const prevCount = prevSelectedCountRef.current;
    prevSelectedCountRef.current = selectedRows.length;
    if (prevCount < 2 && selectedRows.length >= 2) {
      setScrollSeq((n) => n + 1);
    }
  }, [selectedRows.length, loadingData]);

  function scrollToComparison() {
    compareRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function scrollToTable() {
    tableRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // Flip the single floating action between "View comparison ↓" and "Back to table ↑"
  // depending on whether the comparison section is currently visible in the viewport.
  useEffect(() => {
    const el = compareRef.current;
    if (!el || selectedRows.length < 2 || typeof IntersectionObserver === "undefined") {
      setIsCompareInView(false);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        setIsCompareInView(entries.some((entry) => entry.isIntersecting));
      },
      { threshold: 0.25 },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [selectedRows.length]);

  async function predictForRow(row: (typeof rows)[number]) {
    if (!row.profile) return;
    setPredError(null);
    setPredictingId(row.creator.id);
    try {
      const input = buildCreatorPredictionInput(row.creator, row.profile, row.snapshot, activeCampaign);
      const { agreed_fee_usd: _fee, ...features } = input;
      void _fee;
      const res = await predictCreator(features);
      setPredictions((prev) => ({ ...prev, [row.creator.id]: res }));
    } catch (err) {
      setPredError(getErrorMessage(err));
    } finally {
      setPredictingId(null);
    }
  }

  async function predictSelected() {
    const targets = (selectedRows.length > 0 ? selectedRows : rows.slice(0, 6)).filter((r) => r.profile);
    if (targets.length === 0) return;
    setPredError(null);
    setBatchPredicting(true);
    try {
      const results = await Promise.all(
        targets.map(async (row) => {
          const input = buildCreatorPredictionInput(row.creator, row.profile!, row.snapshot, activeCampaign);
          const { agreed_fee_usd: _fee, ...features } = input;
          void _fee;
          const res = await predictCreator(features);
          return [row.creator.id, res] as const;
        }),
      );
      setPredictions((prev) => ({ ...prev, ...Object.fromEntries(results) }));
      setScrollSeq((n) => n + 1);
    } catch (err) {
      setPredError(getErrorMessage(err));
    } finally {
      setBatchPredicting(false);
    }
  }

  return (
    <div className="section-stack">
      {dataError && (
        <ErrorState title="Could not load creators" message={dataError} onRetry={() => void refreshSharedData()} />
      )}

      {loadingData && creatorBundles.length === 0 ? (
        <LoadingState label="Loading creator intelligence" rows={4} />
      ) : (
        <>
          <section className="panel">
            <div className="card-heading">
              <div>
                <h2>Filter &amp; shortlist creators</h2>
                <p>
                  Showing {rows.length} of {creatorBundles.length} loaded creators ({totalCreators} active in catalog).
                  Selected creators carry directly into Trend Scout and Budget Optimization.
                </p>
              </div>
              <div className="sw-action-group">
                <button
                  type="button"
                  className="secondary-button btn-sm"
                  onClick={() => void predictSelected()}
                  disabled={batchPredicting || rows.length === 0}
                  title="Runs ML engagement prediction for the selected creators (or top 6 if none selected)"
                >
                  <Sparkles size={13} /> {batchPredicting ? "Predicting…" : selectedRows.length > 0 ? `Predict selected (${selectedRows.length})` : "Predict top 6"}
                </button>
                <Link
                  className="primary-button btn-sm"
                  href="/ai-studio/budget-optimization"
                  title="Sends selected creators to Budget Optimization"
                >
                  Optimize selected <ArrowRight size={13} />
                </Link>
              </div>
            </div>

            <div className="sw-filter-intel sw-mt-4">
              <div className="search-bar">
                <Search size={15} />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search name, niche, handle…"
                  aria-label="Search creators"
                />
              </div>
              <label className="filter-control">
                Category
                <select value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)}>
                  <option value="">All categories</option>
                  {categories.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </label>
              <label className="filter-control">
                Platform
                <select value={platformFilter} onChange={(e) => setPlatformFilter(e.target.value as Platform | "")}>
                  <option value="">All platforms</option>
                  {PLATFORMS.map((p) => <option key={p} value={p}>{p}</option>)}
                </select>
              </label>
              <label className="filter-control">
                Tier
                <select value={tierFilter} onChange={(e) => setTierFilter(e.target.value as CreatorTier | "")}>
                  <option value="">All tiers</option>
                  {TIERS.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              </label>
            </div>

            {activeCampaign && !categoryFilter && categories.includes(activeCampaign.target_category) && (
              <div className="sw-mt-3">
                <button
                  type="button"
                  className="sw-disclosure-btn"
                  onClick={() => setCategoryFilter(activeCampaign.target_category)}
                >
                  Match campaign category: {activeCampaign.target_category}
                </button>
              </div>
            )}

            {predError && (
              <div className="sw-mt-3">
                <ErrorState title="Prediction failed" message={predError} />
              </div>
            )}
          </section>

          <section ref={tableRef} className="panel notification-anchor">
            <div className="card-heading">
              <div>
                <h2>Creator comparison table</h2>
                <p>Select two or more creators to compare side by side. Use Predict for ML engagement forecasts or Optimize selected to allocate budget.</p>
              </div>
              <div className="sw-action-group">
                {selectedRows.length === 1 && (
                  <span className="table-muted">1 selected · pick 1 more to compare</span>
                )}
                {selectedCreatorIds.length > 0 && (
                  <button type="button" className="ghost-button btn-sm" onClick={() => setSelectedCreatorIds([])}>
                    Clear shortlist ({selectedCreatorIds.length})
                  </button>
                )}
              </div>
            </div>

            {rows.length === 0 ? (
              <EmptyState title="No matching creators" description="Adjust your filters to see more creators." />
            ) : (
              <div className="data-table-scroll sw-mt-3">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th aria-label="Select" />
                      <th>Creator</th>
                      <th>Platform / Tier</th>
                      <th>Followers (obs.)</th>
                      <th>ER (obs.)</th>
                      <th>Predicted ER</th>
                      <th>Est. fee</th>
                      <th>Risk signal</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => {
                      const checked = selectedCreatorIds.includes(row.creator.id);
                      const pred = predictions[row.creator.id];
                      return (
                        <tr key={row.creator.id} className={checked ? "sw-row-highlight" : undefined}>
                          <td>
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleCreatorId(row.creator.id)}
                              aria-label={`Select ${row.creator.display_name}`}
                            />
                          </td>
                          <td>
                            <strong>{row.creator.display_name}</strong>
                            <div className="table-muted">{row.creator.primary_category} · {row.creator.country_code}</div>
                          </td>
                          <td>{row.profile ? `${row.profile.platform} · ${row.profile.tier}` : "No profile"}</td>
                          <td>{row.snapshot ? formatCompact(row.snapshot.followers_count) : "—"}</td>
                          <td>{row.snapshot ? formatPercent(row.snapshot.engagement_rate) : "—"}</td>
                          <td>
                            {pred ? (
                              <span>
                                <strong>{formatPercent(pred.predicted_value)}</strong>{" "}
                                {pred.prediction_interval_low != null && pred.prediction_interval_high != null ? (
                                  <div className="table-muted">
                                    95% prediction interval: {formatPercent(pred.prediction_interval_low)}–{formatPercent(pred.prediction_interval_high)}
                                  </div>
                                ) : (
                                  <span className="table-muted">
                                    {pred.is_preliminary ? "Preliminary; interval unavailable" : "Interval unavailable"}
                                  </span>
                                )}
                              </span>
                            ) : (
                              <span className="table-muted">—</span>
                            )}
                          </td>
                          <td>{row.profile ? formatUsd(row.profile.estimated_fee_usd) : "—"}</td>
                          <td>
                            <span className={`status-badge ${row.risk.cls}`}>
                              <i /> {row.risk.text}
                            </span>
                          </td>
                          <td>
                            <button
                              type="button"
                              className="ghost-button btn-sm"
                              onClick={() => void predictForRow(row)}
                              disabled={!row.profile || predictingId === row.creator.id}
                            >
                              {predictingId === row.creator.id ? "…" : "Predict"}
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <div id="creator-comparison" ref={compareRef} className="notification-anchor">
            {selectedRows.length >= 2 && (
              <section className="panel sw-compare-panel">
                <div className="card-heading">
                  <div>
                    <h2>Side-by-side comparison ({selectedRows.length})</h2>
                    <p>
                      Observed snapshots and API-returned creator predictions
                      {(() => {
                        const firstPred = selectedRows.map((r) => predictions[r.creator.id]).find(Boolean);
                        if (!firstPred) return ". Predictions are not available until requested.";
                        const alg = firstPred.algorithm ? ` (${firstPred.algorithm})` : "";
                        const unc = firstPred.residual_std_error != null ? ` · RSE ±${(firstPred.residual_std_error * 1.96 * 100).toFixed(2)} pts` : "";
                        const provenance = firstPred.is_synthetic ? "synthetic data" : "non-synthetic data";
                        const readiness = firstPred.is_preliminary ? "preliminary; not production-ready" : "production-ready";
                        return `${alg}${unc} · ${provenance} · ${readiness}.`;
                      })()}
                    </p>
                  </div>
                  <div className="sw-action-group">
                    {(() => {
                      const selectedPredictions = selectedRows
                        .map((row) => predictions[row.creator.id])
                        .filter((prediction): prediction is CreatorPredictionResponse => Boolean(prediction));
                      return selectedPredictions.length > 0 ? (
                        <ProvenanceTag
                          isSynthetic={selectedPredictions.every((prediction) => prediction.is_synthetic)}
                          isPreliminary={selectedPredictions.some((prediction) => prediction.is_preliminary)}
                          dataSource={selectedPredictions.every((prediction) => prediction.is_synthetic) ? undefined : "prediction API"}
                        />
                      ) : null;
                    })()}
                    <Link className="primary-button btn-sm" href="/ai-studio/budget-optimization">
                      Send to Budget Optimizer <ArrowRight size={13} />
                    </Link>
                  </div>
                </div>
                <div className="sw-compare-grid sw-mt-3">
                  {selectedRows.slice(0, 6).map((row) => {
                    const pred = predictions[row.creator.id];
                    return (
                      <div key={row.creator.id} className="sw-compare-card">
                        <strong>{row.creator.display_name}</strong>
                        <span className="table-muted">{row.profile ? `${row.profile.platform} · ${row.profile.tier}` : "No profile"}</span>
                        <dl className="sw-dl">
                          <div><dt>Followers</dt><dd>{row.snapshot ? formatCompact(row.snapshot.followers_count) : "—"}</dd></div>
                          <div><dt>Obs. ER</dt><dd>{row.snapshot ? formatPercent(row.snapshot.engagement_rate) : "—"}</dd></div>
                          <div>
                            <dt>Pred. ER</dt>
                            <dd>
                              {pred ? (
                                <>
                                  {formatPercent(pred.predicted_value)}
                                  {pred.prediction_interval_low != null && pred.prediction_interval_high != null && (
                                    <div className="table-muted" style={{ fontWeight: 400 }}>
                                      {formatPercent(pred.prediction_interval_low)}–{formatPercent(pred.prediction_interval_high)}
                                    </div>
                                  )}
                                </>
                              ) : (
                                <button
                                  type="button"
                                  className="sw-inline-predict-btn"
                                  onClick={() => void predictForRow(row)}
                                  disabled={!row.profile || predictingId === row.creator.id}
                                  title="Run ML engagement rate prediction for this creator"
                                >
                                  {predictingId === row.creator.id ? "Predicting…" : "Predict ER"}
                                </button>
                              )}
                            </dd>
                          </div>
                          <div><dt>Fee</dt><dd>{row.profile ? formatUsd(row.profile.estimated_fee_usd) : "—"}</dd></div>
                          <div><dt>Authenticity</dt><dd>{row.auth !== null ? formatPercent(row.auth, 0) : "—"}</dd></div>
                          <div><dt>Risk</dt><dd>{row.risk.text}</dd></div>
                        </dl>
                      </div>
                    );
                  })}
                </div>
              </section>
            )}
          </div>

          {selectedRows.length >= 2 && (
            <button
              type="button"
              className="sw-compare-fab"
              onClick={isCompareInView ? scrollToTable : scrollToComparison}
              aria-label={isCompareInView ? "Back to creator table" : `View comparison of ${selectedRows.length} selected creators`}
            >
              {isCompareInView ? (
                <>Back to table <ArrowUp size={14} /></>
              ) : (
                <>{selectedRows.length} selected · View comparison <ArrowDown size={14} /></>
              )}
            </button>
          )}
        </>
      )}
    </div>
  );
}
