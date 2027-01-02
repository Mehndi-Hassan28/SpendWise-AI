"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  CreditCard,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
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
import { useWorkflow } from "@/components/workflow/workflow-context";
import { ChartCard } from "@/components/ui/chart-card";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";
import { StatCard } from "@/components/ui/stat-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { ProvenanceTag } from "@/components/workbench/provenance-tag";

const STATUSES: CampaignStatus[] = ["draft", "planned", "active", "completed", "cancelled"];
const PART_STATUSES: ParticipationStatus[] = ["shortlisted", "contracted", "completed", "cancelled", "rejected"];
const FORMATS: ContentFormat[] = ["reel", "short", "video", "story", "post", "stream"];
const WINDOWS: MeasurementWindow[] = ["7d", "14d", "30d", "final"];
const ATTRIBUTIONS: AttributionModel[] = ["click_and_view", "click_through", "view_through"];

type DetailTab = "details" | "creators" | "results";

function toUtcIso(localValue: string): string | null {
  const trimmed = localValue.trim();
  if (!trimmed) return null;
  const hasSeconds = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$/.test(trimmed);
  const hasMinutes = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(trimmed);
  if (!hasMinutes && !hasSeconds) return null;
  const parsed = new Date(hasSeconds ? `${trimmed}Z` : `${trimmed}:00Z`);
  return Number.isNaN(parsed.getTime()) ? null : parsed.toISOString();
}

function defaultMeasuredAtForCampaign(campaign: Campaign | null): string {
  const nowUtc = new Date().toISOString().slice(0, 16);
  if (!campaign) return nowUtc;
  const startUtc = `${campaign.start_date}T00:00`;
  return nowUtc < startUtc ? startUtc : nowUtc;
}

