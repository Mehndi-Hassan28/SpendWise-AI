import { Suspense } from "react";
import { AgentWorkspacePreview } from "@/components/agents/agent-workspace-preview";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";

export default function TrendScoutPage() {
  return <main className="dashboard-content workbench-content"><PageHeader eyebrow="AI STUDIO · PRELIMINARY ANALYSIS" title="Trend Scout" description="Review campaign predictions, risk signals, and optimization recommendations grounded in the available campaign data." /><Suspense fallback={<LoadingState label="Loading campaign analysis" rows={3} />}><AgentWorkspacePreview initialAgent="trend-scout" showAgentTabs={false} /></Suspense></main>;
}
