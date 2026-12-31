"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  BarChart3,
  CheckCircle2,
  CreditCard,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Users,
} from "lucide-react";
import {
  createCampaignParticipation,
  createParticipationResult,
  deleteCampaign,
  deleteCampaignParticipation,
  getCreator,
  getErrorMessage,
  listBrands,
  listCampaignParticipations,
  listCampaignResults,
  listCampaigns,
  listCreators,
  listProfileSnapshots,
  updateCampaign,
  updateCampaignParticipation,
  type AttributionModel,
  type Brand,
  type Campaign,
  type CampaignObjective,
  type CampaignParticipation,
  type CampaignResult,
  type CampaignStatus,
  type ContentFormat,
  type CreatorDetail,
  type MeasurementWindow,
  type MetricSnapshot,
  type ParticipationStatus,
} from "@/lib/api";
import {
  campaignStatusTone,
  formatCompact,
  formatCount,
  formatDateShort,
  formatUsd,
  toNumber,
} from "@/lib/workbench-utils";
import { ChartCard } from "@/components/ui/chart-card";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";
import { StatCard } from "@/components/ui/stat-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { ProvenanceTag } from "@/components/workbench/provenance-tag";
import { MotionReveal } from "@/components/ui/motion-reveal";

const STATUSES: CampaignStatus[] = ["draft", "planned", "active", "completed", "cancelled"];
const OBJECTIVES: CampaignObjective[] = ["awareness", "traffic", "conversions", "launch"];
const PART_STATUSES: ParticipationStatus[] = ["shortlisted", "contracted", "completed", "cancelled", "rejected"];
const FORMATS: ContentFormat[] = ["reel", "short", "video", "story", "post", "stream"];
const WINDOWS: MeasurementWindow[] = ["7d", "14d", "30d", "final"];
const ATTRIBUTIONS: AttributionModel[] = ["click_and_view", "click_through", "view_through"];

