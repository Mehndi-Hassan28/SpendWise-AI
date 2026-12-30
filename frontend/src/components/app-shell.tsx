"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  CreditCard,
  LayoutDashboard,
  Menu,
  PlusCircle,
  ShieldCheck,
  Sparkles,
  Users,
  X,
} from "lucide-react";
import { API_BASE_URL, getHealth, getReady, listCampaigns } from "@/lib/api";

type BackendState = "checking" | "online" | "degraded" | "offline";

const workspaceLinks = [
  { label: "Dashboard", href: "/", icon: LayoutDashboard },
  { label: "Campaigns", href: "/campaigns/performance", icon: Activity },
  { label: "New Campaign", href: "/campaigns/new", icon: PlusCircle },
  { label: "Creators", href: "/creators", icon: Users },
];

const intelligenceLinks = [
  { label: "Risk & ML", href: "/risk-analysis", icon: ShieldCheck },
  { label: "Budget Optimizer", href: "/budget-optimization", icon: CreditCard },
  { label: "AI Workbench", href: "/ai-recommendations", icon: Sparkles },
];

function Brand() {
  return (
    <Link href="/" className="brand">
      <div className="brand-mark">
        <span />
        <span />
        <span />
      </div>
      <span>
        spendwise<span className="brand-ai">.ai</span>
      </span>
    </Link>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [backendState, setBackendState] = useState<BackendState>("checking");
  const [campaignCount, setCampaignCount] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    async function probe() {
      try {
        await getHealth();
        try {
          await getReady();
          if (active) setBackendState("online");
        } catch {
          if (active) setBackendState("degraded");
        }
        try {
          const page = await listCampaigns({ limit: 1 });
          if (active) setCampaignCount(page.total);
        } catch {
          if (active) setCampaignCount(null);
        }
      } catch {
        if (active) setBackendState("offline");
      }
    }
    void probe();
    return () => {
      active = false;
    };
  }, [pathname]);

  const statusLabel: Record<BackendState, string> = {
    checking: "Checking API…",
    online: "API Connected",
    degraded: "API Degraded",
    offline: "API Offline",
  };

  const renderLinks = (items: typeof workspaceLinks) =>
    items.map(({ label, href, icon: Icon }) => {
      const active = pathname === href;
      const badge = href === "/campaigns/performance" && campaignCount !== null ? String(campaignCount) : null;
      return (
        <Link
          key={href}
          href={href}
          onClick={() => setOpen(false)}
          className={`nav-link ${active ? "active" : ""}`}
        >
          <Icon size={17} strokeWidth={1.8} />
          <span>{label}</span>
          {badge !== null && <span className="nav-badge">{badge}</span>}
        </Link>
      );
    });

  const crumb =
    pathname === "/"
      ? "Dashboard"
      : pathname
          .split("/")
          .filter(Boolean)
          .map((part) => part.replaceAll("-", " "))
          .join(" / ");

  return (
    <div className="app-shell">
      {open && (
        <button
          type="button"
          className="mobile-scrim"
          onClick={() => setOpen(false)}
          aria-label="Close navigation"
        />
      )}
      <aside className={`sidebar ${open ? "sidebar-open" : ""}`}>
        <div className="sidebar-top">
          <Brand />
          <button
            type="button"
            className="icon-button sidebar-close"
            onClick={() => setOpen(false)}
            aria-label="Close menu"
          >
            <X size={18} />
          </button>
        </div>

        <div className="workspace-switch">
          <span className="workspace-avatar">SW</span>
          <span className="workspace-copy">
            <strong>SpendWise Workbench</strong>
            <small>M6 Decision Suite</small>
          </span>
        </div>

        <div className="nav-section">
          <span className="nav-caption">Workspace</span>
          {renderLinks(workspaceLinks)}
        </div>

        <div className="nav-section">
          <span className="nav-caption">Intelligence</span>
          {renderLinks(intelligenceLinks)}
        </div>

        <div className="sidebar-bottom">
          <div className="backend-status-card" role="status">
            <span className={`status-dot ${backendState === "checking" ? "" : backendState}`} />
            <div>
              <strong>{statusLabel[backendState]}</strong>
              <p>{API_BASE_URL}</p>
            </div>
          </div>
        </div>
      </aside>

      <div className="main-shell">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-button menu-button"
              onClick={() => setOpen(true)}
              aria-label="Open navigation"
            >
              <Menu size={20} />
            </button>
            <div className="breadcrumb">
              <span>SpendWise-AI</span>
              <span className="breadcrumb-slash">/</span>
              <strong>{crumb}</strong>
            </div>
          </div>
          <div className="topbar-actions">
            <span className={`prov-badge ${backendState === "online" ? "prov-live" : "prov-preliminary"}`}>
              {statusLabel[backendState]}
            </span>
          </div>
        </header>
        {children}
      </div>
    </div>
  );
}
