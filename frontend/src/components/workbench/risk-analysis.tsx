import { AlertTriangle, ShieldAlert } from "lucide-react";
import { PageHeader } from "@/components/ui/page-header";
import { RiskIndicator } from "@/components/agents/risk-indicator";
import { AIExplanationPanel } from "@/components/agents/ai-explanation-panel";
import { EvidenceSection } from "@/components/agents/evidence-section";
import { mockAgentResponses } from "@/components/agents/mock-agent-responses";
import { DataProvenanceBadge } from "@/components/agents/data-provenance-badge";

export function RiskAnalysis() {
  const audit = mockAgentResponses.find((response) => response.agentId === "campaign-auditor")!;
  const intel = mockAgentResponses.find((response) => response.agentId === "influencer-intel")!;
  return <main className="dashboard-content workbench-content"><PageHeader eyebrow="RISK ANALYSIS · SAMPLE REVIEW" title="Campaign and creator risk" description="Review illustrative warning signals and their mock evidence. This screen does not assess real people or campaigns." action={<span className="mock-pill">MOCK ANALYSIS</span>} />
    <div className="risk-summary-grid"><article className="risk-summary-card"><div><span className="risk-icon warning"><AlertTriangle size={18} /></span><div><h2>Campaign Auditor</h2><p>Sample campaign warning summary</p></div></div><RiskIndicator level={audit.riskLevel ?? "medium"} /><DataProvenanceBadge provenance="mock" /><p className="risk-card-copy">{audit.explanation}</p><ul>{audit.findings.map((finding) => <li key={finding.title}><strong>{finding.title}</strong><span>{finding.detail}</span><small>{finding.severity} · mock</small></li>)}</ul><EvidenceSection evidence={audit.evidence} /></article>
      <article className="risk-summary-card"><div><span className="risk-icon"><ShieldAlert size={18} /></span><div><h2>Influencer Intel</h2><p>Sample creator risk signals</p></div></div><RiskIndicator level={intel.riskLevel ?? "medium"} /><DataProvenanceBadge provenance="mock" /><p className="risk-card-copy">Sample creator ID: {intel.subject.split(" ")[0]}. Metrics and assessments below are sample content only.</p><div className="agent-signals">{intel.signals.map((metric) => <div className="agent-signal" key={metric.label}><span>{metric.label}</span><strong>{metric.value}</strong></div>)}</div><AIExplanationPanel text={intel.explanation} /><EvidenceSection evidence={intel.evidence} /></article></div>
    <div className="risk-note"><AlertTriangle size={17} /><p><strong>Review limitation:</strong> no verified evidence, model calibration, confidence estimate, or backend response is available. Treat all displayed risk signals as mock UI examples.</p></div>
  </main>;
}
