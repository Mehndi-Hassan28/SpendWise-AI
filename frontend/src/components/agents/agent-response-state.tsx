import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState } from "@/components/ui/error-state";
import { LoadingState } from "@/components/ui/loading-state";

export type AgentViewState = "response" | "loading" | "empty" | "error";

export function AgentResponseState({ state, onRetry }: { state: Exclude<AgentViewState, "response">; onRetry?: () => void }) {
  if (state === "loading") return <LoadingState label="Loading mock agent response" rows={3} />;
  if (state === "empty") return <EmptyState title="No agent response yet" description="A future agent response will appear here when there is enough input data." />;
  return <ErrorState title="Mock agent response unavailable" message="This sample error state does not call an AI service. Try the response preview again." onRetry={onRetry} />;
}