export function CampaignPerformance() {
  const searchParams = useSearchParams();
  const initialCampaignId = searchParams.get("campaign_id") ?? "";
  const { setActiveCampaignId, refreshSharedData } = useWorkflow();

  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [brands, setBrands] = useState<Brand[]>([]);
  const [total, setTotal] = useState(0);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<CampaignStatus | "">("");
  const [offset, setOffset] = useState(0);
  const limit = 20;

  // Only open campaign details when user clicks a row or navigates with ?campaign_id=...
  const [selectedId, setSelectedId] = useState(initialCampaignId);
  const [activeTab, setActiveTab] = useState<DetailTab>("details");
  const selectedCampaign = useMemo(
    () => campaigns.find((c) => c.id === selectedId) ?? null,
    [campaigns, selectedId],
  );

  // Selected campaign detail data
  const [participations, setParticipations] = useState<CampaignParticipation[]>([]);
  const [results, setResults] = useState<CampaignResult[]>([]);
  const [creatorCatalog, setCreatorCatalog] = useState<CreatorDetail[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionErrorTitle, setActionErrorTitle] = useState<string>("Action failed");
  const [feedbackSeq, setFeedbackSeq] = useState(0);
  const notificationRef = useRef<HTMLDivElement | null>(null);

  // Collapsible forms inside tabs (closed by default)
  const [showAssignForm, setShowAssignForm] = useState(false);
  const [showResultForm, setShowResultForm] = useState(false);

  const notifySuccess = useCallback((message: string) => {
    setActionError(null);
    setActionNotice(message);
    setFeedbackSeq((seq) => seq + 1);
  }, []);

  const notifyError = useCallback((message: string, title = "Action failed") => {
    setActionNotice(null);
    setActionErrorTitle(title);
    setActionError(message);
    setFeedbackSeq((seq) => seq + 1);
  }, []);

  useEffect(() => {
    if (feedbackSeq === 0 || !notificationRef.current) return;
    notificationRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [feedbackSeq]);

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
      setSelectedId((prev) => (prev && campRes.items.some((c) => c.id === prev) ? prev : ""));
    } catch (err) {
      setListError(getErrorMessage(err));
    } finally {
      setLoadingList(false);
    }
  }, [search, statusFilter, offset]);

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
    setResMeasuredAt((prev) => {
      const prevIso = toUtcIso(prev);
      const startIso = `${campaign.start_date}T00:00:00.000Z`;
      if (prevIso && prevIso >= startIso) return prev;
      return defaultMeasuredAtForCampaign(campaign);
    });
    try {
      const [partRes, resRes, creatorsPage] = await Promise.all([
        listCampaignParticipations(campaign.id, { limit: 100 }),
        listCampaignResults(campaign.id, { limit: 100, sort_by: "measured_at", sort_order: "asc" }),
        listCreators({ is_active: true, limit: 50 }),
      ]);
      setParticipations(partRes.items);
      setResults(resRes.items);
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
        engagements: acc.engagements + r.engagements,
        conversions: acc.conversions + r.conversions,
        revenue: acc.revenue + toNumber(r.attributed_revenue_usd),
      }),
      { impressions: 0, engagements: 0, conversions: 0, revenue: 0 },
    );
  }, [results]);

  function openCampaign(id: string) {
    setSelectedId(id);
    setActiveCampaignId(id);
    setActiveTab("details");
    setShowAssignForm(false);
    setShowResultForm(false);
    setActionNotice(null);
    setActionError(null);
  }

  function closeCampaign() {
    setSelectedId("");
    setActionNotice(null);
    setActionError(null);
  }

  async function handleUpdateCampaign(e: FormEvent) {
    e.preventDefault();
    if (!selectedCampaign) return;
    setActionError(null);
    setActionNotice(null);
    const parsedBudget = Number.parseFloat(editBudget.trim());
    if (!Number.isFinite(parsedBudget) || parsedBudget <= 0) {
      notifyError("Campaign budget must be a positive USD amount.", "Invalid campaign update");
      return;
    }
    const parsedRiskCeiling = Number.parseFloat(editRiskCeiling.trim());
    if (!Number.isFinite(parsedRiskCeiling) || parsedRiskCeiling < 0 || parsedRiskCeiling > 1) {
      notifyError("Risk ceiling must be between 0 and 1 (inclusive).", "Invalid campaign update");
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
      await refreshSharedData();
      notifySuccess("Campaign updated.");
    } catch (err) {
      notifyError(getErrorMessage(err), "Could not update campaign");
    } finally {
      setSavingCampaign(false);
    }
  }

  async function handleDeleteCampaign() {
    if (!selectedCampaign) return;
    if (!window.confirm(`Delete campaign "${selectedCampaign.name}"? Only empty draft or planned campaigns can be deleted.`)) {
      return;
    }
    setActionError(null);
    setActionNotice(null);
    try {
      await deleteCampaign(selectedCampaign.id);
      notifySuccess(`Deleted campaign "${selectedCampaign.name}".`);
      setSelectedId("");
      await loadCampaigns();
      await refreshSharedData();
    } catch (err) {
      notifyError(getErrorMessage(err), "Could not delete campaign");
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
      setShowAssignForm(false);
      notifySuccess("Creator assigned to campaign.");
      await loadDetail(selectedCampaign);
    } catch (err) {
      notifyError(getErrorMessage(err), "Could not add creator to campaign");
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
      notifySuccess("Participation status updated.");
      await loadDetail(selectedCampaign);
    } catch (err) {
      notifyError(getErrorMessage(err), "Could not update participation status");
    }
  }

  async function handleDeleteParticipation(partId: string) {
    if (!selectedCampaign) return;
    setActionError(null);
    setActionNotice(null);
    try {
      await deleteCampaignParticipation(partId);
      notifySuccess("Creator removed from campaign.");
      await loadDetail(selectedCampaign);
    } catch (err) {
      notifyError(getErrorMessage(err), "Could not remove participation");
    }
  }

  async function handleAddResult(e: FormEvent) {
    e.preventDefault();
    if (!selectedCampaign || !resPartId) return;
    setActionError(null);
    setActionNotice(null);

    const measuredIso = toUtcIso(resMeasuredAt);
    if (!measuredIso) {
      notifyError("Enter a valid UTC date and time (YYYY-MM-DDTHH:MM).", "Invalid result timestamp");
      return;
    }
    const campaignStartIso = `${selectedCampaign.start_date}T00:00:00.000Z`;
    if (measuredIso < campaignStartIso) {
      notifyError(
        `Measured At (UTC) cannot be earlier than campaign start date (${selectedCampaign.start_date} 00:00 UTC).`,
        "Invalid result timestamp",
      );
      return;
    }

    const impressions = Number.parseInt(resImpressions, 10);
    const reach = Number.parseInt(resReach, 10);
    const engagements = Number.parseInt(resEngagements, 10);
    const clicks = Number.parseInt(resClicks, 10);
    const ct = resAttribution === "view_through" ? 0 : Number.parseInt(resCtConv, 10) || 0;
    const vt = resAttribution === "click_through" ? 0 : Number.parseInt(resVtConv, 10) || 0;
    const revenue = Number.parseFloat(resRevenue);

    if (
      !Number.isFinite(impressions) || impressions < 0 ||
      !Number.isFinite(reach) || reach < 0 ||
      !Number.isFinite(engagements) || engagements < 0 ||
      !Number.isFinite(clicks) || clicks < 0 ||
      ct < 0 || vt < 0
    ) {
      notifyError("Counts must be non-negative whole numbers.", "Invalid result metrics");
      return;
    }
    if (reach > impressions) {
      notifyError("Reach cannot exceed impressions.", "Invalid result metrics");
      return;
    }
    if (clicks > impressions) {
      notifyError("Clicks cannot exceed impressions.", "Invalid result metrics");
      return;
    }
    if (!Number.isFinite(revenue) || revenue < 0) {
      notifyError("Attributed revenue must be a non-negative USD amount.", "Invalid result metrics");
      return;
    }

    setAddingResult(true);
    try {
      await createParticipationResult(resPartId, {
        measurement_window: resWindow,
        is_final: resWindow === "final",
        measured_at: measuredIso,
        attribution_model: resAttribution,
        impressions,
        reach,
        engagements,
        clicks,
        click_through_conversions: ct,
        view_through_conversions: vt,
        conversions: ct + vt,
        attributed_revenue_usd: revenue.toFixed(2),
      });
      setShowResultForm(false);
      notifySuccess("Campaign result recorded.");
      await loadDetail(selectedCampaign);
    } catch (err) {
      notifyError(getErrorMessage(err), "Could not record result");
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
          className="text-link campaign-action-link"
          onClick={() => openCampaign(c.id)}
        >
          <div>
            <strong>{c.name}</strong>
            <div className="table-muted">{brandName.get(c.brand_id) ?? c.target_category}</div>
          </div>
        </button>
      ),
    },
    {
      key: "window",
      header: "Dates",
      cell: (c) => (
        <span className="table-muted">
          {formatDateShort(c.start_date)} – {formatDateShort(c.end_date)}
        </span>
      ),
    },
    { key: "budget", header: "Budget", cell: (c) => <strong>{formatUsd(c.budget_usd)}</strong> },
    { key: "status", header: "Status", cell: (c) => <StatusBadge status={campaignStatusTone(c.status)} label={c.status} /> },
    {
      key: "open",
      header: "",
      cell: (c) => (
        <button
          type="button"
          className="text-link campaign-action-link"
          onClick={() => openCampaign(c.id)}
          title={`Open details and manage ${c.name}`}
          aria-label={`Open details and manage ${c.name}`}
        >
          Open <ArrowRight size={13} />
        </button>
      ),
    },
  ];

  const resultMaxImp = Math.max(...results.map((r) => r.impressions), 1);

  // Campaign Detail View (shown only when a campaign is selected)
  if (selectedCampaign) {
    return (
      <main className="dashboard-content">
        <div className="sw-back-row">
          <button type="button" className="text-link campaign-action-link" onClick={closeCampaign}>
            <ArrowLeft size={14} /> Back to campaigns
          </button>
        </div>

        <div ref={notificationRef} className="notification-anchor">
          {actionNotice && (
            <div className="banner-success" role="status">
              <CheckCircle2 size={16} />
              <span>{actionNotice}</span>
            </div>
          )}
          {actionError && <ErrorState title={actionErrorTitle} message={actionError} />}
          {detailError && <ErrorState title="Could not load campaign" message={detailError} />}
        </div>

        <section className="panel sw-detail-header">
          <div className="card-heading">
            <div>
              <div className="prov-row sw-mb-2">
                <StatusBadge status={campaignStatusTone(selectedCampaign.status)} label={selectedCampaign.status} />
                {selectedCampaign.is_synthetic && (
                  <ProvenanceTag isSynthetic={selectedCampaign.is_synthetic} dataSource={selectedCampaign.data_source} />
                )}
              </div>
              <h1 className="sw-detail-title">{selectedCampaign.name}</h1>
              <p>
                {brandName.get(selectedCampaign.brand_id) ?? selectedCampaign.target_category} · {formatUsd(selectedCampaign.budget_usd)} ·{" "}
                {formatDateShort(selectedCampaign.start_date)} – {formatDateShort(selectedCampaign.end_date)}
              </p>
            </div>
            <div className="sw-action-group">
              <Link className="secondary-button btn-sm" href={`/ai-studio/trend-scout?campaign_id=${selectedCampaign.id}`}>
                <Sparkles size={13} /> Trend Scout
              </Link>
              <Link className="secondary-button btn-sm" href={`/ai-studio/campaign-auditor?campaign_id=${selectedCampaign.id}`}>
                <ShieldCheck size={13} /> Audit Risk
              </Link>
              <Link className="primary-button btn-sm" href={`/ai-studio/budget-optimization?campaign_id=${selectedCampaign.id}`}>
                <CreditCard size={13} /> Optimize
              </Link>
              <button type="button" className="danger-button btn-sm" onClick={() => void handleDeleteCampaign()}>
                <Trash2 size={13} /> Delete
              </button>
            </div>
          </div>

          <div className="sw-tabs" role="tablist" aria-label="Campaign sections">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "details"}
              className={`sw-tab${activeTab === "details" ? " active" : ""}`}
              onClick={() => setActiveTab("details")}
            >
              Details
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "creators"}
              className={`sw-tab${activeTab === "creators" ? " active" : ""}`}
              onClick={() => setActiveTab("creators")}
            >
              Creators ({participations.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "results"}
              className={`sw-tab${activeTab === "results" ? " active" : ""}`}
              onClick={() => setActiveTab("results")}
            >
              Results ({results.length})
            </button>
          </div>
        </section>

        {detailLoading ? (
          <LoadingState label="Loading campaign details" rows={3} />
        ) : (
          <div className="section-stack sw-mt-4">
            {activeTab === "details" && (
              <>
                <div className="stats-grid sw-stats-3">
                  <StatCard title="Impressions" value={formatCompact(resultTotals.impressions)} change={`${results.length} logged`} note="total recorded" icon={BarChart3} tone="blue" />
                  <StatCard title="Engagements" value={formatCompact(resultTotals.engagements)} change={resultTotals.impressions > 0 ? `${((resultTotals.engagements / resultTotals.impressions) * 100).toFixed(2)}%` : "—"} note="engagement rate" icon={Sparkles} tone="mint" />
                  <StatCard title="Attributed revenue" value={formatUsd(resultTotals.revenue)} change={formatCount(resultTotals.conversions)} note="conversions" icon={CreditCard} tone="indigo" />
                </div>

                <form className="panel" onSubmit={(e) => void handleUpdateCampaign(e)}>
                  <div className="card-heading">
                    <div>
                      <h2>Campaign settings</h2>
                      <p>{selectedCampaign.target_category} · {selectedCampaign.target_region}</p>
                    </div>
                  </div>
                  <div className="form-grid-3 sw-mt-4">
                    <label className="form-field">
                      Status
                      <select value={editStatus} onChange={(e) => setEditStatus(e.target.value as CampaignStatus)}>
                        {STATUSES.map((st) => (
                          <option key={st} value={st}>{st}</option>
                        ))}
                      </select>
                    </label>
                    <label className="form-field">
                      Budget (USD)
                      <input type="number" step="0.01" min="1" value={editBudget} onChange={(e) => setEditBudget(e.target.value)} />
                    </label>
                    <label className="form-field">
                      Risk ceiling (0–1)
                      <input type="number" step="0.01" min="0" max="1" value={editRiskCeiling} onChange={(e) => setEditRiskCeiling(e.target.value)} />
                    </label>
                    <label className="form-field form-wide">
                      Notes
                      <input value={editNotes} onChange={(e) => setEditNotes(e.target.value)} placeholder="Brief or deliverable notes" />
                    </label>
                  </div>
                  <div className="form-actions">
                    <span className="table-muted">Changes save directly to this campaign.</span>
                    <button type="submit" className="primary-button btn-sm" disabled={savingCampaign}>
                      {savingCampaign ? "Saving…" : "Save changes"}
                    </button>
                  </div>
                </form>
              </>
            )}

            {activeTab === "creators" && (
              <section className="panel">
                <div className="card-heading">
                  <div>
                    <h2>Assigned creators ({participations.length})</h2>
                    <p>Manage creators participating in this campaign.</p>
                  </div>
                  <button
                    type="button"
                    className="primary-button btn-sm"
                    onClick={() => setShowAssignForm((v) => !v)}
                  >
                    <Plus size={13} /> {showAssignForm ? "Cancel" : "Assign creator"}
                  </button>
                </div>

                {showAssignForm && (
                  <form className="sw-inline-panel sw-mt-4" onSubmit={(e) => void handleAddParticipation(e)}>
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
                        Platform profile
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
                        Agreed fee (USD)
                        <input type="number" step="0.01" min="1" value={newFee} onChange={(e) => setNewFee(e.target.value)} required />
                      </label>
                      <label className="form-field">
                        Deliverables
                        <input type="number" min="1" value={newDeliverables} onChange={(e) => setNewDeliverables(e.target.value)} required />
                      </label>
                      <label className="form-field">
                        Format
                        <select value={newFormat} onChange={(e) => setNewFormat(e.target.value as ContentFormat)}>
                          {FORMATS.map((f) => (
                            <option key={f} value={f}>{f}</option>
                          ))}
                        </select>
                      </label>
                      <label className="form-field">
                        Baseline snapshot (optional)
                        <select value={newSnapshotId} onChange={(e) => setNewSnapshotId(e.target.value)}>
                          <option value="">None</option>
                          {profileSnapshots.map((s) => (
                            <option key={s.id} value={s.id}>
                              {s.captured_at.slice(0, 10)} · {formatCompact(s.followers_count)} followers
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
                        <Plus size={13} /> {addingPart ? "Adding…" : "Add to campaign"}
                      </button>
                    </div>
                  </form>
                )}

                <div className="sw-mt-4">
                  {participations.length === 0 ? (
                    <EmptyState title="No creators assigned" description="Click Assign creator above to add a creator to this campaign." />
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
                                  className="inline-select"
                                  value={p.status}
                                  onChange={(e) => void handleUpdatePartStatus(p.id, e.target.value as ParticipationStatus)}
                                >
                                  {PART_STATUSES.map((st) => (
                                    <option key={st} value={st}>{st}</option>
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
                </div>
              </section>
            )}

            {activeTab === "results" && (
              <section className="panel">
                <div className="card-heading">
                  <div>
                    <h2>Results &amp; performance ({results.length})</h2>
                    <p>Record and review immutable campaign performance results.</p>
                  </div>
                  <button
                    type="button"
                    className="primary-button btn-sm"
                    onClick={() => setShowResultForm((v) => !v)}
                  >
                    <Plus size={13} /> {showResultForm ? "Cancel" : "Record result"}
                  </button>
                </div>

                {showResultForm && (
                  <form className="sw-inline-panel sw-mt-4" onSubmit={(e) => void handleAddResult(e)}>
                    <div className="form-grid">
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
                            <option key={w} value={w}>{w} {w === "final" ? "(final)" : "(interim)"}</option>
                          ))}
                        </select>
                      </label>
                      <label className="form-field">
                        Measured At (UTC)
                        <input
                          type="datetime-local"
                          min={`${selectedCampaign.start_date}T00:00`}
                          value={resMeasuredAt}
                          onChange={(e) => setResMeasuredAt(e.target.value)}
                          required
                        />
                        <span className="table-muted">On or after {selectedCampaign.start_date} 00:00 UTC</span>
                      </label>
                      <label className="form-field">
                        Attribution model
                        <select value={resAttribution} onChange={(e) => setResAttribution(e.target.value as AttributionModel)}>
                          {ATTRIBUTIONS.map((a) => (
                            <option key={a} value={a}>{a}</option>
                          ))}
                        </select>
                      </label>
                      <label className="form-field">
                        Attributed revenue (USD)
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
                        Click-through conv.
                        <input type="number" min="0" value={resCtConv} onChange={(e) => setResCtConv(e.target.value)} disabled={resAttribution === "view_through"} />
                      </label>
                      <label className="form-field">
                        View-through conv.
                        <input type="number" min="0" value={resVtConv} onChange={(e) => setResVtConv(e.target.value)} disabled={resAttribution === "click_through"} />
                      </label>
                    </div>
                    <div className="form-actions">
                      <span className="table-muted">
                        {participations.length === 0
                          ? "Assign a creator participation first."
                          : "Results cannot be edited or deleted once saved."}
                      </span>
                      <button
                        type="submit"
                        className="primary-button btn-sm"
                        disabled={addingResult || participations.length === 0 || !resPartId}
                      >
                        <Plus size={13} /> {addingResult ? "Recording…" : "Record Result"}
                      </button>
                    </div>
                  </form>
                )}

                <div className="sw-mt-4">
                  {results.length === 0 ? (
                    <EmptyState
                      title="No results recorded yet"
                      description={
                        participations.length === 0
                          ? "Assign a creator participation first, then record results."
                          : "Click Record result above when performance data arrives."
                      }
                    />
                  ) : (
                    <div className="section-stack">
                      <ChartCard title="Impressions by window" description="Observed results for this campaign">
                        <svg viewBox="0 0 460 165" className="svg-chart" role="img" aria-label="Campaign results impressions bar chart">
                          {results.slice(0, 8).map((r, i) => {
                            const x = 18 + i * 54;
                            const h = Math.max(6, (r.impressions / resultMaxImp) * 105);
                            return (
                              <g key={r.id}>
                                <rect x={x} y={128 - h} width="34" height={h} rx="4" fill={r.is_final ? "#173D32" : "#749658"} />
                                <text x={x + 17} y={122 - h} textAnchor="middle" className="bar-value">
                                  {formatCompact(r.impressions)}
                                </text>
                                <text x={x + 17} y="148" textAnchor="middle" className="bar-label">
                                  {r.measurement_window}
                                </text>
                              </g>
                            );
                          })}
                        </svg>
                      </ChartCard>

                      <div className="data-table-scroll">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>Window</th>
                              <th>Measured (UTC)</th>
                              <th>Impressions</th>
                              <th>Engagements</th>
                              <th>Conversions</th>
                              <th>Revenue</th>
                            </tr>
                          </thead>
                          <tbody>
                            {results.map((r) => (
                              <tr key={r.id}>
                                <td><strong>{r.measurement_window}</strong></td>
                                <td>{formatDateShort(r.measured_at)}</td>
                                <td>{formatCompact(r.impressions)}</td>
                                <td>{formatCompact(r.engagements)}</td>
                                <td>{formatCount(r.conversions)}</td>
                                <td>{formatUsd(r.attributed_revenue_usd)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>
              </section>
            )}
          </div>
        )}
      </main>
    );
  }

  // Clean Campaign List View
  return (
    <main className="dashboard-content">
      <PageHeader
        eyebrow="CAMPAIGNS"
        title="Campaigns"
        description="Select a campaign to manage settings, creators, and results."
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

      <div className="filter-panel sw-filter-simple">
        <div className="search-bar">
          <Search size={15} />
          <input
            value={search}
            onChange={(e) => {
              setOffset(0);
              setSearch(e.target.value);
            }}
            placeholder="Search campaigns…"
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
              <option key={st} value={st}>{st}</option>
            ))}
          </select>
        </label>
      </div>

      {listError && <ErrorState title="Could not load campaigns" message={listError} onRetry={() => void loadCampaigns()} />}

      <section className="panel sw-mt-4">
        {loadingList ? (
          <LoadingState label="Loading campaigns" rows={4} />
        ) : (
          <>
            <DataTable
              columns={campaignColumns}
              rows={campaigns}
              getRowKey={(c) => c.id}
              emptyTitle="No matching campaigns"
              emptyDescription="Try clearing your filters or create a new campaign."
            />
            {total > limit && (
              <div className="pagination-bar">
                <span>
                  Showing {offset + 1}–{Math.min(offset + campaigns.length, total)} of {total}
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
