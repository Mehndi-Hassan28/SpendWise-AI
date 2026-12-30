import { Bot, UserRound } from "lucide-react";
import type { AgentMockResponse } from "@/components/agents/types";
import { AIExplanationPanel } from "@/components/agents/ai-explanation-panel";
import { AgentRecommendationCard } from "@/components/agents/agent-recommendation-card";
import { DataProvenanceBadge } from "@/components/agents/data-provenance-badge";
import { EvidenceSection } from "@/components/agents/evidence-section";
import { RiskIndicator } from "@/components/agents/risk-indicator";

function FindingList({ findings }: { findings: AgentMockResponse["findings"] }) {
  if (findings.length === 0) return null;
  return <section className="agent-findings"><div className="agent-section-heading"><h4>Findings and warnings</h4></div><ul>{findings.map((finding) => <li className={`agent-finding finding-${finding.severity}`} key={finding.id}><span className="finding-marker" /><div><strong>{finding.title}</strong><p>{finding.detail}</p></div><span className="finding-severity">{finding.severity}</span></li>)}</ul></section>;
}

export function AgentChatLayout({ response }: { response: AgentMockResponse }) {
  return <div className="agent-chat-layout"><div className="chat-message chat-user"><span className="chat-avatar"><UserRound size={14} /></span><div><small>Example request · mock</small><p>{response.prompt}</p></div></div><div className="chat-message chat-agent"><span className="chat-avatar"><Bot size={15} /></span><div className="chat-agent-body"><div className="agent-response-title"><div><small>{response.name} · sample response</small><h3>{response.subject}</h3></div><DataProvenanceBadge provenance="mock" /></div><div className="agent-signals">{response.signals.map((signal) => <div className="agent-signal" key={signal.label}><span>{signal.label}</span><strong>{signal.value}</strong><DataProvenanceBadge provenance={signal.provenance} /></div>)}</div>{response.riskLevel && <div className="agent-risk-row"><span>Risk assessment</span><RiskIndicator level={response.riskLevel} /><DataProvenanceBadge provenance="mock" /></div>}<FindingList findings={response.findings} /><AIExplanationPanel text={response.explanation} /><AgentRecommendationCard recommendation={response.recommendation} /><EvidenceSection evidence={response.evidence} /></div></div></div>;
}
