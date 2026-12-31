import { BarChart3, DollarSign, Eye, MousePointer2 } from "lucide-react";
import { PageHeader } from "@/components/ui/page-header";
import { StatCard } from "@/components/ui/stat-card";
import { ChartCard } from "@/components/ui/chart-card";
import { AnimatedBar } from "@/components/ui/animated-bar";
import { DataTable, type DataTableColumn } from "@/components/ui/data-table";
import { mockPerformanceRows, mockWeeklyReachBars } from "@/data/mock/workbench-data";

export function CampaignPerformance() {
  const columns: DataTableColumn<(typeof mockPerformanceRows)[number]>[] = [
    { key: "creator", header: "Creator", cell: (row) => <strong>{row.creator}</strong> },
    { key: "posts", header: "Posts", cell: (row) => row.posts },
    { key: "reach", header: "Reach", cell: (row) => row.reach },
    { key: "engagement", header: "Engagement", cell: (row) => row.engagement },
    { key: "spend", header: "Spend", cell: (row) => row.spend },
    { key: "status", header: "Data status", cell: (row) => row.status },
  ];
  return <main className="dashboard-content workbench-content"><PageHeader eyebrow="CAMPAIGN PERFORMANCE · MOCK RESULTS" title="Campaign performance" description="Illustrative campaign metrics for the sample Summer essentials campaign. No platform or backend data is connected." action={<span className="mock-pill">MOCK RESULTS</span>} />
    <div className="stats-grid"><StatCard title="Total spend" value="₹6,06,000" change="72%" note="of sample budget" icon={DollarSign} tone="indigo" /><StatCard title="Reported reach" value="253.1K" change="3 creators" note="illustrative only" icon={Eye} tone="blue" /><StatCard title="Avg. engagement" value="7.83%" change="sample" note="no confidence interval" icon={BarChart3} tone="purple" /><StatCard title="Tracked clicks" value="4,820" change="sample" note="attribution unverified" icon={MousePointer2} tone="mint" /></div>
    <ChartCard title="Weekly reported reach" description="Sample values across the campaign period"><div className="performance-chart"><div className="performance-axis"><span>100k</span><span>75k</span><span>50k</span><span>25k</span><span>0</span></div><div className="performance-bars">{mockWeeklyReachBars.map((height, index) => <div key={index}><AnimatedBar height={height} delay={index * 0.045} /><small>{["W1", "W2", "W3", "W4"][index % 4]}</small></div>)}</div></div><p className="chart-disclaimer">Mock values for UI review. Reach and engagement are not verified measurements.</p></ChartCard>
    <section className="performance-table-card"><div className="card-heading"><div><h2>Creator results</h2><p>Sample rows · all metrics are illustrative</p></div></div><DataTable columns={columns} rows={mockPerformanceRows} getRowKey={(row) => row.creator} emptyTitle="No campaign results" emptyDescription="Creator performance rows will appear when data is available." /></section>
  </main>;
}
