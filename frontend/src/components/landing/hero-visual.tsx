"use client";

import dynamic from "next/dynamic";
import { Activity, Compass, ScanSearch } from "lucide-react";

const HeroSculpture = dynamic(() => import("./hero-sculpture-scene"), {
  ssr: false,
  loading: () => <div className="hero-sculpture-fallback" aria-hidden="true"><span /></div>,
});

export function HeroVisual() {
  return <div className="hero-visual" role="img" aria-label="A sculptural forest-green orb surrounded by three product intelligence markers">
    <div className="hero-visual-halo" />
    <div className="hero-orbit hero-orbit-one" />
    <div className="hero-orbit hero-orbit-two" />
    <div className="hero-canvas"><HeroSculpture /></div>
    <div className="hero-tool-chip hero-tool-trend"><span><Compass size={15} /></span><div><strong>Trend Scout</strong><small>Signals &amp; momentum</small></div></div>
    <div className="hero-tool-chip hero-tool-intel"><span><Activity size={15} /></span><div><strong>Influencer Intel</strong><small>Creator performance</small></div></div>
    <div className="hero-tool-chip hero-tool-audit"><span><ScanSearch size={15} /></span><div><strong>Campaign Auditor</strong><small>Risk &amp; patterns</small></div></div>
    <div className="hero-fact-card hero-fact-top"><span>CAMPAIGN PLANNER</span><strong>One considered view.</strong><small>From brief to budget decision</small></div>
    <div className="hero-fact-card hero-fact-bottom"><span className="hero-fact-dot" /> Grounded recommendations <small>Based on available workflow outputs</small></div>
    <span className="hero-art-caption">INTELLIGENCE, IN BALANCE <i>01 / 03</i></span>
  </div>;
}
