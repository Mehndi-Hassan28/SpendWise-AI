import Link from "next/link";
import { Activity, ArrowRight, ArrowUpRight, DollarSign, Plus, Sparkles, Users } from "lucide-react";
import { CreatorCard } from "@/components/creator-card";
import { ChartCard } from "@/components/ui/chart-card";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { AnimatedFill } from "@/components/ui/animated-fill";
import { AnimatedChartPaths } from "@/components/ui/animated-chart-path";
import { MotionReveal } from "@/components/ui/motion-reveal";
import { PageHeader } from "@/components/ui/page-header";
import { StatCard } from "@/components/ui/stat-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { mockCreators, mockDashboardCampaigns, mockSpendOverviewBars } from "@/data/mock/workbench-data";

function SpendChart() {
  const points = mockSpendOverviewBars.map((value, index) => ({
    x: 12 + (index * 576) / (mockSpendOverviewBars.length - 1),
    y: 136 - value * 1.22,
  }));
  const linePath = points.map(({ x, y }, index) => `${index === 0 ? "M" : "L"}${x},${y}`).join(" ");
  const areaPath = `${linePath} L588,146 L12,146 Z`;

  return (
    <ChartCard className="spend-chart-card" title="Campaign spending" description="Investment trend across your sample workspace" action={<span className="mock-pill"><i />Illustrative</span>}>
      <div className="chart-summary">
        <strong>$48,290</strong>
        <span><ArrowUpRight size={14} />12.8%</span>
        <small>compared with the previous period</small>
      </div>
      <div className="spend-chart" role="img" aria-label="Illustrative campaign spending trend from June 1 to June 30, with a total of 48,290 dollars">
        <div className="chart-y-labels"><span>$60k</span><span>$40k</span><span>$20k</span><span>$0</span></div>
        <svg className="spend-chart-svg" viewBox="0 0 600 150" preserveAspectRatio="none" aria-hidden="true">
          <AnimatedChartPaths linePath={linePath} areaPath={areaPath} lastPoint={points[points.length - 1]} />
        </svg>
      </div>
      <div className="chart-x-labels"><span>Jun 01</span><span>Jun 08</span><span>Jun 15</span><span>Jun 22</span><span>Jun 30</span></div>
      <div className="chart-legend"><span><i className="legend-dot" />Current period</span><span><i className="legend-dot previous" />Sample trend</span></div>
    </ChartCard>
  );
}

function CampaignsCard() {
  const columns: DataTableColumn<(typeof mockDashboardCampaigns)[number]>[] = [
    { key: "campaign", header: "Campaign", cell: (item) => <div className="campaign-cell"><span className={`campaign-logo ${item.color}`}>{item.initials}</span><span className="campaign-name"><strong>{item.name}</strong><small>{item.brand}</small></span></div> },
    { key: "creators", header: "Creators", cell: (item) => <span className="table-muted">{item.creators} partners</span> },
    { key: "spend", header: "Spend", cell: (item) => <><strong>{item.spent}</strong><div className="progress-track" aria-label={`${item.progress}% of sample budget used`}><AnimatedFill percent={item.progress} delay={mockDashboardCampaigns.indexOf(item) * 0.08} /></div></> },
    { key: "status", header: "Status", cell: (item) => <StatusBadge status={item.status} /> },
  ];

  return (
    <section className="campaign-card">
      <div className="card-heading">
        <div><span className="section-kicker">PORTFOLIO</span><h2>Active campaigns</h2><p>At a glance · sample workspace data</p></div>
        <Link className="text-link" href="/campaigns/performance">View all <ArrowRight size={15} /></Link>
      </div>
      <DataTable columns={columns} rows={mockDashboardCampaigns} getRowKey={(item) => item.name} emptyTitle="No campaigns yet" emptyDescription="Campaigns you create will appear here." />
    </section>
  );
}

function InsightCard() {
  return (
    <section className="insight-card">
      <div className="insight-header"><div className="insight-icon"><Sparkles size={17} /></div><span>INVESTMENT INSIGHT</span><span className="insight-new">SAMPLE</span></div>
      <div className="insight-copy">
        <span className="insight-overline">A pattern to explore</span>
        <h2>Your creator mix is working harder.</h2>
        <p>Sample metrics show micro creators driving <strong>2.4× higher engagement</strong> this month. This is an illustrative example, not a verified finding.</p>
      </div>
      <Link className="insight-action" href="/ai-recommendations">Explore recommendations <ArrowRight size={15} /></Link>
      <span className="insight-orbit insight-orbit-one" aria-hidden="true" />
      <span className="insight-orbit insight-orbit-two" aria-hidden="true" />
    </section>
  );
}

