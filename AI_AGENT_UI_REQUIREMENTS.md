# AI Agent UI Requirements

## Scope

The dashboard now contains an **Agent workspace · mock responses** preview for Trend Scout, Influencer Intel, and Campaign Auditor. It is frontend-only. Every example is static mock data; no LLM, agent workflow, backend, or provider API is connected.

## Agent responsibilities

| Agent | UI responsibility | Must communicate |
| --- | --- | --- |
| **Trend Scout** | Show topic signals, time window, platform/category context, and possible campaign opportunities. | A trend is verified only when its source and observation window are available. Current topic and momentum figures are mock signals, not verified platform trends. |
| **Influencer Intel** | Show creator insight, campaign/audience relevance, trust signal, risk level, risk factors, and supporting creator metrics. | Relevance, trust, and risk are separate dimensions. Mock values are not real creator assessments and must not be treated as prediction confidence. |
| **Campaign Auditor** | Show campaign issues, warnings, the values/rules behind each finding, and a suggested next step. | Warnings describe a review need. The UI does not change campaign spend or delivery, and mock warnings are not actual account findings. |

## Reusable frontend components

Components are in `frontend/src/components/agents/`:

- `AgentWorkspacePreview` — switches among the three agent examples and response/loading/empty/error UI states.
- `AgentChatLayout` — displays an example request and agent response in a chat-style layout.
- `AgentRecommendationCard` — visually marks suggested actions as **AI recommendation · mock**.
- `AIExplanationPanel` — labels narrative as **AI-generated explanation · mock** and says it has not come from a connected model.
- `EvidenceSection` — lists each source/reference, its detail, and data provenance.
- `RiskIndicator` — reusable low/medium/high risk label.
- `DataProvenanceBadge` — supports **Verified data** and **Mock data** badges. All current agent numbers use **Mock data**.
- `AgentResponseState` — reuses the existing shared `LoadingState`, `EmptyState`, and `ErrorState` components rather than duplicating their presentation.

The dashboard’s existing static insight card remains separately labelled **AI EXPLANATION · MOCK**. Neither that text nor any current agent example is a verified fact.

## Expected input structure (proposed)

The repository does not contain agent schemas or APIs. A future UI request could follow this shape; field names and requirements must be aligned to the backend OpenAPI contract:

```json
{
  "agent_id": "campaign-auditor",
  "request_id": "request_123",
  "context": {
    "campaign_id": "campaign_123",
    "creator_ids": ["creator_123"],
    "time_window": { "start": "2025-06-01", "end": "2025-06-30" },
    "objective": "conversions"
  },
  "source_refs": ["campaign_snapshot_456", "prediction_run_789"],
  "data_mode": "synthetic"
}
```

Agent-specific inputs:

- **Trend Scout:** platform/market, topic or category, region, observation window, and approved trend data references.
- **Influencer Intel:** creator IDs, dated creator metric snapshots, campaign target/audience, and existing prediction/risk run references when available.
- **Campaign Auditor:** campaign ID, budget and pacing snapshots, creator allocations, placement/tracking status, constraints, and relevant observed or predicted run references.

## Expected output structure (proposed)

Keep numerical signals, findings, recommendations, and generated prose in distinct fields. A recommendation must cite supporting evidence IDs and must not silently promote model or synthetic output to verified data.

```json
{
  "response_id": "agent_response_123",
  "agent_id": "campaign-auditor",
  "status": "complete",
  "data_mode": "synthetic_mock",
  "numerical_signals": [
    {
      "name": "budget_used_percent",
      "value": 72,
      "unit": "percent",
      "provenance": "mock",
      "source_ref": "campaign_snapshot_456"
    }
  ],
  "risk_level": "high",
  "findings": [
    {
      "id": "finding_1",
      "severity": "warning",
      "title": "Spend is ahead of schedule",
      "evidence_ids": ["evidence_1"]
    }
  ],
  "recommendation": {
    "title": "Review the next release",
    "text": "Confirm the pacing input before releasing more placements.",
    "evidence_ids": ["evidence_1"]
  },
  "explanation": {
    "text": "Illustrative explanation text.",
    "generated_by": "mock",
    "cited_source_refs": ["campaign_snapshot_456"]
  },
  "evidence": [
    {
      "id": "evidence_1",
      "source_type": "campaign_snapshot",
      "source_ref": "campaign_snapshot_456",
      "summary": "Budget and elapsed-time snapshot.",
      "provenance": "mock",
      "observed_at": "2025-06-30T00:00:00Z"
    }
  ]
}
```

`provenance: "verified"` should be used only when backend source records and verification rules support it. Current dashboard examples all use `mock`. Risk vocabulary, evidence schema, score scales, and response status values remain proposals pending backend definitions.

## Explanation, evidence, and numeric trust

1. Put source numbers in a **Signals** section with units and a provenance badge. A verified-source badge must never be inferred from the wording of an AI explanation.
2. Put model/agent narrative in a separate **AI-generated explanation** section. Label mock text as mock; when real generation is connected, identify the provider/mode without implying the prose itself is verified evidence.
3. Show recommendation cards as suggestions, not facts or executed actions. Include source/evidence references for each recommendation.
4. Put risk and warning levels next to their reasons. Risk level must not be conflated with creator trust, audience relevance, or prediction confidence.
5. If a numeric statement in generated prose conflicts with a cited source, prefer the typed source data and flag the mismatch; do not rewrite source metrics from prose.
6. Preserve source IDs, timestamps, model/run IDs, and provenance for drill-down and auditability.

## Mock examples currently included

- **Trend Scout:** a synthetic short-form product-demo topic with mock signal `82 / 100` and mock seven-day momentum `+24%`. The evidence panel says the values were generated for the preview and were not collected from a platform.
- **Influencer Intel:** `creator_mock_201` with mock audience relevance `84 / 100`, mock trust `71 / 100`, mock engagement `6.2%`, and a medium-risk review flag. The sample explanation says those scores are separate and do not prove manipulation.
- **Campaign Auditor:** `campaign_mock_301` with mock budget-used `72%` against mock schedule-elapsed `55%`, three of eight placements without mock conversion tracking, and a mock 41% single-creator spend share. The panel shows warnings and a review recommendation; it does not change campaign data.

## Future backend/API dependencies

- Versioned agent request/response schemas and endpoints for the three agent responsibilities.
- Defined provenance and verification rules for observed metrics, prediction outputs, synthetic data, and agent prose.
- Stable evidence/source references, timestamps, creator/campaign IDs, and prediction/optimization run IDs.
- Backend-defined risk/severity enums, thresholds, score semantics, source freshness, and missing-evidence behavior.
- Provider/mode metadata and clear status/error/timeout semantics. The UI should not imply a connected provider when operating in deterministic mock mode.
- Loading, no-context/empty, partial-evidence, timeout, failed-provider, and invalid-response contracts.
- Numeric consistency checks that ensure explanation claims reference and match typed source outputs.
- Access control and policy for creator/campaign data before any external model provider is enabled.

## Current limitations

There is no backend, agent workflow, provider adapter, verified source record, or API contract in the repository. Examples are static fixtures only. They demonstrate layout and provenance handling, not trend detection, creator scoring, campaign auditing, or model quality.
