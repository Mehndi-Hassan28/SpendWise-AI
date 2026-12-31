import Link from "next/link";
import { ArrowDown, ArrowRight, ArrowUpRight, Check, CircleHelp, CircleDollarSign, Gauge, ScanSearch, ShieldCheck, Sparkles, Users, Waves } from "lucide-react";
import { MotionReveal } from "./motion-reveal";

const agents = [
  { title: "Trend Scout", slug: "trend-scout", number: "01", icon: Waves, copy: "Surface emerging topics and audience signals worth exploring before they become yesterday’s conversation.", detail: "Trend discovery" },
  { title: "Influencer Intel", slug: "influencer-intel", number: "02", icon: Users, copy: "Bring creator context and preliminary performance predictions into a clearer investment view.", detail: "Creator intelligence" },
  { title: "Campaign Auditor", slug: "campaign-auditor", number: "03", icon: ShieldCheck, copy: "Review available risk signals and unusual patterns before committing campaign spend.", detail: "Risk assessment" },
];

const workflow = [
  { number: "01", title: "Set the brief", copy: "Describe the campaign and define its budget and creator requirements.", icon: CircleHelp },
  { number: "02", title: "Explore signals", copy: "Review trend context and creator information available to the workspace.", icon: Waves },
  { number: "03", title: "Predict & assess", copy: "Run preliminary performance prediction and campaign risk assessment.", icon: Gauge },
  { number: "04", title: "Optimise spend", copy: "Compare feasible creator combinations under the campaign constraints.", icon: CircleDollarSign },
  { number: "05", title: "Review the why", copy: "Read recommendations grounded in the returned workflow results.", icon: ScanSearch },
  { number: "06", title: "Decide with context", copy: "Use the analysis to support a human-reviewed campaign decision.", icon: Check },
];

export function ChallengeSection() {
  return <section className="landing-challenges landing-section" id="about">
    <div className="landing-container">
      <MotionReveal className="landing-section-heading landing-heading-row"><div><span className="landing-eyebrow">A MORE CONSIDERED APPROACH</span><h2>Creator marketing<br /><em>deserves better decisions.</em></h2></div><p>Strong campaigns take more than a shortlist and a spreadsheet. SpendWise-AI brings the signals, constraints and trade-offs into one place.</p></MotionReveal>
      <div className="challenge-grid">
        <MotionReveal delay={0.03}><article className="challenge-card"><span className="challenge-index">01 <i /></span><div className="challenge-mark challenge-mark-ring"><span /></div><h3>Performance is uncertain.</h3><p>Creator results vary. Preliminary predictions can help teams think through expected outcomes before launch.</p><span className="challenge-foot">Make the assumptions visible</span></article></MotionReveal>
        <MotionReveal delay={0.1}><article className="challenge-card"><span className="challenge-index">02 <i /></span><div className="challenge-mark challenge-mark-lines"><span /><span /><span /></div><h3>Signals are easy to miss.</h3><p>Audience patterns, emerging topics and unusual engagement can be difficult to assess in separate tools.</p><span className="challenge-foot">Bring context together</span></article></MotionReveal>
        <MotionReveal delay={0.17}><article className="challenge-card"><span className="challenge-index">03 <i /></span><div className="challenge-mark challenge-mark-blocks"><span /><span /><span /></div><h3>Budgets need a rationale.</h3><p>Creator fees and campaign limits shape the plan. A recommendation should show the constraints behind it.</p><span className="challenge-foot">Plan within real limits</span></article></MotionReveal>
      </div>
    </div>
  </section>;
}

export function AgentSection() {
  return <section className="landing-agents landing-section" id="features">
    <div className="landing-container">
      <MotionReveal className="landing-section-heading"><span className="landing-eyebrow">THREE SPECIALIST LENSES</span><h2>Intelligence with a<br /><em>clear point of view.</em></h2><p>Purpose-built tools support the way your team explores creators and campaigns.</p></MotionReveal>
      <div className="agent-card-grid">{agents.map(({ title, slug, number, icon: Icon, copy, detail }, index) => <MotionReveal key={slug} delay={index * 0.08}><Link className={`agent-card agent-card-${slug}`} href={`/ai-studio/${slug}`}><div className="agent-card-top"><span className="agent-card-icon"><Icon size={20} strokeWidth={1.7} /></span><span className="agent-card-number">{number} / 03</span></div><div className="agent-card-art" aria-hidden="true"><span className="agent-art-orbit" /><span className="agent-art-core"><i /></span><span className="agent-art-point" /></div><span className="agent-card-detail">{detail}</span><h3>{title}</h3><p>{copy}</p><span className="agent-card-link">Explore this lens <ArrowUpRight size={15} /></span></Link></MotionReveal>)}</div>
    </div>
  </section>;
}