export function CampaignPerformance() {
  const searchParams = useSearchParams();
  const initialCampaignId = searchParams.get("campaign_id") ?? "";

  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [brands, setBrands] = useState<Brand[]>([]);
  const [total, setTotal] = useState(0);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<CampaignStatus | "">("");
  const [objectiveFilter, setObjectiveFilter] = useState<CampaignObjective | "">("");
  const [offset, setOffset] = useState(0);
  const limit = 25;

  const [selectedId, setSelectedId] = useState(initialCampaignId);
  const selectedCampaign = useMemo(
    () => campaigns.find((c) => c.id === selectedId) ?? null,
    [campaigns, selectedId],
  );

  // Selected campaign detail data
  const [participations, setParticipations] = useState<CampaignParticipation[]>([]);
  const [totalParticipations, setTotalParticipations] = useState(0);
  const [results, setResults] = useState<CampaignResult[]>([]);
  const [totalResults, setTotalResults] = useState(0);
  const [creatorCatalog, setCreatorCatalog] = useState<CreatorDetail[]>([]);
  const [totalCreatorCatalog, setTotalCreatorCatalog] = useState(0);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Edit campaign form
  const [editStatus, setEditStatus] = useState<CampaignStatus>("draft");
  const [editBudget, setEditBudget] = useState("");
  const [editRiskCeiling, setEditRiskCeiling] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [savingCampaign, setSavingCampaign] = useState(false);

  // Add participation form
  const [newCreatorId, setNewCreatorId] = useState("");
  const [newProfileId, setNewProfileId] = useState("");
  const [profileSnapshots, setProfileSnapshots] = useState<MetricSnapshot[]>([]);
  const [newSnapshotId, setNewSnapshotId] = useState("");
  const [newFee, setNewFee] = useState("1500.00");
  const [newDeliverables, setNewDeliverables] = useState("1");
  const [newFormat, setNewFormat] = useState<ContentFormat>("reel");
  const [newExclusive, setNewExclusive] = useState(false);
  const [addingPart, setAddingPart] = useState(false);

  // Add result form
  const [resPartId, setResPartId] = useState("");
  const [resWindow, setResWindow] = useState<MeasurementWindow>("7d");
  const [resMeasuredAt, setResMeasuredAt] = useState(() => new Date().toISOString().slice(0, 16));
  const [resAttribution, setResAttribution] = useState<AttributionModel>("click_and_view");
  const [resImpressions, setResImpressions] = useState("15000");
  const [resReach, setResReach] = useState("11000");
  const [resEngagements, setResEngagements] = useState("850");
  const [resClicks, setResClicks] = useState("180");
  const [resCtConv, setResCtConv] = useState("12");
  const [resVtConv, setResVtConv] = useState("4");
  const [resRevenue, setResRevenue] = useState("1200.00");
  const [addingResult, setAddingResult] = useState(false);

  const loadCampaigns = useCallback(async () => {
    setLoadingList(true);
    setListError(null);
    try {
      const [campRes, brandRes] = await Promise.all([
        listCampaigns({
          search: search.trim() || undefined,
          status: statusFilter || undefined,
          objective: objectiveFilter || undefined,
          sort_by: "start_date",
          sort_order: "desc",
          limit,
          offset,
        }),
        listBrands({ limit: 100 }),
      ]);
      setCampaigns(campRes.items);
      setTotal(campRes.total);
      setBrands(brandRes.items);
      setSelectedId((prev) => {
        if (prev && campRes.items.some((c) => c.id === prev)) return prev;
        return campRes.items[0]?.id ?? "";
      });
    } catch (err) {
      setListError(getErrorMessage(err));
    } finally {
      setLoadingList(false);
    }
  }, [search, statusFilter, objectiveFilter, offset]);

  useEffect(() => {
    void loadCampaigns();
  }, [loadCampaigns]);

  const loadDetail = useCallback(async (campaign: Campaign) => {
    setDetailLoading(true);
    setDetailError(null);
    setEditStatus(campaign.status);
    setEditBudget(campaign.budget_usd);
    setEditRiskCeiling(campaign.risk_ceiling);
    setEditNotes(campaign.notes ?? "");
    try {
      const [partRes, resRes, creatorsPage] = await Promise.all([
        listCampaignParticipations(campaign.id, { limit: 100 }),
        listCampaignResults(campaign.id, { limit: 100, sort_by: "measured_at", sort_order: "asc" }),
        listCreators({ is_active: true, limit: 50 }),
      ]);
      setParticipations(partRes.items);
      setTotalParticipations(partRes.total);
      setResults(resRes.items);
      setTotalResults(resRes.total);
      setTotalCreatorCatalog(creatorsPage.total);
      setResPartId((prev) =>
        prev && partRes.items.some((p) => p.id === prev) ? prev : partRes.items[0]?.id ?? "",
      );
      const details = await Promise.all(
        creatorsPage.items.slice(0, 25).map((c) => getCreator(c.id)),
      );
      setCreatorCatalog(details);
      if (details.length > 0 && !newCreatorId) {
        const firstActiveProfile = details[0].profiles.find((p) => p.is_active);
        setNewCreatorId(details[0].id);
        setNewProfileId(firstActiveProfile?.id ?? "");
      }
    } catch (err) {
      setDetailError(getErrorMessage(err));
    } finally {
      setDetailLoading(false);
    }
  }, [newCreatorId]);

  useEffect(() => {
    if (selectedCampaign) {
      void loadDetail(selectedCampaign);
    }
  }, [selectedCampaign, loadDetail]);

  useEffect(() => {
    if (!newProfileId) {
      setProfileSnapshots([]);
      setNewSnapshotId("");
      return;
    }
    let active = true;
    void listProfileSnapshots(newProfileId, { limit: 20, sort_by: "captured_at", sort_order: "desc" })
      .then((res) => {
        if (active) setProfileSnapshots(res.items);
      })
      .catch(() => {
        if (active) setProfileSnapshots([]);
      });
    return () => {
      active = false;
    };
  }, [newProfileId]);

  const brandName = useMemo(() => {
    const map = new Map<string, string>();
    for (const b of brands) map.set(b.id, b.name);
    return map;
  }, [brands]);

  const creatorName = useMemo(() => {
    const map = new Map<string, string>();
    for (const c of creatorCatalog) map.set(c.id, c.display_name);
    return map;
  }, [creatorCatalog]);

  const selectedCreatorForAdd = useMemo(
    () => creatorCatalog.find((c) => c.id === newCreatorId) ?? null,
    [creatorCatalog, newCreatorId],
  );

  const resultTotals = useMemo(() => {
    return results.reduce(
      (acc, r) => ({
        impressions: acc.impressions + r.impressions,
        reach: acc.reach + r.reach,
        engagements: acc.engagements + r.engagements,
        clicks: acc.clicks + r.clicks,
        conversions: acc.conversions + r.conversions,
        revenue: acc.revenue + toNumber(r.attributed_revenue_usd),
      }),
      { impressions: 0, reach: 0, engagements: 0, clicks: 0, conversions: 0, revenue: 0 },
    );
  }, [results]);

  async function handleUpdateCampaign(e: FormEvent) {
    e.preventDefault();
    if (!selectedCampaign) return;
    setActionError(null);
    setActionNotice(null);
    const parsedBudget = Number.parseFloat(editBudget.trim());
    if (!Number.isFinite(parsedBudget) || parsedBudget <= 0) {
      setActionError("Campaign budget must be a positive USD amount.");
      return;
    }
    const parsedRiskCeiling = Number.parseFloat(editRiskCeiling.trim());
    if (!Number.isFinite(parsedRiskCeiling) || parsedRiskCeiling < 0 || parsedRiskCeiling > 1) {
      setActionError("Risk ceiling must be between 0 and 1 (inclusive).");
      return;
    }
    setSavingCampaign(true);
    try {
      const updated = await updateCampaign(selectedCampaign.id, {
        status: editStatus,
        budget_usd: parsedBudget.toFixed(2),
        risk_ceiling: parsedRiskCeiling.toFixed(4),
        notes: editNotes.trim() || null,
      });
      setCampaigns((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      setActionNotice("Campaign updated successfully.");
    } catch (err) {
      setActionError(getErrorMessage(err));
    } finally {
      setSavingCampaign(false);
    }
  }

  async function handleDeleteCampaign() {
    if (!selectedCampaign) return;
    if (!window.confirm(`Delete campaign "${selectedCampaign.name}"? Only empty draft/planned campaigns can be deleted.`)) {
      return;
    }
    setActionError(null);
    setActionNotice(null);
    try {
      await deleteCampaign(selectedCampaign.id);
      setActionNotice(`Deleted campaign "${selectedCampaign.name}".`);
      setSelectedId("");
      await loadCampaigns();
    } catch (err) {
      setActionError(getErrorMessage(err));
    }
  }

  async function handleAddParticipation(e: FormEvent) {
    e.preventDefault();
    if (!selectedCampaign) return;
    setActionError(null);
    setActionNotice(null);
    setAddingPart(true);
    try {
      await createCampaignParticipation(selectedCampaign.id, {
        creator_id: newCreatorId,
        profile_id: newProfileId,
        baseline_snapshot_id: newSnapshotId || null,
        agreed_fee_usd: Number(newFee).toFixed(2),
        deliverables_count: Number.parseInt(newDeliverables, 10) || 1,
        content_format: newFormat,
        is_exclusive: newExclusive,
      });
      setActionNotice("Creator added to campaign.");
      await loadDetail(selectedCampaign);
    } catch (err) {
      setActionError(getErrorMessage(err));
    } finally {
      setAddingPart(false);
    }
  }

  async function handleUpdatePartStatus(partId: string, status: ParticipationStatus) {
    if (!selectedCampaign) return;
    setActionError(null);
    setActionNotice(null);
    try {
      await updateCampaignParticipation(partId, { status });
      setActionNotice("Participation status updated.");
      await loadDetail(selectedCampaign);
    } catch (err) {
      setActionError(getErrorMessage(err));
    }
  }

  async function handleDeleteParticipation(partId: string) {
    if (!selectedCampaign) return;
    setActionError(null);
    setActionNotice(null);
    try {
      await deleteCampaignParticipation(partId);
      setActionNotice("Participation removed.");
      await loadDetail(selectedCampaign);
    } catch (err) {
      setActionError(getErrorMessage(err));
    }
  }

  async function handleAddResult(e: FormEvent) {
    e.preventDefault();
    if (!selectedCampaign || !resPartId) return;
    setActionError(null);
    setActionNotice(null);
    setAddingResult(true);
    try {
      const ct = resAttribution === "view_through" ? 0 : Number.parseInt(resCtConv, 10) || 0;
      const vt = resAttribution === "click_through" ? 0 : Number.parseInt(resVtConv, 10) || 0;
      const measuredIso = new Date(`${resMeasuredAt}:00Z`).toISOString();
      await createParticipationResult(resPartId, {
        measurement_window: resWindow,
        is_final: resWindow === "final",
        measured_at: measuredIso,
        attribution_model: resAttribution,
        impressions: Number.parseInt(resImpressions, 10) || 0,
        reach: Number.parseInt(resReach, 10) || 0,
        engagements: Number.parseInt(resEngagements, 10) || 0,
        clicks: Number.parseInt(resClicks, 10) || 0,
        click_through_conversions: ct,
        view_through_conversions: vt,
        conversions: ct + vt,
        attributed_revenue_usd: Number(resRevenue).toFixed(2),
      });
      setActionNotice("Immutable campaign result recorded.");
      await loadDetail(selectedCampaign);
    } catch (err) {
      setActionError(getErrorMessage(err));
    } finally {
      setAddingResult(false);
    }
  }

  const campaignColumns: DataTableColumn<Campaign>[] = [
    {
      key: "name",
      header: "Campaign",
      cell: (c) => (
        <button
          type="button"
          className="text-link"
          style={{ textAlign: "left", color: c.id === selectedId ? "var(--teal)" : "var(--text)" }}
          onClick={() => setSelectedId(c.id)}
        >
          <div>
            <strong>{c.name}</strong>
            <div className="table-muted">{brandName.get(c.brand_id) ?? c.external_key}</div>
          </div>
        </button>
      ),
    },
    { key: "objective", header: "Objective", cell: (c) => <span className="table-muted">{c.objective}</span> },
    { key: "budget", header: "Budget", cell: (c) => <strong>{formatUsd(c.budget_usd)}</strong> },
    { key: "risk", header: "Risk Max", cell: (c) => `${Math.round(toNumber(c.risk_ceiling) * 100)}%` },
    { key: "status", header: "Status", cell: (c) => <StatusBadge status={campaignStatusTone(c.status)} label={c.status} /> },
    { key: "source", header: "Source", cell: (c) => <ProvenanceTag isSynthetic={c.is_synthetic} dataSource={c.data_source} /> },
  ];

  const resultMaxImp = Math.max(...results.map((r) => r.impressions), 1);

  return (
    <main className="dashboard-content">
      <MotionReveal className="campaign-header-reveal">
      <PageHeader
        eyebrow="CAMPAIGN MANAGEMENT & PERFORMANCE"
        title="Campaigns & Results"
        description="Filter, edit, assign creators, record immutable campaign results, and launch ML risk, optimization, or LangGraph workflows."
        action={
          <>
            <button type="button" className="secondary-button" onClick={() => void loadCampaigns()}>
              <RefreshCw size={14} /> Refresh
            </button>
            <Link className="primary-button" href="/campaigns/new">
              <Plus size={15} /> New Campaign
            </Link>
          </>
        }
      />
      </MotionReveal>

      <div className="filter-panel">
        <div className="search-bar">
          <Search size={15} />
          <input
            value={search}
            onChange={(e) => {
              setOffset(0);
              setSearch(e.target.value);
            }}
            placeholder="Search campaign name or key…"
            aria-label="Search campaigns"
          />
        </div>
        <label className="filter-control">
          Status
          <select
            value={statusFilter}
            onChange={(e) => {
              setOffset(0);
              setStatusFilter(e.target.value as CampaignStatus | "");
            }}
          >
            <option value="">All statuses</option>
            {STATUSES.map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
        </label>
        <label className="filter-control">
          Objective
          <select
            value={objectiveFilter}
            onChange={(e) => {
              setOffset(0);
              setObjectiveFilter(e.target.value as CampaignObjective | "");
            }}
          >
            <option value="">All objectives</option>
            {OBJECTIVES.map((obj) => (
              <option key={obj} value={obj}>
                {obj}
              </option>
            ))}
          </select>
        </label>
      </div>

      {listError && <ErrorState title="Could not load campaigns" message={listError} onRetry={() => void loadCampaigns()} />}

      <div className="section-stack">
        <section className="panel">
          <div className="card-heading">
            <div>
              <h2>Campaign Catalog ({total})</h2>
              <p>Select a campaign row to manage details, participations, and observed results.</p>
            </div>
          </div>
          {loadingList ? (
            <LoadingState label="Loading campaigns" rows={3} />
          ) : (
            <>
              <DataTable
                columns={campaignColumns}
                rows={campaigns}
                getRowKey={(c) => c.id}
                emptyTitle="No matching campaigns"
                emptyDescription="Adjust filters or create a new campaign."
              />
              {total > limit && (
                <div className="pagination-bar">
                  <span>
                    Showing {offset + 1}–{Math.min(offset + campaigns.length, total)} of {total}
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

        {selectedCampaign && (
          <div className="section-stack">
            {actionNotice && (
              <div className="banner-success" role="status">
                <CheckCircle2 size={16} />
                <span>{actionNotice}</span>
              </div>
            )}
            {actionError && <ErrorState title="Action failed" message={actionError} />}
            {detailError && <ErrorState title="Could not load campaign detail" message={detailError} />}

            <section className="panel">
              <div className="card-heading">
                <div>
                  <div className="prov-row" style={{ marginBottom: 6 }}>
                    <StatusBadge status={campaignStatusTone(selectedCampaign.status)} label={selectedCampaign.status} />
                    <ProvenanceTag isSynthetic={selectedCampaign.is_synthetic} dataSource={selectedCampaign.data_source} />
                  </div>
                  <h2>{selectedCampaign.name}</h2>
                  <p>
                    {selectedCampaign.external_key} · {selectedCampaign.target_category} · {selectedCampaign.target_region} ·{" "}
                    {formatDateShort(selectedCampaign.start_date)} – {formatDateShort(selectedCampaign.end_date)}
                  </p>
                </div>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <Link className="secondary-button btn-sm" href={`/risk-analysis?campaign_id=${selectedCampaign.id}`}>
                    <ShieldCheck size={13} /> Risk &amp; ML
                  </Link>
                  <Link className="secondary-button btn-sm" href={`/budget-optimization?campaign_id=${selectedCampaign.id}`}>
                    <CreditCard size={13} /> Optimize
                  </Link>
                  <Link className="primary-button btn-sm" href={`/ai-recommendations?campaign_id=${selectedCampaign.id}`}>
                    <Sparkles size={13} /> AI Agent
                  </Link>
                  <button type="button" className="danger-button btn-sm" onClick={() => void handleDeleteCampaign()}>
                    <Trash2 size={13} /> Delete
                  </button>
                </div>
              </div>

              <form onSubmit={(e) => void handleUpdateCampaign(e)} style={{ marginTop: 14 }}>
                <div className="form-grid-3">
                  <label className="form-field">
                    Status
                    <select value={editStatus} onChange={(e) => setEditStatus(e.target.value as CampaignStatus)}>
                      {STATUSES.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="form-field">
                    Budget (USD)
                    <input
                      type="number"
                      step="0.01"
                      min="1"
                      value={editBudget}
                      onChange={(e) => setEditBudget(e.target.value)}
                    />
                  </label>
                  <label className="form-field">
                    Risk Ceiling (0–1)
                    <input
                      type="number"
                      step="0.01"
                      min="0"
                      max="1"
                      value={editRiskCeiling}
                      onChange={(e) => setEditRiskCeiling(e.target.value)}
                    />
                  </label>
                  <label className="form-field form-wide">
                    Notes
                    <input value={editNotes} onChange={(e) => setEditNotes(e.target.value)} />
                  </label>
                </div>
                <div className="form-actions">
                  <span className="table-muted">PATCH /api/v1/campaigns/{selectedCampaign.id}</span>
                  <button type="submit" className="secondary-button btn-sm" disabled={savingCampaign}>
                    {savingCampaign ? "Saving…" : "Update Campaign"}
                  </button>
                </div>
              </form>
            </section>

            <div className="stats-grid">
              <StatCard title="Impressions" value={formatCompact(resultTotals.impressions)} change={`${results.length} rows`} note="observed results" icon={BarChart3} tone="blue" />
              <StatCard title="Engagements" value={formatCompact(resultTotals.engagements)} change={resultTotals.impressions > 0 ? `${((resultTotals.engagements / resultTotals.impressions) * 100).toFixed(2)}%` : "—"} note="engagement rate" icon={Sparkles} tone="mint" />
              <StatCard title="Conversions" value={formatCount(resultTotals.conversions)} change={`${formatCount(resultTotals.clicks)} clicks`} note="cumulative" icon={Users} tone="purple" />
              <StatCard title="Attributed Revenue" value={formatUsd(resultTotals.revenue)} change={formatUsd(selectedCampaign.budget_usd)} note="vs. campaign budget" icon={CreditCard} tone="indigo" />
            </div>

            {detailLoading ? (
              <LoadingState label="Loading participations and results" rows={3} />
            ) : (
              <div className="split-grid">
                <section className="panel">
                  <div className="card-heading">
                    <div>
                      <h2>Participations ({participations.length}{totalParticipations > participations.length ? ` of ${totalParticipations}` : ""})</h2>
                      <p>Assign active creators &amp; optional pre-campaign baseline snapshots.</p>
                    </div>
                  </div>
                  {(participations.length < totalParticipations || creatorCatalog.length < totalCreatorCatalog || results.length < totalResults) && (
                    <div className="banner-info" style={{ marginTop: 8, marginBottom: 8 }}>
                      <span>
                        Loaded {participations.length}/{totalParticipations} participations, {results.length}/{totalResults} results, and {creatorCatalog.length}/{totalCreatorCatalog} active creators.
                      </span>
                    </div>
                  )}
                  {participations.length === 0 ? (
                    <EmptyState title="No creators assigned" description="Add an active creator below to build this campaign roster." />
                  ) : (
                    <div className="data-table-scroll">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Creator</th>
                            <th>Fee</th>
                            <th>Format</th>
                            <th>Status</th>
                            <th />
                          </tr>
                        </thead>
                        <tbody>
                          {participations.map((p) => (
                            <tr key={p.id}>
                              <td>
                                <strong>{creatorName.get(p.creator_id) ?? p.creator_id.slice(0, 8)}</strong>
                                <div className="table-muted">{p.deliverables_count} deliv.{p.is_exclusive ? " · excl." : ""}</div>
                              </td>
                              <td>{formatUsd(p.agreed_fee_usd)}</td>
                              <td>{p.content_format}</td>
                              <td>
                                <select
                                  aria-label="Participation status"
                                  value={p.status}
                                  onChange={(e) => void handleUpdatePartStatus(p.id, e.target.value as ParticipationStatus)}
                                  style={{ background: "var(--surface-0)", border: "1px solid var(--border-strong)", borderRadius: 5, padding: "4px 6px", fontSize: 11 }}
                                >
                                  {PART_STATUSES.map((st) => (
                                    <option key={st} value={st}>
                                      {st}
                                    </option>
                                  ))}
                                </select>
                              </td>
                              <td>
                                <button
                                  type="button"
                                  className="ghost-button btn-sm"
                                  aria-label="Delete participation"
                                  onClick={() => void handleDeleteParticipation(p.id)}
                                >
                                  <Trash2 size={13} />
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  <form onSubmit={(e) => void handleAddParticipation(e)} style={{ marginTop: 16, borderTop: "1px solid var(--border)", paddingTop: 14 }}>
                    <h3 style={{ margin: "0 0 10px", fontSize: 12.5 }}>Assign Creator</h3>
                    <div className="form-grid">
                      <label className="form-field">
                        Creator
                        <select
                          value={newCreatorId}
                          onChange={(e) => {
                            const id = e.target.value;
                            setNewCreatorId(id);
                            const found = creatorCatalog.find((c) => c.id === id);
                            setNewProfileId(found?.profiles.find((p) => p.is_active)?.id ?? "");
                          }}
                          required
                        >
                          <option value="">Select creator…</option>
                          {creatorCatalog.map((c) => (
                            <option key={c.id} value={c.id}>
                              {c.display_name} ({c.primary_category})
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="form-field">
                        Platform Profile
                        <select value={newProfileId} onChange={(e) => setNewProfileId(e.target.value)} required>
                          <option value="">Select profile…</option>
                          {(selectedCreatorForAdd?.profiles ?? [])
                            .filter((p) => p.is_active)
                            .map((p) => (
                              <option key={p.id} value={p.id}>
                                {p.platform} / @{p.handle} ({formatUsd(p.estimated_fee_usd)})
                              </option>
                            ))}
                        </select>
                      </label>
                      <label className="form-field">
                        Baseline Snapshot (optional)
                        <select value={newSnapshotId} onChange={(e) => setNewSnapshotId(e.target.value)}>
                          <option value="">None</option>
                          {profileSnapshots.map((s) => (
                            <option key={s.id} value={s.id}>
                              {s.captured_at.slice(0, 10)} · {formatCompact(s.followers_count)} flw
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="form-field">
                        Agreed Fee (USD)
                        <input type="number" step="0.01" min="1" value={newFee} onChange={(e) => setNewFee(e.target.value)} required />
                      </label>
                      <label className="form-field">
                        Deliverables
                        <input type="number" min="1" value={newDeliverables} onChange={(e) => setNewDeliverables(e.target.value)} required />
                      </label>
                      <label className="form-field">
                        Content Format
                        <select value={newFormat} onChange={(e) => setNewFormat(e.target.value as ContentFormat)}>
                          {FORMATS.map((f) => (
                            <option key={f} value={f}>
                              {f}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    <div className="form-actions">
                      <label className="checkbox-row">
                        <input type="checkbox" checked={newExclusive} onChange={(e) => setNewExclusive(e.target.checked)} />
                        Exclusive partnership
                      </label>
                      <button type="submit" className="primary-button btn-sm" disabled={addingPart || !newProfileId}>
                        <Plus size={13} /> {addingPart ? "Adding…" : "Add to Campaign"}
                      </button>
                    </div>
                  </form>
                </section>

                <div className="section-stack">
                  <ChartCard title="Observed impressions by window" description="Immutable records from GET /campaigns/{id}/results">
                    {results.length === 0 ? (
                      <EmptyState title="No results recorded yet" description="Append an immutable outcome record below once performance data arrives." />
                    ) : (
                      <svg viewBox="0 0 460 170" className="svg-chart" role="img" aria-label="Campaign results impressions bar chart">
                        {results.slice(0, 8).map((r, i) => {
                          const x = 18 + i * 54;
                          const h = Math.max(6, (r.impressions / resultMaxImp) * 110);
                          return (
                            <g key={r.id}>
                              <rect x={x} y={132 - h} width="34" height={h} rx="4" fill={r.is_final ? "#8b5cf6" : "#14b8a6"} />
                              <text x={x + 17} y={126 - h} textAnchor="middle" className="bar-value">
                                {formatCompact(r.impressions)}
                              </text>
                              <text x={x + 17} y="150" textAnchor="middle" className="bar-label">
                                {r.measurement_window}
                              </text>
                            </g>
                          );
                        })}
                      </svg>
                    )}
                  </ChartCard>

                  <form className="panel" onSubmit={(e) => void handleAddResult(e)}>
                    <div className="card-heading">
                      <div>
                        <h2>Append Immutable Result</h2>
                        <p>POST /api/v1/campaign-participations/&#123;id&#125;/results (UTC normalized)</p>
                      </div>
                    </div>
                    <div className="form-grid" style={{ marginTop: 12 }}>
                      <label className="form-field form-wide">
                        Participation
                        <select value={resPartId} onChange={(e) => setResPartId(e.target.value)} required>
                          <option value="">Select participation…</option>
                          {participations.map((p) => (
                            <option key={p.id} value={p.id}>
                              {creatorName.get(p.creator_id) ?? p.creator_id.slice(0, 8)} · {p.content_format}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="form-field">
                        Window
                        <select value={resWindow} onChange={(e) => setResWindow(e.target.value as MeasurementWindow)}>
                          {WINDOWS.map((w) => (
                            <option key={w} value={w}>
                              {w} {w === "final" ? "(final)" : "(interim)"}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="form-field">
                        Measured At (UTC)
                        <input type="datetime-local" value={resMeasuredAt} onChange={(e) => setResMeasuredAt(e.target.value)} required />
                      </label>
                      <label className="form-field">
                        Attribution Model
                        <select value={resAttribution} onChange={(e) => setResAttribution(e.target.value as AttributionModel)}>
                          {ATTRIBUTIONS.map((a) => (
                            <option key={a} value={a}>
                              {a}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="form-field">
                        Attributed Revenue (USD)
                        <input type="number" step="0.01" min="0" value={resRevenue} onChange={(e) => setResRevenue(e.target.value)} required />
                      </label>
                      <label className="form-field">
                        Impressions
                        <input type="number" min="0" value={resImpressions} onChange={(e) => setResImpressions(e.target.value)} required />
                      </label>
                      <label className="form-field">
                        Reach (&le; impressions)
                        <input type="number" min="0" value={resReach} onChange={(e) => setResReach(e.target.value)} required />
                      </label>
                      <label className="form-field">
                        Engagements
                        <input type="number" min="0" value={resEngagements} onChange={(e) => setResEngagements(e.target.value)} required />
                      </label>
                      <label className="form-field">
                        Clicks (&le; impressions)
                        <input type="number" min="0" value={resClicks} onChange={(e) => setResClicks(e.target.value)} required />
                      </label>
                      <label className="form-field">
                        Click-Through Conv.
                        <input type="number" min="0" value={resCtConv} onChange={(e) => setResCtConv(e.target.value)} disabled={resAttribution === "view_through"} />
                      </label>
                      <label className="form-field">
                        View-Through Conv.
                        <input type="number" min="0" value={resVtConv} onChange={(e) => setResVtConv(e.target.value)} disabled={resAttribution === "click_through"} />
                      </label>
                    </div>
                    <div className="form-actions">
                      <span className="table-muted">Results are immutable once saved (no edit/delete).</span>
                      <button type="submit" className="primary-button btn-sm" disabled={addingResult || !resPartId}>
                        <Plus size={13} /> {addingResult ? "Recording…" : "Record Result"}
                      </button>
                    </div>
                  </form>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </main>
  );
}
