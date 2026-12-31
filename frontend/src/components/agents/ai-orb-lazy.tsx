"use client";

import dynamic from "next/dynamic";
import type { AgentId } from "@/components/agents/types";

const AIOrbScene = dynamic(() => import("@/components/agents/ai-orb-scene").then((module) => module.AIOrbScene), {
  ssr: false,
  loading: () => <span className="agent-orb-placeholder" aria-hidden="true" />,
});

export function LazyAIOrb({ agentId }: { agentId: AgentId }) {
  return <AIOrbScene agentId={agentId} />;
}
