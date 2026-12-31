"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion, useReducedMotion } from "framer-motion";
import { CreditCard, SearchCheck, ShieldAlert, Telescope } from "lucide-react";

const studioTabs = [
  { label: "Trend Scout", href: "/ai-studio/trend-scout", icon: Telescope },
  { label: "Influencer Intel", href: "/ai-studio/influencer-intel", icon: SearchCheck },
  { label: "Campaign Auditor", href: "/ai-studio/campaign-auditor", icon: ShieldAlert },
  { label: "Budget Optimization", href: "/ai-studio/budget-optimization", icon: CreditCard },
];

export function AIStudioNavigation() {
  const pathname = usePathname().replace(/\/+$/, "") || "/";
  const reduceMotion = useReducedMotion();

  return (
    <nav className="ai-studio-navigation" aria-label="AI Studio tools">
      {studioTabs.map(({ label, href, icon: Icon }) => {
        const active = pathname === href;
        return <Link className={`ai-studio-tab ${active ? "active" : ""}`} href={href} key={href} aria-current={active ? "page" : undefined} aria-label={label}><Icon size={17} strokeWidth={1.8} aria-hidden="true" /><span>{label}</span>{active && <motion.i layoutId="ai-studio-active-tab" aria-hidden="true" transition={reduceMotion ? { duration: 0 } : { type: "spring", stiffness: 380, damping: 34 }} />}</Link>;
      })}
    </nav>
  );
}
