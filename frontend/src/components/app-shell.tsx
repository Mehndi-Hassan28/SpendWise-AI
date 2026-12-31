"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion, useReducedMotion } from "framer-motion";
import { Activity, Bell, ChevronDown, LayoutDashboard, LogIn, LogOut, Menu, MoreHorizontal, Sparkles, Users, X } from "lucide-react";
import { API_BASE_URL, getHealth, getReady, listCampaigns } from "@/lib/api";
import { useAuth } from "@/components/auth/auth-context";
import { SearchBar } from "@/components/ui/search-bar";

type BackendState = "checking" | "online" | "degraded" | "offline";

const primaryLinks = [
  { label: "Overview", href: "/dashboard", icon: LayoutDashboard, matches: ["/dashboard"] },
  { label: "Campaigns", href: "/campaigns/performance", icon: Activity, matches: ["/campaigns"] },
  { label: "Creators", href: "/creators", icon: Users, matches: ["/creators"] },
  { label: "AI Studio", href: "/ai-studio", icon: Sparkles, matches: ["/ai-studio", "/ai-recommendations", "/risk-analysis", "/budget-optimization"] },
];

function Brand() {
  return <Link href="/" className="brand" aria-label="SpendWise-AI home"><div className="brand-mark"><span /><span /><span /></div><span>spendwise<span className="brand-ai">.ai</span></span></Link>;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [pointerInside, setPointerInside] = useState(false);
  const [keyboardFocusWithin, setKeyboardFocusWithin] = useState(false);
  const [backendState, setBackendState] = useState<BackendState>("checking");
  const [campaignCount, setCampaignCount] = useState<number | null>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const wasMobileOpen = useRef(false);
  const interactionMode = useRef<"pointer" | "keyboard">("pointer");
  const reduceMotion = useReducedMotion();
  const desktopExpanded = pointerInside || keyboardFocusWithin;
  const pageNames: Record<string, string> = {
    "/dashboard": "Overview",
    "/campaigns/performance": "Campaigns",
    "/campaigns/new": "Create campaign",
    "/creators": "Creators",
    "/ai-studio": "AI Studio",
    "/ai-studio/trend-scout": "Trend Scout",
    "/ai-studio/influencer-intel": "Influencer Intel",
    "/ai-studio/campaign-auditor": "Campaign Auditor",
    "/ai-studio/budget-optimization": "Budget Optimization",
    "/ai-recommendations": "AI Recommendations",
    "/risk-analysis": "Campaign Auditor",
    "/budget-optimization": "Budget Optimization",
  };
  const statusLabel: Record<BackendState, string> = {
    checking: "Checking API…",
    online: "API Connected",
    degraded: "API Degraded",
    offline: "API Offline",
  };

  useEffect(() => {
    if (mobileOpen) closeButtonRef.current?.focus();
    else if (wasMobileOpen.current) menuButtonRef.current?.focus();
    wasMobileOpen.current = mobileOpen;
  }, [mobileOpen]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Tab") interactionMode.current = "keyboard";
      if (event.key === "Escape") {
        setMobileOpen(false);
        setPointerInside(false);
        setKeyboardFocusWithin(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    setMobileOpen(false);
    setPointerInside(false);
    setKeyboardFocusWithin(false);
  }, [pathname]);

  useEffect(() => {
    if (pathname === "/" || pathname === "/login" || pathname === "/register") return;
    let active = true;
    async function probe() {
      setBackendState("checking");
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
    return () => { active = false; };
  }, [pathname, user]);

  // Public marketing and auth pages stay outside the workbench sidebar shell.
  if (pathname === "/" || pathname === "/login" || pathname === "/register") return <>{children}</>;

  const canHover = () => window.matchMedia("(min-width: 761px) and (hover: hover) and (pointer: fine)").matches;
  const closeAfterPointerExit = (event: React.PointerEvent<HTMLElement>) => {
    if (event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget)) return;
    setPointerInside(false);
  };
  const collapseAfterNavigation = () => {
    setPointerInside(false);
    setKeyboardFocusWithin(false);
    setMobileOpen(false);
  };

  return <div className="app-shell">
    {mobileOpen && <button type="button" className="mobile-scrim" onClick={() => setMobileOpen(false)} aria-label="Close navigation" tabIndex={-1} />}
    <aside
      id="workspace-sidebar"
      className={`sidebar${desktopExpanded || mobileOpen ? " sidebar-expanded" : ""}${mobileOpen ? " sidebar-mobile-open" : ""}`}
      aria-label="Workspace navigation"
      onPointerEnter={(event) => { if (canHover() && event.pointerType === "mouse") { interactionMode.current = "pointer"; setPointerInside(true); } }}
      onPointerLeave={(event) => { if (event.pointerType === "mouse") closeAfterPointerExit(event); }}
      onPointerDownCapture={() => { interactionMode.current = "pointer"; }}
      onFocusCapture={() => { if (interactionMode.current === "keyboard" && window.matchMedia("(min-width: 761px)").matches) setKeyboardFocusWithin(true); }}
      onBlurCapture={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setKeyboardFocusWithin(false); }}
    >
      <div className="sidebar-top"><Brand /><button ref={closeButtonRef} type="button" className="icon-button sidebar-close" onClick={() => setMobileOpen(false)} aria-label="Close menu"><X size={20} /></button></div>
      <div className="workspace-switch" aria-label="SpendWise Workbench, M6 Decision Suite"><span className="workspace-avatar" aria-hidden="true">SW</span><span className="workspace-copy"><strong>SpendWise Workbench</strong><small>M6 Decision Suite</small></span></div>
      <nav className="sidebar-navigation" aria-label="Main navigation">
        {primaryLinks.map(({ label, href, icon: Icon, matches }) => {
          const active = matches.some((match) => pathname === match || pathname.startsWith(`${match}/`));
          const badge = href === "/campaigns/performance" && campaignCount !== null ? String(campaignCount) : null;
          return <Link key={href} href={href} onClick={collapseAfterNavigation} className={`nav-link ${active ? "active" : ""}`} aria-label={label} aria-current={active ? "page" : undefined} data-tooltip={label} title={label}><Icon size={19} strokeWidth={1.8} aria-hidden="true" /><span className="nav-link-label">{label}</span>{badge !== null && <span className="nav-badge">{badge}</span>}</Link>;
        })}
      </nav>
      <div className="sidebar-bottom"><div className="profile-row"><div className="profile-avatar" aria-label="SpendWise account">SW</div><div className="profile-copy"><strong>SpendWise Workbench</strong><small>{statusLabel[backendState]}</small></div><MoreHorizontal size={18} aria-hidden="true" /></div></div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div className="topbar-left"><button ref={menuButtonRef} type="button" className="icon-button menu-button" onClick={() => setMobileOpen(true)} aria-label="Open navigation" aria-expanded={mobileOpen} aria-controls="workspace-sidebar"><Menu size={21} /></button><div className="breadcrumb"><span>SpendWise-AI</span><span className="breadcrumb-slash">/</span><strong>{pageNames[pathname] ?? pathname.split("/").filter(Boolean).at(-1)?.replaceAll("-", " ") ?? "Workspace"}</strong></div></div><div className="topbar-actions"><SearchBar /><span className={`prov-badge ${backendState === "online" ? "prov-live" : "prov-preliminary"}`} title={API_BASE_URL} role="status">{statusLabel[backendState]}</span><button className="icon-button notification-button" aria-label="Notifications"><Bell size={18} /><i /></button><div className="header-divider" />{user ? <button type="button" className="secondary-button btn-sm" onClick={() => void logout()} title={`Signed in as ${user.email}`}><LogOut size={13} /> Sign out</button> : <Link className="secondary-button btn-sm" href="/login"><LogIn size={13} /> Sign in</Link>}<div className="header-profile"><span className="profile-avatar small">{user ? user.full_name.slice(0, 2).toUpperCase() : "SW"}</span><span className="header-name">{user ? user.full_name : "SpendWise"}</span><ChevronDown size={14} /></div></div></header>
      <motion.div key={pathname} className="route-motion-content" initial={reduceMotion ? false : { opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: reduceMotion ? 0 : 0.24, ease: "easeOut" }}>{children}</motion.div>
    </div>
  </div>;
}
