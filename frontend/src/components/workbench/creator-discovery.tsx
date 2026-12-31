"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import {
  ArrowRight,
  Ban,
  CheckCircle2,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
} from "lucide-react";
import {
  createCreator,
  createCreatorProfile,
  createProfileSnapshot,
  deactivateCreator,
  deactivateCreatorProfile,
  getCreator,
  getErrorMessage,
  listCreators,
  listProfileSnapshots,
  predictCreator,
  type Creator,
  type CreatorDetail,
  type CreatorPlatformProfile,
  type CreatorPredictionResponse,
  type CreatorTier,
  type MetricSnapshot,
  type Platform,
} from "@/lib/api";
import {
  buildCreatorPredictionInput,
  formatCompact,
  formatDateShort,
  formatPercent,
  formatUsd,
  toNumber,
} from "@/lib/workbench-utils";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";
import { ProvenanceTag } from "@/components/workbench/provenance-tag";
import { MotionReveal } from "@/components/ui/motion-reveal";

const PLATFORMS: Platform[] = ["instagram", "youtube", "tiktok", "x", "twitch"];
const TIERS: CreatorTier[] = ["nano", "micro", "mid", "macro", "mega"];

export function CreatorDiscovery() {
  const [creators, setCreators] = useState<Creator[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [countryCode, setCountryCode] = useState("");
  const [activeFilter, setActiveFilter] = useState<"" | "true" | "false">("");
  const [offset, setOffset] = useState(0);
  const limit = 16;

  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [activeCreator, setActiveCreator] = useState<CreatorDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [snapshotsByProfile, setSnapshotsByProfile] = useState<Record<string, MetricSnapshot[]>>({});
  const [snapshotTotalsByProfile, setSnapshotTotalsByProfile] = useState<Record<string, number>>({});
  const [predictionByProfile, setPredictionByProfile] = useState<Record<string, CreatorPredictionResponse>>({});
  const [predictingId, setPredictingId] = useState<string | null>(null);

  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Add creator form
  const [showAddCreator, setShowAddCreator] = useState(false);
  const [cExtKey, setCExtKey] = useState(() => `crt-${Date.now().toString(36)}`);
  const [cName, setCName] = useState("");
  const [cCat, setCCat] = useState("beauty");
  const [cCountry, setCCountry] = useState("US");
  const [cLang, setCLang] = useState("en");
  const [cSafety, setCSafety] = useState("0.90");

  // Add profile form
  const [showAddProfile, setShowAddProfile] = useState(false);
  const [pPlatform, setPPlatform] = useState<Platform>("instagram");
  const [pHandle, setPHandle] = useState("");
  const [pNiche, setPNiche] = useState("beauty");
  const [pTier, setPTier] = useState<CreatorTier>("micro");
  const [pFee, setPFee] = useState("2000.00");

  // Append snapshot form
  const [snapProfileId, setSnapProfileId] = useState("");
  const [sCapturedAt, setSCapturedAt] = useState(() => new Date().toISOString().slice(0, 16));
  const [sFollowers, setSFollowers] = useState("45000");
  const [sViews, setSViews] = useState("12000");
  const [sLikes, setSLikes] = useState("1800");
  const [sComments, setSComments] = useState("90");
  const [sShares, setSShares] = useState("40");
  const [sEr, setSEr] = useState("0.0430");
  const [sPosts, setSPosts] = useState("12");
  const [sAuth, setSAuth] = useState("0.9200");

  const loadCreators = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const page = await listCreators({
        search: search.trim() || undefined,
        primary_category: category.trim() || undefined,
        country_code: countryCode.trim() || undefined,
        is_active: activeFilter === "" ? undefined : activeFilter === "true",
        sort_by: "display_name",
        sort_order: "asc",
        limit,
        offset,
      });
      setCreators(page.items);
      setTotal(page.total);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [search, category, countryCode, activeFilter, offset]);

  useEffect(() => {
    void loadCreators();
  }, [loadCreators]);

  const loadCreatorDetail = useCallback(async (creatorId: string) => {
    setDetailLoading(true);
    setActionError(null);
    try {
      const detail = await getCreator(creatorId);
      setActiveCreator(detail);
      const snapEntries = await Promise.all(
        detail.profiles.map(async (p) => {
          const res = await listProfileSnapshots(p.id, {
            limit: 10,
            sort_by: "captured_at",
            sort_order: "desc",
          });
          return [p.id, res.items, res.total] as const;
        }),
      );
      setSnapshotsByProfile(Object.fromEntries(snapEntries.map(([id, items]) => [id, items])));
      setSnapshotTotalsByProfile(Object.fromEntries(snapEntries.map(([id, , snapTotal]) => [id, snapTotal])));
    } catch (err) {
      setActionError(getErrorMessage(err));
    } finally {
      setDetailLoading(false);
    }
  }, []);

  async function handleCreateCreator(e: FormEvent) {
    e.preventDefault();
    setActionError(null);
    setNotice(null);
    try {
      const created = await createCreator({
        external_key: cExtKey.trim(),
        display_name: cName.trim(),
        primary_category: cCat.trim(),
        country_code: cCountry.trim().toUpperCase(),
        primary_language: cLang.trim().toLowerCase(),
        brand_safety_score: cSafety.trim() ? Number(cSafety).toFixed(4) : null,
      });
      setNotice(`Creator "${created.display_name}" created.`);
      setCName("");
      setCExtKey(`crt-${Date.now().toString(36)}`);
      setShowAddCreator(false);
      await loadCreators();
      await loadCreatorDetail(created.id);
    } catch (err) {
      setActionError(getErrorMessage(err));
    }
  }

  async function handleCreateProfile(e: FormEvent) {
    e.preventDefault();
    if (!activeCreator) return;
    setActionError(null);
    setNotice(null);
    try {
      await createCreatorProfile(activeCreator.id, {
        platform: pPlatform,
        handle: pHandle.trim().replace(/^@/, ""),
        niche: pNiche.trim(),
        tier: pTier,
        estimated_fee_usd: Number(pFee).toFixed(2),
      });
      setNotice("Platform profile added.");
      setPHandle("");
      setShowAddProfile(false);
      await loadCreatorDetail(activeCreator.id);
    } catch (err) {
      setActionError(getErrorMessage(err));
    }
  }

  async function handleCreateSnapshot(e: FormEvent) {
    e.preventDefault();
    if (!activeCreator || !snapProfileId) return;
    setActionError(null);
    setNotice(null);
    try {
      await createProfileSnapshot(snapProfileId, {
        captured_at: new Date(`${sCapturedAt}:00Z`).toISOString(),
        followers_count: Number.parseInt(sFollowers, 10) || 0,
        avg_views: Number.parseInt(sViews, 10) || 0,
        avg_likes: Number.parseInt(sLikes, 10) || 0,
        avg_comments: Number.parseInt(sComments, 10) || 0,
        avg_shares: Number.parseInt(sShares, 10) || 0,
        engagement_rate: Number(sEr).toFixed(4),
        posts_last_30d: Number.parseInt(sPosts, 10) || 0,
        audience_authenticity_score: sAuth.trim() ? Number(sAuth).toFixed(4) : null,
      });
      setNotice("Append-only metric snapshot saved.");
      setSnapProfileId("");
      await loadCreatorDetail(activeCreator.id);
    } catch (err) {
      setActionError(getErrorMessage(err));
    }
  }

  async function handleDeactivateCreator(creatorId: string) {
    setActionError(null);
    setNotice(null);
    try {
      await deactivateCreator(creatorId);
      setNotice("Creator deactivated (history preserved).");
      await loadCreators();
      await loadCreatorDetail(creatorId);
    } catch (err) {
      setActionError(getErrorMessage(err));
    }
  }

  async function handleDeactivateProfile(profileId: string) {
    if (!activeCreator) return;
    setActionError(null);
    setNotice(null);
    try {
      await deactivateCreatorProfile(profileId);
      setNotice("Profile deactivated (history preserved).");
      await loadCreatorDetail(activeCreator.id);
    } catch (err) {
      setActionError(getErrorMessage(err));
    }
  }

  async function handlePredictProfile(profile: CreatorPlatformProfile) {
    if (!activeCreator) return;
    setPredictingId(profile.id);
    setActionError(null);
    try {
      const latest = (snapshotsByProfile[profile.id] ?? [])[0] ?? null;
      const req = buildCreatorPredictionInput(activeCreator, profile, latest);
      const { creator_id: _cid, agreed_fee_usd: _fee, ...features } = req;
      void _cid;
      void _fee;
      const pred = await predictCreator(features);
      setPredictionByProfile((prev) => ({ ...prev, [profile.id]: pred }));
    } catch (err) {
      setActionError(getErrorMessage(err));
    } finally {
      setPredictingId(null);
    }
  }

  function toggleCompare(creatorId: string) {
    setSelectedIds((prev) =>
      prev.includes(creatorId) ? prev.filter((id) => id !== creatorId) : [...prev, creatorId],
    );
  }

  return (
    <main className="dashboard-content">
      <MotionReveal className="creator-header-reveal">
      <PageHeader
        eyebrow="CREATORS, PROFILES & SNAPSHOTS"
        title="Creator Discovery"
        description="Search canonical creators, inspect platform profiles and append-only metric snapshots, run creator-level ML engagement predictions, and select rosters."
        action={
          <>
            <button type="button" className="secondary-button" onClick={() => void loadCreators()}>
              <RefreshCw size={14} /> Refresh
            </button>
            <button type="button" className="primary-button" onClick={() => setShowAddCreator((v) => !v)}>
              <Plus size={15} /> Add Creator
            </button>
          </>
        }
      />
      </MotionReveal>

      {notice && (
        <div className="banner-success" role="status">
          <CheckCircle2 size={16} /> <span>{notice}</span>
        </div>
      )}
      {actionError && (
        <div style={{ marginBottom: 14 }}>
          <ErrorState title="Action failed" message={actionError} />
        </div>
      )}

      {showAddCreator && (
        <form className="panel" style={{ marginBottom: 16 }} onSubmit={(e) => void handleCreateCreator(e)}>
          <div className="card-heading">
            <div>
              <h2>Add Creator</h2>
              <p>POST /api/v1/creators (manual non-synthetic record)</p>
            </div>
            <button type="button" className="ghost-button" onClick={() => setShowAddCreator(false)}>
              Cancel
            </button>
          </div>
          <div className="form-grid-3" style={{ marginTop: 12 }}>
            <label className="form-field">
              External Key
              <input value={cExtKey} onChange={(e) => setCExtKey(e.target.value)} required />
            </label>
            <label className="form-field">
              Display Name
              <input value={cName} onChange={(e) => setCName(e.target.value)} placeholder="Alex Rivera" required />
            </label>
            <label className="form-field">
              Primary Category
              <input value={cCat} onChange={(e) => setCCat(e.target.value)} required />
            </label>
            <label className="form-field">
              Country (ISO-2)
              <input maxLength={2} value={cCountry} onChange={(e) => setCCountry(e.target.value.toUpperCase())} required />
            </label>
            <label className="form-field">
              Language
              <input value={cLang} onChange={(e) => setCLang(e.target.value)} required />
            </label>
            <label className="form-field">
              Brand Safety Score (0–1)
              <input type="number" step="0.01" min="0" max="1" value={cSafety} onChange={(e) => setCSafety(e.target.value)} />
            </label>
          </div>
          <div className="form-actions">
            <span className="table-muted">Add platform profiles after creating the creator.</span>
            <button type="submit" className="primary-button btn-sm">
              <Plus size={13} /> Save Creator
            </button>
          </div>
        </form>
      )}

      <div className="filter-panel">
        <div className="search-bar">
          <Search size={15} />
          <input
            value={search}
            onChange={(e) => {
              setOffset(0);
              setSearch(e.target.value);
            }}
            placeholder="Search name or external key…"
          />
        </div>
        <label className="filter-control">
          Category
          <input
            value={category}
            onChange={(e) => {
              setOffset(0);
              setCategory(e.target.value);
            }}
            placeholder="e.g. beauty, tech"
          />
        </label>
        <label className="filter-control">
          Country (ISO-2)
          <input
            maxLength={2}
            value={countryCode}
            onChange={(e) => {
              setOffset(0);
              setCountryCode(e.target.value.toUpperCase());
            }}
            placeholder="US"
          />
        </label>
        <label className="filter-control">
          Status
          <select
            value={activeFilter}
            onChange={(e) => {
              setOffset(0);
              setActiveFilter(e.target.value as "" | "true" | "false");
            }}
          >
            <option value="">All</option>
            <option value="true">Active only</option>
            <option value="false">Inactive only</option>
          </select>
        </label>
      </div>

      {selectedIds.length > 0 && (
        <div className="banner-info" style={{ justifyContent: "space-between", alignItems: "center", flexWrap: "wrap" }}>
          <span>
            <strong>{selectedIds.length}</strong> creator(s) selected for optimization / risk analysis.
          </span>
          <div style={{ display: "flex", gap: 10 }}>
            <Link className="text-link" href={`/risk-analysis?creators=${selectedIds.join(",")}`}>
              Assess Risk <ArrowRight size={13} />
            </Link>
            <Link className="text-link" href={`/budget-optimization?creators=${selectedIds.join(",")}`}>
              Optimize Budget <ArrowRight size={13} />
            </Link>
            <button type="button" className="ghost-button btn-sm" onClick={() => setSelectedIds([])}>
              Clear
            </button>
          </div>
        </div>
      )}

      {error && <ErrorState title="Could not load creators" message={error} onRetry={() => void loadCreators()} />}

      <div className="split-grid">
        <section className="panel">
          <div className="card-heading">
            <div>
              <h2>Catalog ({total})</h2>
              <p>Click a creator to inspect profiles, metric history, and ML engagement predictions.</p>
            </div>
          </div>
          {loading ? (
            <LoadingState label="Loading creators" rows={4} />
          ) : creators.length === 0 ? (
            <EmptyState title="No creators match" description="Clear filters or add a creator." />
          ) : (
            <>
              <div className="discovery-grid" style={{ marginTop: 12 }}>
                {creators.map((c) => {
                  const isActivePanel = activeCreator?.id === c.id;
                  const isChecked = selectedIds.includes(c.id);
                  return (
                    <div
                      key={c.id}
                      className={`discovery-card ${isActivePanel ? "selected" : ""}`}
                      onClick={() => void loadCreatorDetail(c.id)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") void loadCreatorDetail(c.id);
                      }}
                    >
                      <div className="creator-row" style={{ borderTop: 0, padding: 0 }}>
                        <div className="creator-photo">{c.display_name.slice(0, 2).toUpperCase()}</div>
                        <div className="creator-info">
                          <strong>{c.display_name}</strong>
                          <span>{c.external_key}</span>
                        </div>
                        <label
                          className="checkbox-row"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <input
                            type="checkbox"
                            checked={isChecked}
                            onChange={() => toggleCompare(c.id)}
                            aria-label={`Select ${c.display_name}`}
                          />
                        </label>
                      </div>
                      <div className="chip-row">
                        <span className="chip">{c.primary_category}</span>
                        <span className="chip">{c.country_code} · {c.primary_language}</span>
                        <span className="chip">
                          Safety: {c.brand_safety_score ? `${Math.round(toNumber(c.brand_safety_score) * 100)}%` : "—"}
                        </span>
                        <span className="chip">{c.is_active ? "active" : "inactive"}</span>
                      </div>
                      <div style={{ marginTop: 8 }}>
                        <ProvenanceTag isSynthetic={c.is_synthetic} dataSource={c.data_source} />
                      </div>
                    </div>
                  );
                })}
              </div>
              {total > limit && (
                <div className="pagination-bar">
                  <span>
                    Showing {offset + 1}–{Math.min(offset + creators.length, total)} of {total}
                  </span>
                  <div style={{ display: "flex", gap: 8 }}>
                    <button
                      type="button"
                      className="secondary-button btn-sm"
                      disabled={offset === 0}
                      onClick={() => setOffset(Math.max(0, offset - limit))}
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      className="secondary-button btn-sm"
                      disabled={offset + limit >= total}
                      onClick={() => setOffset(offset + limit)}
                    >
                      Next
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </section>

        <section className="panel">
          {detailLoading ? (
            <LoadingState label="Loading creator detail" rows={4} />
          ) : !activeCreator ? (
            <EmptyState title="Select a creator" description="Inspect platform profiles, append-only snapshots, and ML engagement forecasts." />
          ) : (
            <div className="section-stack">
              <div className="card-heading">
                <div>
                  <ProvenanceTag isSynthetic={activeCreator.is_synthetic} dataSource={activeCreator.data_source} />
                  <h2 style={{ marginTop: 6 }}>{activeCreator.display_name}</h2>
                  <p>
                    {activeCreator.external_key} · {activeCreator.primary_category} · {activeCreator.country_code} ·{" "}
                    {activeCreator.is_active ? "Active" : "Inactive"}
                  </p>
                </div>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="secondary-button btn-sm"
                    onClick={() => setShowAddProfile((v) => !v)}
                  >
                    <Plus size={13} /> Profile
                  </button>
                  {activeCreator.is_active && (
                    <button
                      type="button"
                      className="danger-button btn-sm"
                      onClick={() => void handleDeactivateCreator(activeCreator.id)}
                    >
                      <Ban size={13} /> Deactivate
                    </button>
                  )}
                </div>
              </div>

              {showAddProfile && (
                <form
                  onSubmit={(e) => void handleCreateProfile(e)}
                  style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 12, background: "var(--surface-0)" }}
                >
                  <div className="form-grid">
                    <label className="form-field">
                      Platform
                      <select value={pPlatform} onChange={(e) => setPPlatform(e.target.value as Platform)}>
                        {PLATFORMS.map((p) => (
                          <option key={p} value={p}>
                            {p}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="form-field">
                      Handle (no @)
                      <input value={pHandle} onChange={(e) => setPHandle(e.target.value)} required />
                    </label>
                    <label className="form-field">
                      Niche
                      <input value={pNiche} onChange={(e) => setPNiche(e.target.value)} required />
                    </label>
                    <label className="form-field">
                      Tier
                      <select value={pTier} onChange={(e) => setPTier(e.target.value as CreatorTier)}>
                        {TIERS.map((t) => (
                          <option key={t} value={t}>
                            {t}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="form-field">
                      Estimated Fee (USD)
                      <input type="number" step="0.01" min="1" value={pFee} onChange={(e) => setPFee(e.target.value)} required />
                    </label>
                  </div>
                  <div className="form-actions">
                    <button type="button" className="ghost-button btn-sm" onClick={() => setShowAddProfile(false)}>
                      Cancel
                    </button>
                    <button type="submit" className="primary-button btn-sm">
                      Save Profile
                    </button>
                  </div>
                </form>
              )}

              {activeCreator.profiles.length === 0 ? (
                <EmptyState title="No platform profiles" description="Add a profile to record snapshots or run ML predictions." />
              ) : (
                activeCreator.profiles.map((profile) => {
                  const snaps = snapshotsByProfile[profile.id] ?? [];
                  const latest = snaps[0] ?? null;
                  const pred = predictionByProfile[profile.id] ?? null;
                  return (
                    <div
                      key={profile.id}
                      style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 14, background: "var(--surface-0)" }}
                    >
                      <div className="card-heading">
                        <div>
                          <strong style={{ fontSize: 13 }}>
                            {profile.platform} / @{profile.handle}
                          </strong>
                          <p>
                            {profile.tier} · {profile.niche} · {formatUsd(profile.estimated_fee_usd)} ·{" "}
                            {profile.is_active ? "active" : "inactive"}
                          </p>
                        </div>
                        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                          <button
                            type="button"
                            className="secondary-button btn-sm"
                            onClick={() => void handlePredictProfile(profile)}
                            disabled={predictingId === profile.id}
                          >
                            <Sparkles size={13} /> {predictingId === profile.id ? "Predicting…" : "Predict ER"}
                          </button>
                          <button
                            type="button"
                            className="secondary-button btn-sm"
                            onClick={() => setSnapProfileId(snapProfileId === profile.id ? "" : profile.id)}
                          >
                            <Plus size={13} /> Snapshot
                          </button>
                          {profile.is_active && (
                            <button
                              type="button"
                              className="ghost-button btn-sm"
                              onClick={() => void handleDeactivateProfile(profile.id)}
                            >
                              <Ban size={13} />
                            </button>
                          )}
                        </div>
                      </div>

                      {pred && (
                        <div className="banner-info" style={{ marginTop: 10, marginBottom: 0 }}>
                          <Sparkles size={15} />
                          <div>
                            <strong>Predicted campaign engagement rate: {formatPercent(pred.predicted_value)}</strong>{" "}
                            <span className="table-muted">
                              (model {pred.model_version}{pred.is_preliminary ? " · preliminary" : ""}{pred.is_synthetic ? " · synthetic baseline" : ""})
                            </span>
                          </div>
                        </div>
                      )}

                      {latest && (
                        <div className="chip-row">
                          <span className="chip">Followers: {formatCompact(latest.followers_count)}</span>
                          <span className="chip">Avg views: {formatCompact(latest.avg_views)}</span>
                          <span className="chip">ER: {formatPercent(latest.engagement_rate)}</span>
                          <span className="chip">Captured: {formatDateShort(latest.captured_at)}</span>
                          {latest.suspicious_spike_flag && (
                            <span className="prov-badge prov-preliminary">Suspicious spike</span>
                          )}
                        </div>
                      )}

                      {snaps.length > 0 && (
                        <div style={{ marginTop: 10 }}>
                          <small className="table-muted">
                            Showing {Math.min(4, snaps.length)} of {snapshotTotalsByProfile[profile.id] ?? snaps.length} snapshot(s) — append-only
                          </small>
                          <div className="data-table-scroll" style={{ marginTop: 4 }}>
                            <table className="data-table">
                              <thead>
                                <tr>
                                  <th>Captured (UTC)</th>
                                  <th>Followers</th>
                                  <th>Avg Views</th>
                                  <th>ER</th>
                                  <th>Auth</th>
                                </tr>
                              </thead>
                              <tbody>
                                {snaps.slice(0, 4).map((s) => (
                                  <tr key={s.id}>
                                    <td>{formatDateShort(s.captured_at)}</td>
                                    <td>{formatCompact(s.followers_count)}</td>
                                    <td>{formatCompact(s.avg_views)}</td>
                                    <td>{formatPercent(s.engagement_rate)}</td>
                                    <td>{s.audience_authenticity_score ? formatPercent(s.audience_authenticity_score, 0) : "—"}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}

                      {snapProfileId === profile.id && (
                        <form onSubmit={(e) => void handleCreateSnapshot(e)} style={{ marginTop: 12, borderTop: "1px solid var(--border)", paddingTop: 10 }}>
                          <div className="form-grid-3">
                            <label className="form-field">
                              Captured (UTC)
                              <input type="datetime-local" value={sCapturedAt} onChange={(e) => setSCapturedAt(e.target.value)} required />
                            </label>
                            <label className="form-field">
                              Followers
                              <input type="number" min="0" value={sFollowers} onChange={(e) => setSFollowers(e.target.value)} required />
                            </label>
                            <label className="form-field">
                              Avg Views
                              <input type="number" min="0" value={sViews} onChange={(e) => setSViews(e.target.value)} required />
                            </label>
                            <label className="form-field">
                              Avg Likes
                              <input type="number" min="0" value={sLikes} onChange={(e) => setSLikes(e.target.value)} required />
                            </label>
                            <label className="form-field">
                              Avg Comments
                              <input type="number" min="0" value={sComments} onChange={(e) => setSComments(e.target.value)} required />
                            </label>
                            <label className="form-field">
                              Avg Shares
                              <input type="number" min="0" value={sShares} onChange={(e) => setSShares(e.target.value)} />
                            </label>
                            <label className="form-field">
                              Engagement Rate (0–1)
                              <input type="number" step="0.0001" min="0" max="1" value={sEr} onChange={(e) => setSEr(e.target.value)} required />
                            </label>
                            <label className="form-field">
                              Posts Last 30d
                              <input type="number" min="0" value={sPosts} onChange={(e) => setSPosts(e.target.value)} required />
                            </label>
                            <label className="form-field">
                              Authenticity (0–1)
                              <input type="number" step="0.0001" min="0" max="1" value={sAuth} onChange={(e) => setSAuth(e.target.value)} />
                            </label>
                          </div>
                          <div className="form-actions">
                            <span className="table-muted">POST /creator-profiles/&#123;id&#125;/snapshots (immutable)</span>
                            <button type="submit" className="primary-button btn-sm">
                              Append Snapshot
                            </button>
                          </div>
                        </form>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
