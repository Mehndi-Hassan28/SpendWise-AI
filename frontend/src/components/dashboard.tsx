"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  Building2,
  DollarSign,
  Plus,
  RefreshCw,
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
  type Creator,
  type ModelEvaluationSummary,
} from "@/lib/api";
import {
  campaignStatusTone,
  formatDateShort,
  formatUsd,
  toNumber,
} from "@/lib/workbench-utils";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";
import { StatCard } from "@/components/ui/stat-card";
import { StatusBadge } from "@/components/ui/status-badge";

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

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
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
        setEvalSummary(await getEvaluationSummary());
      } catch {
        setEvalSummary(null);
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
  const hasSyntheticData = useMemo(
    () => campaigns.some((c) => c.is_synthetic),
    [campaigns],
  );

  const columns: DataTableColumn<Campaign>[] = [
    {
      key: "name",
      header: "Campaign",
      cell: (item) => (
        <div>
          <strong>{item.name}</strong>
          <div className="table-muted">{brandNameById.get(item.brand_id) ?? item.target_category}</div>
        </div>
      ),
    },
    {
      key: "budget",
      header: "Budget",
      cell: (item) => <strong>{formatUsd(item.budget_usd)}</strong>,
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
          Open <ArrowRight size={13} />
        </Link>
      ),
    },
  ];

  const recentActivity = useMemo(() => {
    const items: Array<{ id: string; title: string; detail: string; href: string; tone: "green" | "amber" | "sage" }> = [];
    for (const c of campaigns.slice(0, 4)) {
      items.push({
        id: `camp-${c.id}`,
        title: c.name,
        detail: `${c.status} · ${formatUsd(c.budget_usd)} · Starts ${formatDateShort(c.start_date)}`,
        href: `/campaigns/performance?campaign_id=${c.id}`,
        tone: c.status === "active" ? "green" : c.status === "planned" ? "amber" : "sage",
      });
    }
    if (evalSummary) {
      items.push({
        id: "ml-status",
        title: "AI models ready",
        detail: evalSummary.is_synthetic
          ? "Preliminary predictions available in AI Studio"
          : "Prediction and risk models online",
        href: "/ai-studio/trend-scout",
        tone: "green",
      });
    }
    return items;
  }, [campaigns, evalSummary]);

  return (
    <main className="dashboard-content">
      <PageHeader
        eyebrow={hasSyntheticData ? "WORKSPACE · INCLUDES SYNTHETIC DATA" : "WORKSPACE"}
        title="Overview"
        description="Track your campaigns, budgets, creators, and AI tools at a glance."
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

      {error && (
        <div className="sw-mb-4">
          <ErrorState title="Could not load overview" message={error} onRetry={() => void load()} />
        </div>
      )}

      {loading ? (
        <LoadingState label="Loading overview" rows={4} />
      ) : (
        <div className="section-stack">
          <div className="stats-grid">
            <StatCard
              title="Total budget"
              value={formatUsd(totalBudget)}
              countTo={totalBudget}
              countPrefix="$"
              change={`${campaignTotal} campaigns`}
              note="planned & active spend"
              icon={DollarSign}
              tone="mint"
            />
            <StatCard
              title="Active campaigns"
              value={String(activeCampaigns)}
              countTo={activeCampaigns}
              change="in progress"
              note={`of ${campaignTotal} total`}
              icon={Activity}
              tone="blue"
            />
            <StatCard
              title="Creators"
              value={String(creatorTotal)}
              countTo={creatorTotal}
              change={`${activeCreators} active`}
              note="in catalog"
              icon={Users}
              tone="purple"
            />
            <StatCard
              title="Brands"
              value={String(brandTotal)}
              countTo={brandTotal}
              change={evalSummary ? "AI ready" : "AI offline"}
              note="connected workspace"
              icon={Building2}
              tone="indigo"
            />
          </div>

          <div className="overview-grid sw-overview-grid">
            <section className="campaign-card">
              <div className="card-heading">
                <div>
                  <h2>Campaign overview</h2>
                  <p>Recent campaigns sorted by start date.</p>
                </div>
                <Link className="text-link" href="/campaigns/performance">
                  View all <ArrowRight size={13} />
                </Link>
              </div>
              <DataTable
                columns={columns}
                rows={campaigns.slice(0, 5)}
                getRowKey={(item) => item.id}
                emptyTitle="No campaigns yet"
                emptyDescription="Create your first campaign to get started."
              />
            </section>

            <section className="panel sw-activity-panel">
              <div className="card-heading">
                <div>
                  <h2>Recent activity</h2>
                  <p>Latest schedules and workspace status.</p>
                </div>
                <Link className="text-link" href="/ai-studio">
                  <Sparkles size={13} /> AI Studio
                </Link>
              </div>

              {recentActivity.length === 0 ? (
                <EmptyState
                  title="Nothing recent"
                  description="Campaign updates will appear here once you add campaigns."
                />
              ) : (
                <ul className="sw-activity-list">
                  {recentActivity.map((item) => (
                    <li key={item.id}>
                      <Link href={item.href} className="sw-activity-item">
                        <span className={`sw-activity-dot ${item.tone}`} aria-hidden="true" />
                        <div className="sw-activity-copy">
                          <strong>{item.title}</strong>
                          <span>{item.detail}</span>
                        </div>
                        <ArrowRight size={14} className="sw-activity-arrow" aria-hidden="true" />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </div>
      )}
    </main>
  );
}
