import { AlertTriangle, CircleCheck, Info } from "lucide-react";
import type { AgentRiskLevel } from "@/components/agents/types";

const riskCopy: Record<AgentRiskLevel, string> = { low: "Low risk", medium: "Medium risk", high: "High risk" };
const icons = { low: CircleCheck, medium: Info, high: AlertTriangle };

export function RiskIndicator({ level, label }: { level: AgentRiskLevel; label?: string }) {
  const Icon = icons[level];
  return <span className={`agent-risk agent-risk-${level}`}><Icon size={13} aria-hidden="true" />{label ?? riskCopy[level]}</span>;
}
