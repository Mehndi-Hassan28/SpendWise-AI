import Link from "next/link";
import { Activity, ArrowRight, ArrowUpRight, DollarSign, Plus, Sparkles, Users } from "lucide-react";
import { CreatorCard } from "@/components/creator-card";
import { ChartCard } from "@/components/ui/chart-card";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { PageHeader } from "@/components/ui/page-header";
import { StatCard } from "@/components/ui/stat-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { mockCreators, mockDashboardCampaigns, mockSpendOverviewBars } from "@/data/mock/workbench-data";

function SpendChart() {
  return <ChartCard title="Spend overview" description="Illustrative campaign investment over time" action={<span className="mock-pill">MOCK</span>}><div className="chart-summary"><strong>$48,290</strong><span><ArrowUpRight size={14} /> 12.8%</span><small>vs. previous period · sample</small></div><div className="chart-area"><div className="chart-y-labels"><span>$60k</span><span>$40k</span><span>$20k</span><span>$0</span></div><div className="chart-plot"><div className="chart-grid"><i /><i /><i /><i /></div><div className="bar-row">{mockSpendOverviewBars.map((height, index) => <div className={`chart-bar ${index === 23 ? "highlight" : ""}`} key={index} style={{ height: `${height}%` }} />)}</div></div></div><div className="chart-x-labels"><span>Jun 01</span><span>Jun 08</span><span>Jun 15</span><span>Jun 22</span><span>Jun 30</span></div><div className="chart-legend"><span><i className="legend-dot" />This period</span><span><i className="legend-dot previous" />Previous period</span></div></ChartCard>;
}

function CampaignsCard() {
  const columns: DataTableColumn<(typeof mockDashboardCampaigns)[number]>[] = [
    { key: "campaign", header: "Campaign", cell: (item) => <div className="campaign-cell"><span className={`campaign-logo ${item.color}`}>{item.initials}</span><strong>{item.name}</strong></div> },
    { key: "brand", header: "Brand · creators", cell: (item) => <span className="table-muted">{item.brand} · {item.creators} creators</span> },
    { key: "spend", header: "Spend", cell: (item) => <><strong>{item.spent}</strong><div className="progress-track"><i style={{ width: `${item.progress}%` }} /></div></> },
    { key: "status", header: "Status", cell: (item) => <StatusBadge status={item.status} /> },
  ];
  return <section className="campaign-card"><div className="card-heading"><div><h2>Active campaigns</h2><p>Your campaigns in motion · mock data</p></div><Link className="text-link" href="/campaigns/performance">View all <ArrowRight size={14} /></Link></div><DataTable columns={columns} rows={mockDashboardCampaigns} getRowKey={(item) => item.name} emptyTitle="No campaigns yet" emptyDescription="Campaigns you create will appear here." /></section>;
}

export function Dashboard() {
  return <main className="dashboard-content">
    <PageHeader eyebrow="WORKSPACE OVERVIEW · MOCK DATA" title={<>Good morning, Jordan <span className="wave">✳</span></>} description="Here’s what’s happening with your creator investments." action={<Link className="primary-button" href="/campaigns/new"><Plus size={17} />New campaign</Link>} />
    <div className="stats-grid"><StatCard title="Total spend" value="$48,290" change="12.8%" note="vs. last month · mock" icon={DollarSign} tone="indigo" /><StatCard title="Active campaigns" value="12" change="2" note="new this month · mock" icon={Activity} tone="blue" /><StatCard title="Creator partners" value="86" change="18.4%" note="vs. last month · mock" icon={Users} tone="purple" /><StatCard title="Avg. engagement" value="6.84%" change="0.6%" note="vs. last month · mock" icon={Sparkles} tone="mint" /></div>
    <div className="overview-grid"><SpendChart /><section className="insight-card"><div className="insight-header"><div className="insight-icon"><Sparkles size={17} /></div><span>AI EXPLANATION</span><span className="insight-new">MOCK</span></div><h3>Your creator mix is working harder.</h3><p>Sample metrics show micro creators driving <strong>2.4× higher engagement</strong> this month. This is illustrative and not a verified finding.</p><Link className="insight-action" href="/ai-recommendations">Explore recommendations <ArrowRight size={15} /></Link><div className="insight-decoration"><span /><span /><span /><span /></div></section></div>
    <div className="lower-grid"><CampaignsCard /><section className="creator-card"><div className="card-heading"><div><h2>Creator performance</h2><p>Sample engagement metrics</p></div><Link className="text-link" href="/creators">Discover <ArrowRight size={14} /></Link></div><div className="creator-list">{mockCreators.slice(0, 3).map((creator) => <CreatorCard key={creator.handle} creator={creator} />)}</div></section></div>
    <section className="activity-card"><div className="card-heading"><div><h2>Recent activity</h2><p>Illustrative workspace updates</p></div><span className="mock-pill">MOCK</span></div><ul><li><span className="activity-dot" /><div><strong>Summer essentials</strong><small>Sample campaign moved to active · 2 hours ago</small></div></li><li><span className="activity-dot blue" /><div><strong>Creator shortlist updated</strong><small>3 sample creators added · Yesterday</small></div></li><li><span className="activity-dot gold" /><div><strong>Budget review ready</strong><small>Sample spending plan available · Yesterday</small></div></li></ul></section>
    <footer className="dashboard-footer"><span>© 2025 SpendWise-AI</span><span>All figures are illustrative dashboard data</span></footer>
  </main>;
}
