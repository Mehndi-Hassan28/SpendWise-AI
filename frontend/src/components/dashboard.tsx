"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { motion, useReducedMotion } from "framer-motion";
import {
  Activity,
  ArrowRight,
  Building2,
  DollarSign,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Users,
} from "lucide-react";
import {
  getErrorMessage,
  getEvaluationSummary,
  listBrands,
  listCampaigns,
  listCreators,
  type Brand,
  type Campaign,
  type CampaignStatus,
  type Creator,
  type ModelEvaluationSummary,
} from "@/lib/api";
import {
  campaignStatusTone,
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

const STATUS_ORDER: CampaignStatus[] = ["draft", "planned", "active", "completed", "cancelled"];
const STATUS_COLORS: Record<CampaignStatus, string> = {
  draft: "#64748b",
  planned: "#f59e0b",
  active: "#14b8a6",
  completed: "#8b5cf6",
  cancelled: "#fb7185",
};

function BudgetByStatusChart({ campaigns }: { campaigns: Campaign[] }) {
  const reduceMotion = useReducedMotion();
  const buckets = useMemo(() => {
    const totals = new Map<CampaignStatus, { count: number; budget: number }>();
    for (const st of STATUS_ORDER) totals.set(st, { count: 0, budget: 0 });
    for (const c of campaigns) {
      const cur = totals.get(c.status) ?? { count: 0, budget: 0 };
      cur.count += 1;
      cur.budget += toNumber(c.budget_usd);
      totals.set(c.status, cur);
    }
    return STATUS_ORDER.map((status) => ({
      status,
      ...(totals.get(status) ?? { count: 0, budget: 0 }),
    }));
  }, [campaigns]);

  const maxBudget = Math.max(...buckets.map((b) => b.budget), 1);

  return (
    <ChartCard
      title="Budget by campaign status"
      description="Live total USD budgets grouped across lifecycle states"
    >
      {campaigns.length === 0 ? (
        <EmptyState
          title="No campaigns to chart yet"
          description="Create a campaign or seed PostgreSQL synthetic data to visualize budget allocation."
        />
      ) : (
        <svg viewBox="0 0 560 195" className="svg-chart" role="img" aria-label="Budget by campaign status bar chart">
          {[0.25, 0.5, 0.75, 1].map((t) => {
            const y = 152 - t * 124;
            return (
              <line
                key={t}
                x1="12"
                y1={y}
                x2="548"
                y2={y}
                stroke="rgba(148,163,184,0.12)"
                strokeDasharray="4 4"
              />
            );
          })}
          {buckets.map((b, i) => {
            const x = 32 + i * 102;
            const barHeight = Math.max(b.budget > 0 ? 6 : 2, (b.budget / maxBudget) * 120);
            const y = 152 - barHeight;
            return (
              <g key={b.status}>
                <motion.rect
                  initial={reduceMotion ? false : { scaleY: 0, opacity: 0.25 }}
                  whileInView={{ scaleY: 1, opacity: b.budget > 0 ? 0.9 : 0.25 }}
                  viewport={{ once: true, amount: 0.5 }}
                  transition={{ duration: reduceMotion ? 0 : 0.52, delay: reduceMotion ? 0 : i * 0.07, ease: [0.22, 1, 0.36, 1] }}
                  style={{ transformBox: "fill-box", transformOrigin: "center bottom" }}
                  x={x}
                  y={y}
                  width="64"
                  height={barHeight}
                  rx="6"
                  fill={STATUS_COLORS[b.status]}
                />
                <text x={x + 32} y={y - 6} textAnchor="middle" className="bar-value">
                  {b.budget > 0 ? formatUsd(b.budget) : "$0"}
                </text>
                <text x={x + 32} y="170" textAnchor="middle" className="bar-label" style={{ textTransform: "capitalize" }}>
                  {b.status}
                </text>
                <text x={x + 32} y="185" textAnchor="middle" className="bar-label">
                  {b.count} camp.
                </text>
              </g>
            );
          })}
        </svg>
      )}
    </ChartCard>
  );
}

export function Dashboard() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [brands, setBrands] = useState<Brand[]>([]);
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [creators, setCreators] = useState<Creator[]>([]);
  const [campaignTotal, setCampaignTotal] = useState(0);
  const [brandTotal, setBrandTotal] = useState(0);
  const [creatorTotal, setCreatorTotal] = useState(0);
  const [evalSummary, setEvalSummary] = useState<ModelEvaluationSummary | null>(null);
  const [evalError, setEvalError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setEvalError(null);
    try {
      const [brandsRes, campaignsRes, creatorsRes] = await Promise.all([
        listBrands({ limit: 100 }),
        listCampaigns({ limit: 100, sort_by: "start_date", sort_order: "desc" }),
        listCreators({ limit: 100, sort_by: "display_name", sort_order: "asc" }),
      ]);
      setBrands(brandsRes.items);
      setBrandTotal(brandsRes.total);
      setCampaigns(campaignsRes.items);
      setCampaignTotal(campaignsRes.total);
      setCreators(creatorsRes.items);
      setCreatorTotal(creatorsRes.total);

      try {
        const evalRes = await getEvaluationSummary();
        setEvalSummary(evalRes);
      } catch (err) {
        setEvalSummary(null);
        setEvalError(getErrorMessage(err));
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const brandNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const b of brands) map.set(b.id, b.name);
    return map;
  }, [brands]);

  const totalBudget = useMemo(
    () => campaigns.reduce((sum, c) => sum + toNumber(c.budget_usd), 0),
    [campaigns],
  );
  const activeCampaigns = useMemo(
    () => campaigns.filter((c) => c.status === "active").length,
    [campaigns],
  );
  const activeCreators = useMemo(
    () => creators.filter((c) => c.is_active).length,
    [creators],
  );
  const syntheticCampaigns = useMemo(
    () => campaigns.filter((c) => c.is_synthetic).length,
    [campaigns],
  );

  const columns: DataTableColumn<Campaign>[] = [
    {
      key: "name",
      header: "Campaign",
      cell: (item) => (
        <div className="campaign-cell">
          <span className="campaign-logo">{item.name.slice(0, 2).toUpperCase()}</span>
          <div>
            <strong>{item.name}</strong>
            <div className="table-muted">{brandNameById.get(item.brand_id) ?? item.external_key}</div>
          </div>
        </div>
      ),
    },
    {
      key: "dates",
      header: "Window",
      cell: (item) => (
        <span className="table-muted">
          {formatDateShort(item.start_date)} – {formatDateShort(item.end_date)}
        </span>
      ),
    },
    {
      key: "budget",
      header: "Budget",
      cell: (item) => <strong>{formatUsd(item.budget_usd)}</strong>,
    },
    {
      key: "provenance",
      header: "Source",
      cell: (item) => <ProvenanceTag isSynthetic={item.is_synthetic} dataSource={item.data_source} />,
    },
    {
      key: "status",
      header: "Status",
      cell: (item) => <StatusBadge status={campaignStatusTone(item.status)} label={item.status} />,
    },
    {
      key: "actions",
      header: "",
      cell: (item) => (
        <Link className="text-link" href={`/campaigns/performance?campaign_id=${item.id}`}>
          Manage <ArrowRight size={13} />
        </Link>
      ),
    },
  ];

  return (
    <main className="dashboard-content">
      <MotionReveal className="dashboard-header-reveal">
        <PageHeader
          eyebrow={syntheticCampaigns > 0 ? "LIVE API · INCLUDES SYNTHETIC RECORDS" : "LIVE API WORKSPACE"}
          title="Campaign Workbench Overview"
          description="Real-time view of brands, campaigns, creators, ML model status, and optimization readiness from the SpendWise-AI FastAPI backend."
          action={
          <>
            <button type="button" className="secondary-button" onClick={() => void load()} disabled={loading}>
              <RefreshCw size={14} /> Refresh
            </button>
            <Link className="primary-button" href="/campaigns/new">
              <Plus size={15} /> New Campaign
            </Link>
          </>
          }
        />
      </MotionReveal>

      {error && (
        <div style={{ marginBottom: 16 }}>
          <ErrorState title="Could not load workspace data" message={error} onRetry={() => void load()} />
        </div>
      )}

      {loading ? (
        <LoadingState label="Loading live dashboard data" rows={4} />
      ) : (
        <>
          <div className="stats-grid">
            <MotionReveal className="stat-reveal" delay={0.03} liftOnHover><StatCard
              title="Total campaign budget"
              value={formatUsd(totalBudget)}
              countTo={totalBudget}
              countPrefix="$"
              countDecimals={2}
              change={`${campaignTotal} total`}
              note={campaignTotal > campaigns.length ? `sum of first ${campaigns.length} loaded` : "USD across workspace"}
              icon={DollarSign}
              tone="mint"
            /></MotionReveal>
            <MotionReveal className="stat-reveal" delay={0.08} liftOnHover><StatCard
              title="Active campaigns"
              value={String(activeCampaigns)}
              countTo={activeCampaigns}
              change={`${syntheticCampaigns} synthetic`}
              note={campaignTotal > campaigns.length ? `in first ${campaigns.length} loaded` : "live PostgreSQL records"}
              icon={Activity}
              tone="blue"
            /></MotionReveal>
            <MotionReveal className="stat-reveal" delay={0.13} liftOnHover><StatCard
              title="Creators catalog"
              value={String(creatorTotal)}
              countTo={creatorTotal}
              change={`${activeCreators} active`}
              note={creatorTotal > creators.length ? `in first ${creators.length} loaded` : "across loaded catalog"}
              icon={Users}
              tone="purple"
            /></MotionReveal>
            <MotionReveal className="stat-reveal" delay={0.18} liftOnHover><StatCard
              title="Brands"
              value={String(brandTotal)}
              countTo={brandTotal}
              change={evalSummary ? `Model ${evalSummary.creator_model.model_version ?? "ready"}` : "Model offline"}
              note={evalSummary?.is_synthetic ? "synthetic baseline model" : "domain records"}
              icon={Building2}
              tone="indigo"
            /></MotionReveal>
          </div>

          {(brandTotal > brands.length || campaignTotal > campaigns.length || creatorTotal > creators.length) && (
            <div className="banner-info" style={{ marginBottom: 16 }}>
              <span>
                Showing loaded page limits: {brands.length}/{brandTotal} brands, {campaigns.length}/{campaignTotal} campaigns, and {creators.length}/{creatorTotal} creators. Aggregate KPIs and charts reflect the loaded campaigns only.
              </span>
            </div>
          )}

          <div className="overview-grid">
            <MotionReveal className="chart-reveal" delay={0.07} liftOnHover><BudgetByStatusChart campaigns={campaigns} /></MotionReveal>
            <MotionReveal className="insight-reveal" delay={0.12}><section className="insight-card">
              <div className="insight-header">
                <div className="insight-icon">
                  <Sparkles size={15} />
                </div>
                <span>ML &amp; AGENT READINESS</span>
                {evalSummary && (
                  <ProvenanceTag
                    isSynthetic={evalSummary.is_synthetic}
                    isPreliminary={evalSummary.is_preliminary}
                  />
                )}
              </div>
              {evalSummary ? (
                <>
                  <h3>{evalSummary.creator_model.algorithm ?? "Creator Performance Model"}</h3>
                  <p>
                    {evalSummary.is_production_ready
                      ? "Model is marked production-ready."
                      : "Preliminary model trained on synthetic baseline data. Predictions and risk scores are decision-support estimates, not guaranteed outcomes."}
                  </p>
                  <div className="insight-metrics">
                    <div>
                      <span>Holdout MAE</span>
                      <strong>
                        {evalSummary.creator_model.holdout?.test_metrics?.mae != null
                          ? `${(evalSummary.creator_model.holdout.test_metrics.mae * 100).toFixed(2)} pts`
                          : "—"}
                      </strong>
                    </div>
                    <div>
                      <span>Holdout R²</span>
                      <strong>
                        {evalSummary.creator_model.holdout?.test_metrics?.r2 != null
                          ? evalSummary.creator_model.holdout.test_metrics.r2.toFixed(3)
                          : "—"}
                      </strong>
                    </div>
                  </div>
                </>
              ) : (
                <>
                  <h3>ML evaluation unavailable</h3>
                  <p>{evalError ?? "Generate the creator model artifact to enable predictions, risk assessments, and optimization."}</p>
                </>
              )}
              <div style={{ display: "flex", gap: 14, flexWrap: "wrap", marginTop: "auto" }}>
                <Link className="text-link" href="/risk-analysis">
                  <ShieldCheck size={14} /> Risk &amp; ML
                </Link>
                <Link className="text-link" href="/budget-optimization">
                  Optimize Budget <ArrowRight size={13} />
                </Link>
                <Link className="text-link" href="/ai-recommendations">
                  AI Workbench <ArrowRight size={13} />
                </Link>
              </div>
            </section></MotionReveal>
          </div>

          <div className="lower-grid">
            <MotionReveal className="campaign-reveal" delay={0.04} liftOnHover><section className="campaign-card">
              <div className="card-heading">
                <div>
                  <h2>Recent campaigns</h2>
                  <p>Loaded directly from GET /api/v1/campaigns</p>
                </div>
                <Link className="text-link" href="/campaigns/performance">
                  Manage all <ArrowRight size={13} />
                </Link>
              </div>
              <DataTable
                columns={columns}
                rows={campaigns.slice(0, 6)}
                getRowKey={(item) => item.id}
                emptyTitle="No campaigns yet"
                emptyDescription="Create a brand and your first campaign to get started."
              />
            </section></MotionReveal>

            <MotionReveal className="creator-reveal" delay={0.1} liftOnHover><section className="creator-card">
              <div className="card-heading">
                <div>
                  <h2>Creators</h2>
                  <p>Loaded from GET /api/v1/creators</p>
                </div>
                <Link className="text-link" href="/creators">
                  Explore <ArrowRight size={13} />
                </Link>
              </div>
              {creators.length === 0 ? (
                <EmptyState
                  title="No creators found"
                  description="Add creators in Creator Discovery or seed synthetic data."
                />
              ) : (
                <div className="creator-list-panel" style={{ marginTop: 12 }}>
                  {creators.slice(0, 6).map((creator) => (
                    <div className="creator-row" key={creator.id}>
                      <div className="creator-photo">
                        {creator.display_name.slice(0, 2).toUpperCase()}
                      </div>
                      <div className="creator-info">
                        <strong>{creator.display_name}</strong>
                        <span>
                          {creator.primary_category} · {creator.country_code} · {creator.primary_language}
                        </span>
                      </div>
                      <div className="creator-metric">
                        <strong>
                          {creator.brand_safety_score
                            ? `${Math.round(toNumber(creator.brand_safety_score) * 100)}%`
                            : "—"}
                        </strong>
                        <small>{creator.is_active ? "active" : "inactive"}</small>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section></MotionReveal>
          </div>
        </>
      )}

      <footer className="dashboard-footer">
        <span>SpendWise-AI · M6 Frontend Workbench</span>
        <span>All figures loaded live from backend APIs; synthetic &amp; preliminary outputs are explicitly labeled.</span>
      </footer>
    </main>
  );
}
