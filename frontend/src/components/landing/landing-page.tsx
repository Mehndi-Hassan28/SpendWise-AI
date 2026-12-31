import Link from "next/link";
import { ArrowRight, ArrowUpRight, MoveDownRight } from "lucide-react";
import { LandingNavigation } from "./landing-navigation";
import { HeroVisual } from "./hero-visual";
import { MotionReveal } from "./motion-reveal";
import { AgentSection, ChallengeSection, ExplanationSection, OptimisationSection, WorkflowSection } from "./landing-sections";

function HeroSection() {
  return <section className="landing-hero">
    <div className="landing-container hero-layout">
      <div className="hero-copy"><MotionReveal><span className="landing-eyebrow hero-eyebrow"><i /> CREATOR INVESTMENT INTELLIGENCE</span><h1>Don’t just spend<br />on creators.<br /><em>Invest with intelligence.</em></h1><p>Discover rising trends, predict creator performance, assess campaign risks and optimise every investment with AI-powered intelligence.</p><div className="hero-actions"><Link className="landing-button" href="/dashboard">Explore the platform <ArrowUpRight size={16} /></Link><a className="landing-quiet-link" href="#workflow">See how it works <MoveDownRight size={16} /></a></div><div className="hero-proof"><span className="hero-proof-mark"><i /><i /><i /></span><span>One workspace for more considered creator decisions</span></div></MotionReveal></div>
      <MotionReveal className="hero-visual-reveal" delay={0.12}><HeroVisual /></MotionReveal>
    </div>
    <div className="hero-bottom-note"><span>01 — 06</span><span>From campaign brief to grounded recommendation</span><span>SCROLL TO EXPLORE <MoveDownRight size={13} /></span></div>
  </section>;
}

function FinalCallToAction() {
  return <section className="landing-cta"><div className="landing-container landing-cta-inner"><MotionReveal><span className="landing-eyebrow">YOUR NEXT CAMPAIGN STARTS HERE</span><h2>Build smarter<br /><em>creator campaigns.</em></h2><p>Bring your campaign brief, creator context and budget decisions into one considered workspace.</p><div className="landing-cta-actions"><Link className="landing-button landing-button-ivory" href="/dashboard">Get started <ArrowUpRight size={16} /></Link><Link className="landing-cta-secondary" href="/ai-studio">Explore the platform <ArrowRight size={16} /></Link></div></MotionReveal><div className="cta-monogram" aria-hidden="true"><span className="cta-monogram-orbit" /><span className="cta-monogram-core"><i /><i /><i /></span></div></div></section>;
}

function LandingFooter() {
  return <footer className="landing-footer"><div className="landing-container"><div className="landing-footer-main"><Link className="landing-brand landing-footer-brand" href="/" aria-label="SpendWise AI home"><span className="landing-brand-mark" aria-hidden="true"><i /><i /><i /></span><span>SpendWise<span className="landing-brand-ai">.AI</span></span></Link><p>Thoughtful intelligence for creator investment decisions.</p><Link className="footer-dashboard-link" href="/dashboard">Open workspace <ArrowUpRight size={15} /></Link></div><div className="landing-footer-bottom"><span>© 2026 SpendWise-AI</span><span>Predictions and illustrative examples are not actual campaign outcomes.</span><Link href="/dashboard">Workspace <ArrowRight size={14} /></Link></div></div></footer>;
}

export function LandingPage() {
  return <main className="public-landing"><LandingNavigation /><HeroSection /><ChallengeSection /><AgentSection /><WorkflowSection /><OptimisationSection /><ExplanationSection /><FinalCallToAction /><LandingFooter /></main>;
}
