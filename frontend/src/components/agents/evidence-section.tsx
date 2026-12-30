import { Link2, ScrollText } from "lucide-react";
import type { AgentEvidence } from "@/components/agents/types";
import { DataProvenanceBadge } from "@/components/agents/data-provenance-badge";

export function EvidenceSection({ evidence }: { evidence: AgentEvidence[] }) {
  return <section className="agent-evidence"><div className="agent-section-heading"><ScrollText size={15} /><h4>Evidence and sources</h4></div>{evidence.length === 0 ? <p className="agent-no-evidence">No evidence was attached to this response.</p> : <ul>{evidence.map((item) => <li key={item.id}><div className="evidence-source-line"><Link2 size={12} /><strong>{item.source}</strong><DataProvenanceBadge provenance={item.provenance} /></div><p>{item.detail}</p><small>Reference: {item.reference}</small></li>)}</ul>}</section>;
}
