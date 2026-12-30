"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, Bell, ChevronDown, CircleHelp, Compass, CreditCard, LayoutDashboard, Menu, MoreHorizontal, Search, ShieldCheck, Sparkles, Users, X } from "lucide-react";
import { SearchBar } from "@/components/ui/search-bar";

const workspaceLinks = [
  { label: "Dashboard", href: "/", icon: LayoutDashboard },
  { label: "Campaigns", href: "/campaigns/performance", icon: Activity, badge: "12" },
  { label: "Creators", href: "/creators", icon: Users },
  { label: "Trend Scout", href: "/ai-recommendations?agent=trend-scout", icon: Compass },
];
const intelligenceLinks = [
  { label: "Influencer Intel", href: "/ai-recommendations?agent=influencer-intel", icon: Search },
  { label: "Campaign Auditor", href: "/risk-analysis", icon: ShieldCheck },
  { label: "Spending Plan", href: "/budget-optimization", icon: CreditCard },
];

function Brand() {
  return <div className="brand"><div className="brand-mark"><span /><span /><span /></div><span>spendwise<span className="brand-ai">.ai</span></span></div>;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const allLinks = [...workspaceLinks, ...intelligenceLinks, { label: "AI Assistant", href: "/ai-recommendations", icon: Sparkles }];
  const activeHref = pathname === "/campaigns/new" ? "/campaigns/performance" : pathname;
  const links = (items: typeof workspaceLinks) => items.map(({ label, href, icon: Icon, badge }) => {
    const active = activeHref === href || (href === "/ai-recommendations" && pathname === href);
    return <Link key={label} href={href} onClick={() => setOpen(false)} className={`nav-link ${active ? "active" : ""}`}><Icon size={18} strokeWidth={1.8} /><span>{label}</span>{badge && <span className="nav-badge">{badge}</span>}</Link>;
  });
  const assistant = allLinks[allLinks.length - 1];
  const AssistantIcon = assistant.icon;
  return <div className="app-shell">
    {open && <button className="mobile-scrim" onClick={() => setOpen(false)} aria-label="Close navigation" />}
    <aside className={`sidebar ${open ? "sidebar-open" : ""}`}>
      <div className="sidebar-top"><Brand /><button className="icon-button sidebar-close" onClick={() => setOpen(false)} aria-label="Close menu"><X size={20} /></button></div>
      <div className="workspace-switch"><span className="workspace-avatar">N</span><span className="workspace-copy"><strong>Northstar Studio</strong><small>Pro workspace</small></span><ChevronDown size={15} /></div>
      <div className="nav-section"><span className="nav-caption">WORKSPACE</span>{links(workspaceLinks)}</div>
      <div className="nav-section intelligence-section"><span className="nav-caption">INTELLIGENCE</span>{links(intelligenceLinks)}</div>
      <Link href={assistant.href} onClick={() => setOpen(false)} className={`nav-link assistant-link ${pathname === assistant.href ? "active" : ""}`}><AssistantIcon size={18} strokeWidth={1.8} /><span>AI Assistant</span><span className="ai-status" /></Link>
      <div className="sidebar-bottom"><div className="help-card"><div className="help-icon"><CircleHelp size={17} /></div><div><strong>Need a hand?</strong><p>Explore the help center</p></div></div><div className="profile-row"><div className="profile-avatar">JL</div><div className="profile-copy"><strong>Jordan Lee</strong><small>jordan@northstar.co</small></div><MoreHorizontal size={18} /></div></div>
    </aside>
    <div className="main-shell"><header className="topbar"><div className="topbar-left"><button className="icon-button menu-button" onClick={() => setOpen(true)} aria-label="Open navigation"><Menu size={21} /></button><div className="breadcrumb"><span>Workspace</span><span className="breadcrumb-slash">/</span><strong>{pathname === "/" ? "Dashboard" : pathname.split("/").filter(Boolean).at(-1)?.replaceAll("-", " ")}</strong></div></div><div className="topbar-actions"><SearchBar /><button className="icon-button notification-button" aria-label="Notifications"><Bell size={18} /><i /></button><div className="header-divider" /><div className="header-profile"><span className="profile-avatar small">JL</span><span className="header-name">Jordan Lee</span><ChevronDown size={14} /></div></div></header>{children}</div>
  </div>;
}
