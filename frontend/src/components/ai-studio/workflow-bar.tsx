"use client";

import { useEffect } from "react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { CreditCard, FolderKanban, RefreshCw, SearchCheck, ShieldAlert, Telescope, X } from "lucide-react";
import { formatDateShort, formatUsd } from "@/lib/workbench-utils";
import { useWorkflow } from "@/components/workflow/workflow-context";

const JOURNEY_STEPS = [
  { step: "1", label: "Campaign", subtitle: "Manage", href: "/campaigns/performance", match: "/campaigns", icon: FolderKanban },
  { step: "2", label: "Discover", subtitle: "Influencer Intel", href: "/ai-studio/influencer-intel", match: "/ai-studio/influencer-intel", icon: SearchCheck },
  { step: "3", label: "Trends & Strategy", subtitle: "Trend Scout", href: "/ai-studio/trend-scout", match: "/ai-studio/trend-scout", icon: Telescope },
  { step: "4", label: "Audit", subtitle: "Campaign Auditor", href: "/ai-studio/campaign-auditor", match: "/ai-studio/campaign-auditor", icon: ShieldAlert },
  { step: "5", label: "Optimize", subtitle: "Budget Optimization", href: "/ai-studio/budget-optimization", match: "/ai-studio/budget-optimization", icon: CreditCard },
];

export function WorkflowBar() {
  const pathname = usePathname().replace(/\/+$/, "") || "/";
  const searchParams = useSearchParams();
  const {
    hydrated,
    loadingData,
    campaigns,
    activeCampaignId,
    activeCampaign,
    selectedCreatorIds,
    setActiveCampaignId,
    setSelectedCreatorIds,
    loadParticipationsIntoSelection,
    clearWorkflow,
    refreshSharedData,
  } = useWorkflow();

  // Keep shared context in sync when entering AI Studio with query params.
  useEffect(() => {
    if (!hydrated) return;
    const qpCampaign = searchParams.get("campaign_id");
    const qpCreators = searchParams.get("creators");
    if (qpCampaign && qpCampaign !== activeCampaignId) {
      setActiveCampaignId(qpCampaign);
    }
    if (qpCreators) {
      const ids = qpCreators.split(",").map((s) => s.trim()).filter(Boolean);
      if (ids.length > 0) setSelectedCreatorIds(ids);
    }
  }, [hydrated, searchParams, activeCampaignId, setActiveCampaignId, setSelectedCreatorIds]);

  useEffect(() => {
    if (!hydrated) return;
    if (campaigns.length === 0 && !loadingData) {
      void refreshSharedData();
    }
  }, [hydrated, campaigns.length, loadingData, refreshSharedData]);

  async function handleCampaignChange(nextId: string) {
    setActiveCampaignId(nextId);
    if (nextId && selectedCreatorIds.length === 0) {
      await loadParticipationsIntoSelection(nextId);
    }
  }

  return (
    <section className="sw-workflow-bar" aria-label="AI Studio workflow navigation">
      <nav className="sw-journey-steps sw-journey-unified" aria-label="Workflow steps">
        {JOURNEY_STEPS.map(({ step, label, subtitle, href, match, icon: Icon }) => {
          const isCurrent = pathname === match;
          return (
            <Link
              key={href}
              href={href}
              className={`sw-journey-step sw-journey-item${isCurrent ? " active" : ""}`}
              aria-current={isCurrent ? "page" : undefined}
              title={`${step}. ${label} (${subtitle})`}
            >
              <span className="sw-step-num" aria-hidden="true">{step}</span>
              <Icon size={15} strokeWidth={1.8} aria-hidden="true" />
              <span className="sw-journey-text">
                <strong>{label}</strong>
                <small>{subtitle}</small>
              </span>
            </Link>
          );
        })}
      </nav>

      <div className="sw-workflow-top sw-workflow-context-row">
        <div className="sw-workflow-context">
          <label className="sw-workflow-select-label" htmlFor="sw-active-campaign">
            Active campaign
          </label>
          <select
            id="sw-active-campaign"
            className="sw-workflow-select"
            value={activeCampaignId}
            onChange={(e) => void handleCampaignChange(e.target.value)}
            disabled={loadingData && campaigns.length === 0}
          >
            <option value="">No campaign selected (standalone)</option>
            {campaigns.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} · {formatUsd(c.budget_usd)} · {c.status}
              </option>
            ))}
          </select>
        </div>

        <div className="sw-workflow-pills">
          {activeCampaign && (
            <span className="chip">
              {activeCampaign.target_category} · {formatDateShort(activeCampaign.start_date)} – {formatDateShort(activeCampaign.end_date)}
            </span>
          )}
          <Link
            href="/ai-studio/influencer-intel"
            className="chip sw-chip-link"
            title="Review or update your shortlisted creators"
          >
            {selectedCreatorIds.length} creator{selectedCreatorIds.length === 1 ? "" : "s"} selected
          </Link>
          <button
            type="button"
            className="ghost-button btn-sm"
            onClick={() => void refreshSharedData()}
            disabled={loadingData}
            title="Refresh shared workspace data"
            aria-label="Refresh shared workspace data"
          >
            <RefreshCw size={13} />
          </button>
          {(activeCampaignId || selectedCreatorIds.length > 0) && (
            <button
              type="button"
              className="ghost-button btn-sm"
              onClick={clearWorkflow}
              title="Clear active campaign and creator selection"
            >
              <X size={13} /> Clear
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
