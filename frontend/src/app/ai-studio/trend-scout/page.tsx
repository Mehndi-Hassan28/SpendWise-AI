import { Suspense } from "react";
import { AgentWorkspacePreview } from "@/components/agents/agent-workspace-preview";
import { LoadingState } from "@/components/ui/loading-state";
import { PageHeader } from "@/components/ui/page-header";

export default function TrendScoutPage() {
  return <main className="dashboard-content workbench-content"><PageHeader eyebrow="AI STUDIO · MOCK RESPONSES" title="Trend Scout" description="Explore sample trend signals and illustrative campaign opportunities. No platform data or AI provider is connected." /><Suspense fallback={<LoadingState label="Loading Trend Scout sample" rows={3} />}><AgentWorkspacePreview initialAgent="trend-scout" showAgentTabs={false} /></Suspense></main>;
}
