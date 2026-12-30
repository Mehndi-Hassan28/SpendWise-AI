# M4.6 Optimization API Integration

## Endpoints

All endpoints are mounted under the configured API v1 prefix (default `/api/v1`) and use the standard application error envelope.

| Method and path | Purpose | Success |
| --- | --- | --- |
| `POST /api/v1/optimization/allocate` | Run one M4.3 allocation plan. | `200` with `BudgetOptimizationApiResponse` |
| `POST /api/v1/optimization/scenarios` | Generate M4.4 objective and diversification scenarios. | `200` with `AlternativeScenarioApiResponse` |
| `POST /api/v1/optimization/compare` | Compare an M4.4 scenario set with M4.5. | `200` with `ScenarioComparisonApiResponse` |

## Request examples

Allocation and scenario generation use the same M4.1 problem shape:

```json
{
  "problem": {
    "campaign_id": "campaign-123",
    "optimization_objective": "maximize_expected_engagements",
    "constraints": {
      "total_budget_usd": 4000,
      "min_creators": 1,
      "max_creators": 3,
      "max_risk_score": 0.35
    },
    "candidates": [
      {
        "creator_id": "creator-1",
        "platform": "instagram",
        "primary_category": "beauty",
        "estimated_fee_usd": 700,
        "avg_views": 12000,
        "engagement_rate": 0.06,
        "trust_score": 0.9
      }
    ],
    "is_synthetic": true,
    "data_source": "synthetic"
  }
}
```

Comparison accepts the `result` object returned by `/optimization/scenarios`:

```json
{ "scenarios": { "campaign_id": "campaign-123", "total_campaign_budget_usd": 4000, "campaign_constraints": {}, "scenarios": [], "is_synthetic": true, "data_source": "synthetic" } }
```

## Responses and validation

Responses preserve the M4.3 allocation breakdown and M3.5 risk assessment, M4.4 scenario statuses, and M4.5 metric rankings/differences. Allocation and scenario responses include `is_preliminary` and `prediction_label: "predicted_pre_campaign_estimates"`; all results preserve `is_synthetic` and `data_source`.

Pydantic validates nested M4.1 budgets, objective names, creator fees and attributes, and supported business constraints. Requests support at most 200 candidate creators; comparison accepts up to 50 scenarios and rejects any scenario whose reported spend exceeds the campaign budget. M4.1 eligibility/risk filters and M4.2 solver constraints remain the source of truth.

## HTTP error behavior

- `422 VALIDATION_ERROR`: invalid request shape or contradictory schema constraints.
- `422 OPTIMIZATION_INFEASIBLE`: allocation request is valid JSON but no feasible recommendation satisfies the submitted constraints. M4.1 issues are returned in error details.
- `503 MODEL_ARTIFACT_MISSING`, `MODEL_ARTIFACT_INVALID`, or `MODEL_ARTIFACT_UNAVAILABLE`: required M3.3 prediction bundle cannot be loaded. Impressions-only allocation does not require the model; scenario generation includes ML objectives and does.
- `503 OPTIMIZATION_SOLVER_UNAVAILABLE`: OR-Tools, risk assessment, or solver returned an operational failure.
- Scenario generation returns `200` with per-scenario `INFEASIBLE`, `UNAVAILABLE`, or `ERROR` statuses when only an alternative fails; it does not discard other scenarios.
- Comparison validates its request with `422` and returns `503` only if the comparison service itself fails.

## Setup and verification

Install `backend/requirements-dev.txt`, then run the API with `uvicorn app.main:app --reload` from `backend/`. The saved M3.3 artifact is used for engagement-based allocation and scenario generation. Its location follows the existing ML endpoint model-path configuration.

`backend/tests/test_optimization_api.py` covers allocation, scenario generation, comparison, response structure, invalid constraints, infeasible allocation and scenario statuses, missing model artifacts, solver errors, and OpenAPI registration. Full backend suite result: **111 passed in 1.97s**, using `python -m pytest -q --basetemp=.pytest-tmp` from `backend/`. A separate import/OpenAPI check confirmed FastAPI startup and all three optimization routes.

## Limitations

The API exposes preliminary M3.3 predictions and M3.5 heuristic risk outputs, not realized campaign outcomes. Synthetic results remain labelled synthetic and do not establish real-world performance. The API adds no creator data, prediction logic, risk model, solver, database schema, or frontend behavior. M4.1–M4.5 unsupported constraints and modeling limitations continue to apply.