function RecentActivity() {
  return (
    <section className="activity-card">
      <div className="card-heading"><div><span className="section-kicker">WORKSPACE LOG</span><h2>Recent activity</h2><p>Illustrative workspace updates</p></div><span className="mock-pill"><i />Sample activity</span></div>
      <ul>
        <li><span className="activity-mark"><Activity size={15} /></span><div><strong>Summer essentials</strong><small>Sample campaign moved to active · 2 hours ago</small></div><span className="activity-kind">Campaign</span></li>
        <li><span className="activity-mark activity-mark-sage"><Users size={15} /></span><div><strong>Creator shortlist updated</strong><small>3 sample creators added · Yesterday</small></div><span className="activity-kind">Creators</span></li>
        <li><span className="activity-mark activity-mark-lime"><DollarSign size={15} /></span><div><strong>Budget review ready</strong><small>Sample spending plan available · Yesterday</small></div><span className="activity-kind">Planning</span></li>
      </ul>
    </section>
  );
}

export function Dashboard() {
  return (
    <main className="dashboard-content dashboard-home">
      <MotionReveal className="dashboard-hero-reveal">
        <PageHeader
          className="dashboard-hero"
          eyebrow="YOUR CREATOR INVESTMENT DESK · SAMPLE WORKSPACE"
          title={<>Good morning, Jordan<span className="hero-period">.</span></>}
          description="A considered view of your creator partnerships, campaign spend, and what to explore next."
          action={<Link className="primary-button hero-button" href="/campaigns/new"><Plus size={17} />New campaign</Link>}
        />
      </MotionReveal>

      <section className="stats-grid" aria-label="Workspace overview">
        <MotionReveal className="stat-reveal" delay={0.03} liftOnHover><StatCard title="Total invested" value="$48,290" countTo={48290} countPrefix="$" change="12.8%" note="vs. last month · sample" icon={DollarSign} tone="indigo" /></MotionReveal>
        <MotionReveal className="stat-reveal" delay={0.08} liftOnHover><StatCard title="Active campaigns" value="12" countTo={12} change="2" note="new this month · sample" icon={Activity} tone="blue" /></MotionReveal>
        <MotionReveal className="stat-reveal" delay={0.13} liftOnHover><StatCard title="Creator partners" value="86" countTo={86} change="18.4%" note="vs. last month · sample" icon={Users} tone="purple" /></MotionReveal>
        <MotionReveal className="stat-reveal" delay={0.18} liftOnHover><StatCard title="Avg. engagement" value="6.84%" countTo={6.84} countSuffix="%" countDecimals={2} change="0.6%" note="vs. last month · sample" icon={Sparkles} tone="mint" /></MotionReveal>
      </section>

      <section className="overview-grid">
        <MotionReveal className="chart-reveal" delay={0.08} liftOnHover><SpendChart /></MotionReveal>
        <MotionReveal className="insight-reveal" delay={0.14}><InsightCard /></MotionReveal>
      </section>

      <section className="lower-grid">
        <MotionReveal className="campaign-reveal" delay={0.05} liftOnHover><CampaignsCard /></MotionReveal>
        <MotionReveal className="creator-reveal" delay={0.1} liftOnHover>
          <section className="creator-card">
            <div className="card-heading"><div><span className="section-kicker">PARTNER SIGNALS</span><h2>Creator performance</h2><p>Sample engagement metrics</p></div><Link className="text-link" href="/creators">Discover <ArrowRight size={15} /></Link></div>
            <div className="creator-list">{mockCreators.slice(0, 3).map((creator) => <CreatorCard key={creator.handle} creator={creator} />)}</div>
            <p className="creator-data-note">Illustrative creator profiles and engagement values · mock data</p>
          </section>
        </MotionReveal>
      </section>

      <MotionReveal className="activity-reveal" delay={0.08} liftOnHover><RecentActivity /></MotionReveal>
      <footer className="dashboard-footer"><span>© 2025 SpendWise-AI</span><span>All figures shown are illustrative sample data</span></footer>
    </main>
  );
}
