"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ArrowRight,
  Ban,
  CheckCircle2,
  ChevronDown,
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
import { useWorkflow } from "@/components/workflow/workflow-context";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";
import { ProvenanceTag } from "@/components/workbench/provenance-tag";

const PLATFORMS: Platform[] = ["instagram", "youtube", "tiktok", "x", "twitch"];
const TIERS: CreatorTier[] = ["nano", "micro", "mid", "macro", "mega"];

export function CreatorDiscovery() {
  const [creators, setCreators] = useState<Creator[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [activeFilter, setActiveFilter] = useState<"" | "true" | "false">("");
  const [offset, setOffset] = useState(0);
  const limit = 18;

  const {
    selectedCreatorIds: selectedIds,
    setSelectedCreatorIds: setSelectedIds,
    toggleCreatorId,
    refreshSharedData,
  } = useWorkflow();
  const [activeCreator, setActiveCreator] = useState<CreatorDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [snapshotsByProfile, setSnapshotsByProfile] = useState<Record<string, MetricSnapshot[]>>({});
  const [predictionByProfile, setPredictionByProfile] = useState<Record<string, CreatorPredictionResponse>>({});
  const [predictingId, setPredictingId] = useState<string | null>(null);
  const [openHistoryId, setOpenHistoryId] = useState<string | null>(null);

  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Add creator form (collapsed by default)
  const [showAddCreator, setShowAddCreator] = useState(false);
  const [cExtKey, setCExtKey] = useState(() => `crt-${Date.now().toString(36)}`);
  const [cName, setCName] = useState("");
  const [cCat, setCCat] = useState("beauty");
  const [cCountry, setCCountry] = useState("US");
  const [cLang, setCLang] = useState("en");
  const [cSafety, setCSafety] = useState("0.90");

  // Add profile form (collapsed by default)
  const [showAddProfile, setShowAddProfile] = useState(false);
  const [pPlatform, setPPlatform] = useState<Platform>("instagram");
  const [pHandle, setPHandle] = useState("");
  const [pNiche, setPNiche] = useState("beauty");
  const [pTier, setPTier] = useState<CreatorTier>("micro");
  const [pFee, setPFee] = useState("2000.00");

  // Append snapshot form (collapsed by default)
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
  }, [search, category, activeFilter, offset]);

  useEffect(() => {
    void loadCreators();
  }, [loadCreators]);

  const loadCreatorDetail = useCallback(async (creatorId: string) => {
    setDetailLoading(true);
    setActionError(null);
    setNotice(null);
    setShowAddProfile(false);
    setSnapProfileId("");
    setOpenHistoryId(null);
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
          return [p.id, res.items] as const;
        }),
      );
      setSnapshotsByProfile(Object.fromEntries(snapEntries));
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
      setNotice(`Creator "${created.display_name}" added.`);
      setCName("");
      setCExtKey(`crt-${Date.now().toString(36)}`);
      setShowAddCreator(false);
      await loadCreators();
      await loadCreatorDetail(created.id);
      await refreshSharedData();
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
      await refreshSharedData();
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
      setNotice("Metric snapshot saved.");
      setSnapProfileId("");
      await loadCreatorDetail(activeCreator.id);
      await refreshSharedData();
    } catch (err) {
      setActionError(getErrorMessage(err));
    }
  }

  async function handleDeactivateCreator(creatorId: string) {
    setActionError(null);
    setNotice(null);
    try {
      await deactivateCreator(creatorId);
      setNotice("Creator deactivated.");
      await loadCreators();
      await loadCreatorDetail(creatorId);
      await refreshSharedData();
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
      setNotice("Profile deactivated.");
      await loadCreatorDetail(activeCreator.id);
      await refreshSharedData();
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
      const { agreed_fee_usd: _fee, ...features } = req;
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
    toggleCreatorId(creatorId);
  }

  // Selected Creator Detail View (only shown when a creator is selected)
  if (detailLoading || activeCreator) {
    return (
      <main className="dashboard-content">
        <div className="sw-back-row">
          <button
            type="button"
            className="text-link campaign-action-link"
            onClick={() => {
              setActiveCreator(null);
              setNotice(null);
              setActionError(null);
            }}
          >
            <ArrowLeft size={14} /> Back to creators
          </button>
        </div>

        {notice && (
          <div className="banner-success" role="status">
            <CheckCircle2 size={16} /> <span>{notice}</span>
          </div>
        )}
        {actionError && (
          <div className="sw-mb-4">
            <ErrorState title="Action failed" message={actionError} />
          </div>
        )}

        {detailLoading || !activeCreator ? (
          <LoadingState label="Loading creator profile" rows={4} />
        ) : (
          <div className="section-stack">
            <section className="panel">
              <div className="card-heading">
                <div>
                  <div className="prov-row sw-mb-2">
                    <span className="chip">{activeCreator.is_active ? "Active" : "Inactive"}</span>
                    {activeCreator.is_synthetic && (
                      <ProvenanceTag isSynthetic={activeCreator.is_synthetic} dataSource={activeCreator.data_source} />
                    )}
                  </div>
                  <h1 className="sw-detail-title">{activeCreator.display_name}</h1>
                  <p>
                    {activeCreator.primary_category} · {activeCreator.country_code} ·{" "}
                    Safety: {activeCreator.brand_safety_score ? `${Math.round(toNumber(activeCreator.brand_safety_score) * 100)}%` : "—"}
                  </p>
                </div>
                <div className="sw-action-group">
                  <button
                    type="button"
                    className="secondary-button btn-sm"
                    onClick={() => setShowAddProfile((v) => !v)}
                  >
                    <Plus size={13} /> {showAddProfile ? "Cancel" : "Add profile"}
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
                <form className="sw-inline-panel sw-mt-4" onSubmit={(e) => void handleCreateProfile(e)}>
                  <div className="form-grid-3">
                    <label className="form-field">
                      Platform
                      <select value={pPlatform} onChange={(e) => setPPlatform(e.target.value as Platform)}>
                        {PLATFORMS.map((p) => (
                          <option key={p} value={p}>{p}</option>
                        ))}
                      </select>
                    </label>
                    <label className="form-field">
                      Handle
                      <input value={pHandle} onChange={(e) => setPHandle(e.target.value)} placeholder="handle" required />
                    </label>
                    <label className="form-field">
                      Niche
                      <input value={pNiche} onChange={(e) => setPNiche(e.target.value)} required />
                    </label>
                    <label className="form-field">
                      Tier
                      <select value={pTier} onChange={(e) => setPTier(e.target.value as CreatorTier)}>
                        {TIERS.map((t) => (
                          <option key={t} value={t}>{t}</option>
                        ))}
                      </select>
                    </label>
                    <label className="form-field">
                      Estimated fee (USD)
                      <input type="number" step="0.01" min="1" value={pFee} onChange={(e) => setPFee(e.target.value)} required />
                    </label>
                  </div>
                  <div className="form-actions">
                    <span />
                    <button type="submit" className="primary-button btn-sm">Save profile</button>
                  </div>
                </form>
              )}
            </section>

            {activeCreator.profiles.length === 0 ? (
              <section className="panel">
                <EmptyState title="No platform profiles" description="Add a platform profile to track metrics or run engagement predictions." />
              </section>
            ) : (
              activeCreator.profiles.map((profile) => {
                const snaps = snapshotsByProfile[profile.id] ?? [];
                const latest = snaps[0] ?? null;
                const pred = predictionByProfile[profile.id] ?? null;
                const historyOpen = openHistoryId === profile.id;
                return (
                  <section key={profile.id} className="panel">
                    <div className="card-heading">
                      <div>
                        <h2>{profile.platform} / @{profile.handle}</h2>
                        <p>
                          {profile.tier} · {profile.niche} · {formatUsd(profile.estimated_fee_usd)}
                        </p>
                      </div>
                      <div className="sw-action-group">
                        <button
                          type="button"
                          className="primary-button btn-sm"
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
                            aria-label="Deactivate profile"
                            onClick={() => void handleDeactivateProfile(profile.id)}
                          >
                            <Ban size={13} />
                          </button>
                        )}
                      </div>
                    </div>

                    {latest && (
                      <div className="chip-row sw-mt-3">
                        <span className="chip">Followers: {formatCompact(latest.followers_count)}</span>
                        <span className="chip">Avg views: {formatCompact(latest.avg_views)}</span>
                        <span className="chip">ER: {formatPercent(latest.engagement_rate)}</span>
                        <span className="chip">Updated: {formatDateShort(latest.captured_at)}</span>
                        {latest.suspicious_spike_flag && (
                          <span className="prov-badge prov-preliminary">Spike flagged</span>
                        )}
                      </div>
                    )}

                    {pred && (
                      <div className="banner-info sw-mt-3" style={{ marginBottom: 0 }}>
                        <Sparkles size={15} />
                        <span>
                          <strong>Predicted engagement rate: {formatPercent(pred.predicted_value)}</strong>
                          {pred.is_preliminary ? " (preliminary)" : ""}
                        </span>
                      </div>
                    )}

                    {snaps.length > 0 && (
                      <div className="sw-mt-3">
                        <button
                          type="button"
                          className="sw-disclosure-btn"
                          onClick={() => setOpenHistoryId(historyOpen ? null : profile.id)}
                          aria-expanded={historyOpen}
                        >
                          <ChevronDown size={14} className={historyOpen ? "sw-rotated" : ""} />
                          Snapshot history ({snaps.length})
                        </button>
                        {historyOpen && (
                          <div className="data-table-scroll sw-mt-2">
                            <table className="data-table">
                              <thead>
                                <tr>
                                  <th>Captured (UTC)</th>
                                  <th>Followers</th>
                                  <th>Avg views</th>
                                  <th>ER</th>
                                  <th>Authenticity</th>
                                </tr>
                              </thead>
                              <tbody>
                                {snaps.map((s) => (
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
                        )}
                      </div>
                    )}

                    {snapProfileId === profile.id && (
                      <form className="sw-inline-panel sw-mt-4" onSubmit={(e) => void handleCreateSnapshot(e)}>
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
                            Avg views
                            <input type="number" min="0" value={sViews} onChange={(e) => setSViews(e.target.value)} required />
                          </label>
                          <label className="form-field">
                            Avg likes
                            <input type="number" min="0" value={sLikes} onChange={(e) => setSLikes(e.target.value)} required />
                          </label>
                          <label className="form-field">
                            Avg comments
                            <input type="number" min="0" value={sComments} onChange={(e) => setSComments(e.target.value)} required />
                          </label>
                          <label className="form-field">
                            Avg shares
                            <input type="number" min="0" value={sShares} onChange={(e) => setSShares(e.target.value)} />
                          </label>
                          <label className="form-field">
                            Engagement rate (0–1)
                            <input type="number" step="0.0001" min="0" max="1" value={sEr} onChange={(e) => setSEr(e.target.value)} required />
                          </label>
                          <label className="form-field">
                            Posts last 30d
                            <input type="number" min="0" value={sPosts} onChange={(e) => setSPosts(e.target.value)} required />
                          </label>
                          <label className="form-field">
                            Authenticity (0–1)
                            <input type="number" step="0.0001" min="0" max="1" value={sAuth} onChange={(e) => setSAuth(e.target.value)} />
                          </label>
                        </div>
                        <div className="form-actions">
                          <button type="button" className="ghost-button btn-sm" onClick={() => setSnapProfileId("")}>Cancel</button>
                          <button type="submit" className="primary-button btn-sm">Save snapshot</button>
                        </div>
                      </form>
                    )}
                  </section>
                );
              })
            )}
          </div>
        )}
      </main>
    );
  }

  // Clean Creator List View
  return (
    <main className="dashboard-content">
      <PageHeader
        eyebrow="CREATORS"
        title="Creators"
        description="Search creators and select any creator to view platform profiles and forecasts."
        action={
          <>
            <button type="button" className="secondary-button" onClick={() => void loadCreators()}>
              <RefreshCw size={14} /> Refresh
            </button>
            <button type="button" className="primary-button" onClick={() => setShowAddCreator((v) => !v)}>
              <Plus size={15} /> {showAddCreator ? "Cancel" : "Add Creator"}
            </button>
          </>
        }
      />

      {notice && (
        <div className="banner-success" role="status">
          <CheckCircle2 size={16} /> <span>{notice}</span>
        </div>
      )}
      {actionError && (
        <div className="sw-mb-4">
          <ErrorState title="Action failed" message={actionError} />
        </div>
      )}

      {showAddCreator && (
        <form className="panel sw-mb-4" onSubmit={(e) => void handleCreateCreator(e)}>
          <div className="card-heading">
            <div>
              <h2>Add creator</h2>
              <p>Create a new creator record before adding platform profiles.</p>
            </div>
          </div>
          <div className="form-grid-3 sw-mt-4">
            <label className="form-field">
              Display name
              <input value={cName} onChange={(e) => setCName(e.target.value)} placeholder="Alex Rivera" required />
            </label>
            <label className="form-field">
              Category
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
              Safety score (0–1)
              <input type="number" step="0.01" min="0" max="1" value={cSafety} onChange={(e) => setCSafety(e.target.value)} />
            </label>
            <label className="form-field">
              External key
              <input value={cExtKey} onChange={(e) => setCExtKey(e.target.value)} required />
            </label>
          </div>
          <div className="form-actions">
            <button type="button" className="ghost-button btn-sm" onClick={() => setShowAddCreator(false)}>Cancel</button>
            <button type="submit" className="primary-button btn-sm">
              <Plus size={13} /> Save creator
            </button>
          </div>
        </form>
      )}

      <div className="filter-panel sw-filter-creators">
        <div className="search-bar">
          <Search size={15} />
          <input
            value={search}
            onChange={(e) => {
              setOffset(0);
              setSearch(e.target.value);
            }}
            placeholder="Search creators…"
            aria-label="Search creators"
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
          Status
          <select
            value={activeFilter}
            onChange={(e) => {
              setOffset(0);
              setActiveFilter(e.target.value as "" | "true" | "false");
            }}
          >
            <option value="">All</option>
            <option value="true">Active</option>
            <option value="false">Inactive</option>
          </select>
        </label>
      </div>

      {selectedIds.length > 0 && (
        <div className="banner-info sw-mt-3 sw-selection-bar">
          <span>
            <strong>{selectedIds.length}</strong> selected
          </span>
          <div className="sw-action-group">
            <Link className="text-link" href={`/ai-studio/campaign-auditor?creators=${selectedIds.join(",")}`}>
              Audit risk <ArrowRight size={13} />
            </Link>
            <Link className="text-link" href={`/ai-studio/budget-optimization?creators=${selectedIds.join(",")}`}>
              Optimize budget <ArrowRight size={13} />
            </Link>
            <button type="button" className="ghost-button btn-sm" onClick={() => setSelectedIds([])}>
              Clear
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="sw-mt-4">
          <ErrorState title="Could not load creators" message={error} onRetry={() => void loadCreators()} />
        </div>
      )}

      <section className="panel sw-mt-4">
        {loading ? (
          <LoadingState label="Loading creators" rows={4} />
        ) : creators.length === 0 ? (
          <EmptyState title="No creators found" description="Try clearing your filters or add a creator." />
        ) : (
          <>
            <div className="sw-creator-grid">
              {creators.map((c) => {
                const isChecked = selectedIds.includes(c.id);
                return (
                  <div
                    key={c.id}
                    className={`discovery-card sw-creator-tile${isChecked ? " selected" : ""}`}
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
                        <span>{c.primary_category} · {c.country_code}</span>
                      </div>
                      <label className="checkbox-row" onClick={(e) => e.stopPropagation()}>
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() => toggleCompare(c.id)}
                          aria-label={`Select ${c.display_name}`}
                        />
                      </label>
                    </div>
                    <div className="sw-creator-meta">
                      <span>Safety {c.brand_safety_score ? `${Math.round(toNumber(c.brand_safety_score) * 100)}%` : "—"}</span>
                      <span className={`sw-dot-status${c.is_active ? " active" : ""}`}>{c.is_active ? "Active" : "Inactive"}</span>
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
                <div className="sw-action-group">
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
    </main>
  );
}
