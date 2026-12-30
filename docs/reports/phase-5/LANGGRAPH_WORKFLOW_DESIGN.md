# LangGraph Campaign Analysis Workflow Design

## Scope

M5.1 defined a typed state contract and campaign-analysis topology. M5.2 connected prediction and risk nodes to existing M3.4 and M3.5 services. M5.3 connected budget optimization to M4.3. M5.4 assembled these nodes into an executable LangGraph with conditional failure exits. M5.5 added a deterministic, evidence-grounded recommendation step after successful allocation. M5.6 added a provider-neutral, mock-first adapter that can select only supplied evidence facts. M5.7 adds end-to-end checks for evidence references, provenance, failure behavior, and unsupported-claim rejection.

The design reuses existing project behavior:

- M3.4 campaign prediction: `app.ml.campaign_model.predict_campaign_performance`
- M3.5 risk assessment: `app.ml.risk_model.assess_campaign_risk`
- M4.3 allocation: `app.optimization.allocation_service.allocate_campaign`, which composes M4.1 constraint validation and the M4.2 OR-Tools engine

No prediction, risk, constraint, or solver logic is duplicated here. Recommendation generation stays deterministic and does not call an external LLM. An explanation adapter can select among approved facts, but cannot return free-form claims or metrics. The prediction and risk adapters store typed service outputs in shared state and return safe terminal errors for invalid inputs, missing model artifacts, or service failures.

## Shared state

`backend/app/agents/workflow.py` defines the Pydantic `CampaignAnalysisState` passed between nodes. Pydantic validates the state at runtime, rejects unknown state fields, and supplies independent empty warning and error lists.

| Field | Type | Purpose |
| --- | --- | --- |
| `request` | `CampaignAnalysisRequest` | Original M3 prediction request, M4 optimization problem, synthetic-data flag, and data-source label |
| `status` | `WorkflowStatus` | Current step: `pending`, `validated`, `predicted`, `risk_assessed`, `optimized`, `completed`, or `failed` |
| `warnings` | `list[str]` | Nonfatal validation and service caveats |
| `errors` | `list[str]` | Safe, user-readable failure messages |
| `campaign_prediction` | `CampaignPredictionResponse | None` | Existing M3.4 output, including prediction provenance and preliminary labels |
| `risk_assessment` | `CampaignRiskResponse | None` | Existing M3.5 output, including risk factors and provenance |
| `allocation_plan` | `CreatorAllocationPlan | None` | Existing M4.3 detailed result and solver status |
| `recommendation` | `RecommendationSummary | None` | Deterministic summary of selected creators, spend, and caveats |

`CampaignAnalysisRequest` uses the existing M3 and M4 Pydantic request schemas. The campaign input and optimization problem remain separately represented because they serve distinct M3 prediction and M4 constraint/allocation calls. `is_synthetic` and `data_source` travel with the state so downstream summaries can preserve data provenance.

Each node follows the `WorkflowNode` contract: accept the current state and return a `WorkflowUpdate`, a partial dictionary containing only changed fields. Named aliases identify validation, prediction, risk, optimization, and recommendation contracts without introducing a node framework abstraction.

## Nodes and execution

```text
validate_campaign_input
  -> predict_campaign
  -> assess_campaign_risk
  -> optimize_budget
  -> generate_recommendation
  -> END
```

Every node has a conditional failure exit to `END`. `route_after_node()` returns `end` when state status is `failed`; otherwise it returns `continue`. `CONDITIONAL_TRANSITIONS` maps those routes to the next node. Node implementations should catch expected service/validation errors, append a safe message to `errors`, set status to `failed`, and return that update. They should not convert unavailable predictions, model artifacts, or solver errors into made-up values.

