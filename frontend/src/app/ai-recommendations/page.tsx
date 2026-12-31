import { Suspense } from "react";
import { PageHeader } from "@/components/ui/page-header";
import { AgentWorkspacePreview } from "@/components/agents/agent-workspace-preview";
import { LoadingState } from "@/components/ui/loading-state";

export default function AIRecommendationsPage() {
  return (
    <main className="dashboard-content">
      <PageHeader
        eyebrow="M5 LANGGRAPH AGENT WORKBENCH"
        title="AI Recommendations"
        description="Execute the end-to-end LangGraph campaign analysis workflow for grounded budget, performance, and risk explanations."
      />
      <Suspense fallback={<LoadingState label="Loading AI workbench" rows={4} />}>
        <AgentWorkspacePreview />
      </Suspense>
    </main>
  );
}
