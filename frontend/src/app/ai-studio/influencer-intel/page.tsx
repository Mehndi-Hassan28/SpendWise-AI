import { Suspense } from "react";
import { AgentWorkspacePreview } from "@/components/agents/agent-workspace-preview";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";

export default function InfluencerIntelPage() {
  return <main className="dashboard-content workbench-content"><PageHeader eyebrow="AI STUDIO · MOCK RESPONSES" title="Influencer Intel" description="Review illustrative creator signals, sample evidence, and grounded example recommendations." /><Suspense fallback={<LoadingState label="Loading Influencer Intel sample" rows={3} />}><AgentWorkspacePreview initialAgent="influencer-intel" showAgentTabs={false} /></Suspense></main>;
}
