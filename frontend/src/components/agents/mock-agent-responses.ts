import type { AgentMockResponse } from "@/components/agents/types";

export const mockAgentResponses: AgentMockResponse[] = [
  {
    id: "trend-mock-001",
    agentId: "trend-scout",
    name: "Trend Scout",
    prompt: "What creator-led opportunities are appearing in beauty this week?",
    subject: "Short-form product demos are gaining momentum",
    signals: [
      { label: "Mock trend signal", value: "82 / 100", provenance: "mock" },
      { label: "Mock 7-day momentum", value: "+24%", provenance: "mock" },
    ],
    findings: [{ id: "trend-note-1", severity: "info", title: "Opportunity to explore", detail: "This sample trend is a mock signal, not a verified platform-wide trend." }],
    explanation: "The mock trend signal and sample momentum value suggest testing short-form product demonstrations with beauty and lifestyle creators. These figures are illustrative and do not establish market demand.",
    recommendation: { title: "Explore a small product-demo brief", body: "Consider a limited creator test with a clear product angle, then compare observed results with the baseline before scaling.", priority: "medium" },
    evidence: [{ id: "trend-source-1", source: "Synthetic trend snapshot", reference: "trend_mock_001 · 7-day window", detail: "Mock mentions and interaction counts generated for this UI preview; not collected from a social platform.", provenance: "mock" }],
  },
  {
    id: "intel-mock-001",
    agentId: "influencer-intel",
    name: "Influencer Intel",
    prompt: "Assess creator_mock_201 for a sample beauty campaign.",
    subject: "Creator 201 shows a sample audience fit with a review flag",
    signals: [
      { label: "Mock audience relevance", value: "84 / 100", provenance: "mock" },
      { label: "Mock creator trust", value: "71 / 100", provenance: "mock" },
      { label: "Mock 30-day engagement", value: "6.2%", provenance: "mock" },
    ],
    riskLevel: "medium",
    findings: [{ id: "intel-note-1", severity: "warning", title: "Metric consistency needs review", detail: "The mock fixture includes a recent view-count swing; this alone does not prove manipulation." }],
    explanation: "The sample category match supports campaign relevance, while the view-count swing is a reason to review source history. Trust and relevance are separate mock scores; neither is a prediction-confidence score.",
    recommendation: { title: "Review recent metric history", body: "Check the underlying dated snapshots and audience breakdown before making a partnership decision.", priority: "medium" },
    evidence: [
      { id: "intel-source-1", source: "Mock creator metrics", reference: "creator_mock_201 · snapshot_mock_07", detail: "Sample engagement and view trend values created for this interface preview.", provenance: "mock" },
      { id: "intel-source-2", source: "Mock campaign category match", reference: "campaign_mock_beauty_01", detail: "Illustrative category overlap score; no real audience demographics were used.", provenance: "mock" },
    ],
  },
  {
    id: "audit-mock-001",
    agentId: "campaign-auditor",
    name: "Campaign Auditor",
    prompt: "Audit campaign_mock_301 for budget pacing and tracking issues.",
    subject: "Sample campaign pacing and tracking need attention",
    signals: [
      { label: "Mock budget used", value: "72%", provenance: "mock" },
      { label: "Mock schedule elapsed", value: "55%", provenance: "mock" },
      { label: "Mock placements without conversion tracking", value: "3 of 8", provenance: "mock" },
    ],
    riskLevel: "high",
    findings: [
      { id: "audit-warning-1", severity: "high", title: "Spend is ahead of schedule", detail: "Mock pacing: 72% of budget used while 55% of the campaign window has elapsed." },
      { id: "audit-warning-2", severity: "warning", title: "Conversion tracking gap", detail: "Three of eight mock placements have no conversion event attached." },
      { id: "audit-warning-3", severity: "high", title: "Creator spend concentration", detail: "One mock creator accounts for 41% of campaign spend, above the sample 35% planning limit." },
    ],
    explanation: "These mock inputs show spend running ahead of schedule, incomplete placement tracking, and a concentration-limit breach. Confirm the underlying records before changing campaign delivery.",
    recommendation: { title: "Pause and review the next release", body: "Verify pacing, fix missing tracking, and review the high-spend creator allocation before releasing more placements.", priority: "high" },
    evidence: [
      { id: "audit-source-1", source: "Mock campaign ledger", reference: "campaign_mock_301 · spend_snapshot_04", detail: "Synthetic budget, elapsed-time, and creator allocation values for the preview.", provenance: "mock" },
      { id: "audit-source-2", source: "Mock placement tracker", reference: "campaign_mock_301 · placement_batch_02", detail: "Three sample placements are intentionally marked without conversion tracking.", provenance: "mock" },
    ],
  },
];
