import { Suspense } from "react";
import { PageHeader } from "@/components/ui/page-header";
import { AgentWorkspacePreview } from "@/components/agents/agent-workspace-preview";
import { LoadingState } from "@/components/ui/loading-state";

export default function AIRecommendationsPage() {
  return <main className="dashboard-content workbench-content"><PageHeader eyebrow="AI RECOMMENDATIONS · MOCK RESPONSES" title="AI agent workbench" description="Explore sample Trend Scout, Influencer Intel, and Campaign Auditor responses. No AI model or API is connected." /><Suspense fallback={<LoadingState label="Loading the selected sample agent" rows={3} />}><AgentWorkspacePreview /></Suspense></main>;
}
