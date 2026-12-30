import { ArrowRight, Sparkles } from "lucide-react";
import type { AgentMockResponse } from "@/components/agents/types";

export function AgentRecommendationCard({ recommendation }: { recommendation: AgentMockResponse["recommendation"] }) {
  return <article className="agent-recommendation"><div className="agent-recommendation-label"><Sparkles size={13} />AI recommendation · mock<span className={`agent-priority priority-${recommendation.priority}`}>{recommendation.priority} priority</span></div><h4>{recommendation.title}</h4><p>{recommendation.body}</p><span className="recommendation-footer">Suggested next step <ArrowRight size={13} /></span></article>;
}
