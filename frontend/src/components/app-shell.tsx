"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion, useReducedMotion } from "framer-motion";
import { Activity, Bell, ChevronDown, LayoutDashboard, Menu, MoreHorizontal, Sparkles, Users, X } from "lucide-react";
import { SearchBar } from "@/components/ui/search-bar";

const primaryLinks = [
  { label: "Overview", href: "/dashboard", icon: LayoutDashboard, matches: ["/dashboard"] },
  { label: "Campaigns", href: "/campaigns/performance", icon: Activity, badge: "12", matches: ["/campaigns"] },
  { label: "Creators", href: "/creators", icon: Users, matches: ["/creators"] },
  { label: "AI Studio", href: "/ai-studio", icon: Sparkles, matches: ["/ai-studio", "/ai-recommendations", "/risk-analysis", "/budget-optimization"] },
];

function Brand() {
  return <div className="brand"><div className="brand-mark"><span /><span /><span /></div><span>spendwise<span className="brand-ai">.ai</span></span></div>;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [pointerInside, setPointerInside] = useState(false);
  const [keyboardFocusWithin, setKeyboardFocusWithin] = useState(false);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const wasMobileOpen = useRef(false);
  const interactionMode = useRef<"pointer" | "keyboard">("pointer");
  const desktopExpanded = pointerInside || keyboardFocusWithin;
  const reduceMotion = useReducedMotion();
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

  // The public marketing page has its own navigation and stays outside the workbench shell.
  if (pathname === "/") return <>{children}</>;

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
    {mobileOpen && <button className="mobile-scrim" onClick={() => setMobileOpen(false)} aria-label="Close navigation" tabIndex={-1} />}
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
      <div className="sidebar-top"><Brand /><button ref={closeButtonRef} className="icon-button sidebar-close" onClick={() => setMobileOpen(false)} aria-label="Close menu"><X size={20} /></button></div>
      <div className="workspace-switch" aria-label="Northstar Studio, Pro workspace"><span className="workspace-avatar" aria-hidden="true">N</span><span className="workspace-copy"><strong>Northstar Studio</strong><small>Pro workspace</small></span><ChevronDown size={15} aria-hidden="true" /></div>
      <nav className="sidebar-navigation" aria-label="Main navigation">
        {primaryLinks.map(({ label, href, icon: Icon, badge, matches }) => {
          const active = matches.some((match) => match === "/" ? pathname === "/" : pathname.startsWith(match));
          return <Link key={label} href={href} onClick={collapseAfterNavigation} className={`nav-link ${active ? "active" : ""}`} aria-label={label} aria-current={active ? "page" : undefined} data-tooltip={label} title={label}><Icon size={19} strokeWidth={1.8} aria-hidden="true" /><span className="nav-link-label">{label}</span>{badge && <span className="nav-badge">{badge}</span>}</Link>;
        })}
      </nav>
      <div className="sidebar-bottom"><div className="profile-row"><div className="profile-avatar" aria-label="Jordan Lee">JL</div><div className="profile-copy"><strong>Jordan Lee</strong><small>jordan@northstar.co</small></div><MoreHorizontal size={18} aria-hidden="true" /></div></div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div className="topbar-left"><button ref={menuButtonRef} className="icon-button menu-button" onClick={() => setMobileOpen(true)} aria-label="Open navigation" aria-expanded={mobileOpen} aria-controls="workspace-sidebar"><Menu size={21} /></button><div className="breadcrumb"><span>Workspace</span><span className="breadcrumb-slash">/</span><strong>{pageNames[pathname] ?? "Workspace"}</strong></div></div><div className="topbar-actions"><SearchBar /><button className="icon-button notification-button" aria-label="Notifications"><Bell size={18} /><i /></button><div className="header-divider" /><div className="header-profile"><span className="profile-avatar small">JL</span><span className="header-name">Jordan Lee</span><ChevronDown size={14} /></div></div></header>
      <motion.div key={pathname} className="route-motion-content" initial={reduceMotion ? false : { opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: reduceMotion ? 0 : 0.24, ease: "easeOut" }}>{children}</motion.div>
    </div>
  </div>;
}
