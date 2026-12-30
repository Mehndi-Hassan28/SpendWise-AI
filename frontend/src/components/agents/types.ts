export type DataProvenance = "verified" | "mock";
export type AgentId = "trend-scout" | "influencer-intel" | "campaign-auditor";
export type AgentRiskLevel = "low" | "medium" | "high";

export type AgentEvidence = {
  id: string;
  source: string;
  reference: string;
  detail: string;
  provenance: DataProvenance;
};

export type AgentSignal = {
  label: string;
  value: string;
  provenance: DataProvenance;
};

export type AgentFinding = {
  id: string;
  severity: "info" | "warning" | "high";
  title: string;
  detail: string;
};

export type AgentMockResponse = {
  id: string;
  agentId: AgentId;
  name: string;
  prompt: string;
  subject: string;
  signals: AgentSignal[];
  riskLevel?: AgentRiskLevel;
  findings: AgentFinding[];
  explanation: string;
  recommendation: { title: string; body: string; priority: "low" | "medium" | "high" };
  evidence: AgentEvidence[];
};