export function WorkflowSection() {
  return <section className="landing-workflow landing-section" id="workflow">
    <div className="landing-container">
      <MotionReveal className="workflow-intro"><span className="landing-eyebrow">FROM BRIEF TO DECISION</span><h2>A thoughtful process,<br /><em>at every step.</em></h2><p>Each stage adds useful context while keeping predictions, risk and optimisation as distinct parts of the analysis.</p><Link className="landing-text-link" href="/dashboard">Explore the platform <ArrowRight size={16} /></Link></MotionReveal>
      <div className="workflow-grid">{workflow.map(({ number, title, copy, icon: Icon }, index) => <MotionReveal key={number} delay={(index % 3) * 0.06}><article className="workflow-step"><span className="workflow-step-number">{number}</span><span className="workflow-step-icon"><Icon size={18} /></span><h3>{title}</h3><p>{copy}</p>{index < workflow.length - 1 && <span className="workflow-connector" aria-hidden="true"><i /></span>}</article></MotionReveal>)}</div>
    </div>
  </section>;
}

export function OptimisationSection() {
  return <section className="landing-optimisation landing-section" id="product">
    <div className="landing-container optimisation-layout">
      <MotionReveal className="optimisation-copy"><span className="landing-eyebrow">A CLEARER PLAN</span><h2>Make every campaign budget work <em>smarter.</em></h2><p>Explore creator combinations and allocations against campaign constraints, with predicted outcomes and risk context where the services support them.</p><ul><li><Check size={15} /> Respect campaign and creator budget limits</li><li><Check size={15} /> Compare objective-led allocation scenarios</li><li><Check size={15} /> Review predicted outcomes with provenance</li></ul><Link className="landing-button landing-button-ivory" href="/ai-studio/budget-optimization">Explore budget optimisation <ArrowRight size={16} /></Link></MotionReveal>
      <MotionReveal className="allocation-window-wrap" delay={0.08}><div className="allocation-window"><div className="allocation-window-top"><div className="allocation-window-brand"><span className="mini-brand-mark"><i /><i /><i /></span><span>Campaign planner</span></div><span className="preview-status"><i /> ILLUSTRATIVE PREVIEW</span></div><div className="allocation-window-title"><div><span className="allocation-overline">SUMMER CAMPAIGN / PLANNING</span><h3>Allocation overview</h3></div><span className="allocation-menu">•••</span></div><div className="allocation-summary"><div><span>Planning budget</span><strong>$25,000</strong></div><div><span>Creator shortlist</span><strong>04 <small>sample profiles</small></strong></div><div><span>Scenario</span><strong>Expected engagement</strong></div></div><div className="allocation-chart"><div className="allocation-chart-label"><span>Illustrative allocation</span><span>USD</span></div><div className="allocation-stacked"><i /><i /><i /><i /></div><div className="allocation-legend"><span><i />Creator A <b>$8,000</b></span><span><i />Creator B <b>$6,500</b></span><span><i />Creator C <b>$5,000</b></span><span><i />Unallocated <b>$5,500</b></span></div></div><div className="allocation-window-note"><Sparkles size={15} /><span><strong>Review the trade-offs.</strong> Sample values shown for illustration; not a live recommendation.</span></div></div><p className="allocation-caption">A preview of the planning experience · Synthetic example</p></MotionReveal>
    </div>
  </section>;
}

export function ExplanationSection() {
  return <section className="landing-explain landing-section">
    <div className="landing-container explain-layout"><MotionReveal className="explain-copy"><span className="landing-eyebrow">DECISIONS YOU CAN REVIEW</span><h2>Understand every recommendation.</h2><p>SpendWise-AI keeps the evidence visible so a person can review the assumptions, compare alternatives and decide what to do next.</p><Link className="landing-text-link" href="/ai-studio">Explore AI Studio <ArrowRight size={16} /></Link></MotionReveal><MotionReveal className="explain-list" delay={0.08}><div><span className="explain-list-icon"><Users size={17} /></span><p><strong>Why a creator was selected</strong><small>See the predicted contribution and profile facts available to the workflow.</small></p><span className="explain-list-no">01</span></div><div><span className="explain-list-icon"><ShieldCheck size={17} /></span><p><strong>Which risks were identified</strong><small>Review returned risk signals and their available context.</small></p><span className="explain-list-no">02</span></div><div><span className="explain-list-icon"><CircleDollarSign size={17} /></span><p><strong>How the budget was allocated</strong><small>Understand allocation amounts, limits and objective.</small></p><span className="explain-list-no">03</span></div><div><span className="explain-list-icon"><ArrowDown size={17} /></span><p><strong>What could be explored next</strong><small>Suggestions stay grounded in the results the workflow actually returned.</small></p><span className="explain-list-no">04</span></div></MotionReveal></div>
  </section>;
}
