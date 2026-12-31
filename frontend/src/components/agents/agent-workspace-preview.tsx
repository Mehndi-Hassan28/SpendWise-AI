"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { Bot, Compass, SearchCheck, ShieldAlert } from "lucide-react";
import { AIOrbFallback } from "@/components/agents/ai-orb-fallback";
import { LazyAIOrb } from "@/components/agents/ai-orb-lazy";
import { AgentChatLayout } from "@/components/agents/agent-chat-layout";
import { AgentResponseState, type AgentViewState } from "@/components/agents/agent-response-state";
import { mockAgentResponses } from "@/components/agents/mock-agent-responses";
import type { AgentId } from "@/components/agents/types";

const agentOptions: { id: AgentId; label: string; icon: typeof Compass }[] = [
  { id: "trend-scout", label: "Trend Scout", icon: Compass },
  { id: "influencer-intel", label: "Influencer Intel", icon: SearchCheck },
  { id: "campaign-auditor", label: "Campaign Auditor", icon: ShieldAlert },
];
const viewStates: AgentViewState[] = ["response", "loading", "empty", "error"];

export function AgentWorkspacePreview({ initialAgent = "trend-scout", showAgentTabs = true }: { initialAgent?: AgentId; showAgentTabs?: boolean }) {
  const [agentId, setAgentId] = useState<AgentId>(initialAgent);
  const [viewState, setViewState] = useState<AgentViewState>("response");
  const searchParams = useSearchParams();
  const reduceMotion = useReducedMotion();
  useEffect(() => {
    const requestedAgent = searchParams.get("agent");
    if (agentOptions.some((agent) => agent.id === requestedAgent)) {
      setAgentId(requestedAgent as AgentId);
      setViewState("response");
    } else {
      setAgentId(initialAgent);
    }
  }, [initialAgent, searchParams]);
  const response = mockAgentResponses.find((item) => item.agentId === agentId) ?? mockAgentResponses[0];

  return (
    <section className="agent-workspace-preview">
      <div className="agent-workspace-header">
        <div><span className="mock-overline">AGENT WORKSPACE · MOCK RESPONSES</span><h2>AI agent preview</h2><p>Illustrative replies only. No AI provider is connected.</p></div>
        <div className="agent-orb-wrap">
          <AIOrbFallback />
          <LazyAIOrb agentId={agentId} />
          <span className="agent-shell-icon"><Bot size={17} /></span>
        </div>
      </div>
      <div className="agent-workspace-controls">
        {showAgentTabs && <div className="agent-tabs" role="tablist" aria-label="Choose mock agent">
          {agentOptions.map(({ id, label, icon: Icon }) => <button aria-selected={agentId === id} className={agentId === id ? "agent-tab selected" : "agent-tab"} key={id} onClick={() => { setAgentId(id); setViewState("response"); }} role="tab" type="button"><Icon size={14} />{label}</button>)}
        </div>}
        <div className="agent-state-switch" role="group" aria-label="Preview agent UI state">
          {viewStates.map((state) => <button aria-pressed={viewState === state} className={viewState === state ? "selected" : ""} key={state} onClick={() => setViewState(state)} type="button">{state}</button>)}
        </div>
      </div>
      <div className="agent-workspace-body" role="tabpanel">
        <AnimatePresence mode="wait" initial={false}>
          <motion.div key={`${agentId}-${viewState}`} className="agent-response-transition" initial={reduceMotion ? false : { opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={reduceMotion ? undefined : { opacity: 0, y: -4 }} transition={{ duration: reduceMotion ? 0 : 0.2 }}>
            {viewState === "response" ? <AgentChatLayout response={response} /> : <AgentResponseState state={viewState} onRetry={() => setViewState("response")} />}
          </motion.div>
        </AnimatePresence>
      </div>
    </section>
  );
}