| Node | Responsibility | Successful state update |
| --- | --- | --- |
| `validate_campaign_input` | Validate the request and M4.1 problem using existing schemas and validation service. Do not relax constraints. | `status="validated"`, validation warnings |
| `predict_campaign` | `predict_campaign_node` calls M3.4 with the existing request and preserves the request’s synthetic-data flag. | `campaign_prediction`, `status="predicted"`, prediction warnings and preliminary/provenance labels |
| `assess_campaign_risk` | `assess_campaign_risk_node` calls M3.5 with the stored typed prediction and campaign risk ceiling. | `risk_assessment`, `status="risk_assessed"`, risk warnings and provenance |
| `optimize_budget` | `optimize_budget_node` requires upstream prediction/risk state, verifies synthetic provenance, and calls M4.3 `allocate_campaign` with the existing M4.1 problem. M4.3 owns creator-level inference, constraint validation, OR-Tools solving, and selected-roster risk checks. | Complete `allocation_plan` (selected creators, allocations, predicted outcomes, solver status, M4.3 risk and warnings), `status="optimized"` on feasible plans; infeasible/error plans are retained and terminate as `failed` |
| `generate_recommendation` | `generate_recommendation_node` builds creator, budget, prediction, and risk explanations only from state outputs; suggestions are limited to observed unallocated budget, warnings, or insufficient-data risk factors. | `recommendation`, `status="completed"`, recommendation caveats |

The explicit risk node gives the graph a separately inspectable M3.5 result. M4.3's current interface accepts the M4.1 problem and model-bundle options, not precomputed campaign-level prediction or risk responses. The workflow keeps those M3 outputs in shared state and requires them before allocation; M4.3 continues using its own existing creator-level predictions and selected-roster M3.5 risk checks, since campaign-level/all-candidate results are not interchangeable with selected-roster values. The graph calls M4.3 rather than reproducing its checks.

## Grounded explanation adapter

`backend/app/agents/llm_adapter.py` defines `CampaignExplanationAdapter`, structured input/output contracts, and `MockCampaignExplanationAdapter`. Input facts are canonical sentences already produced from workflow data. Adapter output contains only selected fact IDs. The workflow resolves those IDs back to the supplied canonical text and stores each text with its fact ID, so an adapter cannot introduce a new metric, creator result, risk score, or free-form claim. Approved fact text is snapshotted before calling adapter code, so mutating the request cannot alter resolved output. The mock selects all facts in input order and is deterministic. A future provider adapter can implement the same interface without changing graph control flow.

If an adapter raises, returns an invalid schema, uses duplicate IDs, or references an unknown fact, the node retains M5.5's deterministic recommendation and records a safe fallback warning. No external LLM package, network call, or API key is required.

## Failure and data handling

- Invalid campaign or optimization inputs stop after validation.
- Prediction or risk service failures stop the workflow before allocation.
- Infeasible allocations or solver failures are carried as the existing allocation result and warnings/status. A node may mark the workflow failed when no recommendation can safely be produced; it must not relax the input constraints.
- M4.3's infeasible plan is kept in `allocation_plan` and ends the workflow with a clear error. Exceptions from invalid constraints, missing artifacts, or service/solver failures become safe errors without exposing internal paths or exception details.
- Missing prediction or risk values remain missing and are described in warnings/caveats.
- Synthetic-data and preliminary-prediction labels remain those provided by the existing M3/M4 outputs and request provenance.
- Failure exits are terminal; the graph does not retry with altered inputs.

## Verification and limitations

`execute_campaign_analysis_workflow(request)` is the reusable entry point. It validates the request, invokes the cached compiled graph, and returns a validated `CampaignAnalysisState`. `build_campaign_analysis_graph()` is available when callers need the compiled LangGraph directly. LangGraph is pinned in `backend/requirements.txt`; install backend dependencies with `pip install -r requirements.txt` from the backend directory.

`backend/tests/test_workflow.py` and `backend/tests/test_llm_adapter.py` check nested input/state validation, node order, compiled graph execution, success and failure routing, M3.4/M3.5 outputs, M4.3 allocation, provenance consistency, recommendation evidence references, missing-data handling, adapter schema validation, unsupported-claim rejection, adapter request mutation, and deterministic fallback. This workflow does not verify database access, API behavior, or production model performance.
