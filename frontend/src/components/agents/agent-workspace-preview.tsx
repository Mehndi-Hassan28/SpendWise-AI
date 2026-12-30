"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Bot, Compass, SearchCheck, ShieldAlert } from "lucide-react";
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

export function AgentWorkspacePreview() {
  const [agentId, setAgentId] = useState<AgentId>("trend-scout");
  const [viewState, setViewState] = useState<AgentViewState>("response");
  const searchParams = useSearchParams();
  useEffect(() => {
    const requestedAgent = searchParams.get("agent");
    if (agentOptions.some((agent) => agent.id === requestedAgent)) {
      setAgentId(requestedAgent as AgentId);
      setViewState("response");
    }
  }, [searchParams]);
  const response = mockAgentResponses.find((item) => item.agentId === agentId) ?? mockAgentResponses[0];

  return <section className="agent-workspace-preview"><div className="agent-workspace-header"><div><span className="mock-overline">AGENT WORKSPACE · MOCK RESPONSES</span><h2>AI agent preview</h2><p>Illustrative replies only. No AI provider is connected.</p></div><span className="agent-shell-icon"><Bot size={17} /></span></div><div className="agent-workspace-controls"><div className="agent-tabs" role="tablist" aria-label="Choose mock agent">{agentOptions.map(({ id, label, icon: Icon }) => <button aria-selected={agentId === id} className={agentId === id ? "agent-tab selected" : "agent-tab"} key={id} onClick={() => { setAgentId(id); setViewState("response"); }} role="tab" type="button"><Icon size={14} />{label}</button>)}</div><div className="agent-state-switch" role="group" aria-label="Preview agent UI state">{viewStates.map((state) => <button aria-pressed={viewState === state} className={viewState === state ? "selected" : ""} key={state} onClick={() => setViewState(state)} type="button">{state}</button>)}</div></div><div className="agent-workspace-body" role="tabpanel">{viewState === "response" ? <AgentChatLayout response={response} /> : <AgentResponseState state={viewState} onRetry={() => setViewState("response")} />}</div></section>;
}
