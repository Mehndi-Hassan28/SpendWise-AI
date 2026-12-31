import { Suspense } from "react";
import { AgentWorkspacePreview } from "@/components/agents/agent-workspace-preview";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";

export default function InfluencerIntelPage() {
  return <main className="dashboard-content workbench-content"><PageHeader eyebrow="AI STUDIO · PRELIMINARY ANALYSIS" title="Influencer Intel" description="Review campaign predictions and creator allocation details based on the available campaign data." /><Suspense fallback={<LoadingState label="Loading campaign analysis" rows={3} />}><AgentWorkspacePreview initialAgent="influencer-intel" showAgentTabs={false} /></Suspense></main>;
}
