# M3: ML Testing Support

## Scope and status

This report prepares test support for future creator performance and campaign risk models. It does **not** implement or train a model, call an API, or claim real prediction results. All IDs, input values, scores, and outputs below are **mock examples for contract and UI testing only**.

The repository has no backend, database models, model artifacts, generated synthetic dataset, ML endpoint, or prediction response schema. The architecture and roadmap describe planned behavior; they are not implemented interfaces. The test cases below are therefore specifications, not tests executed against a model.

## Expected inputs and outputs

### Expected input (proposed test contract)

The architecture calls for validated creator and campaign features. Exact feature names, units, required fields, and nullability are not yet defined. A future request should include a creator ID, a timestamped metrics snapshot, and campaign context so that the prediction target is interpretable.

```json
{
  "creator_id": "creator_mock_001",
  "creator_metrics": {
    "snapshot_at": "2025-06-30T00:00:00Z",
    "platform": "instagram",
    "follower_count": 84200,
    "engagement_rate": 0.061,
    "average_reach": 31600,
    "audience_quality_score": 0.78
  },
  "campaign_context": {
    "campaign_id": "campaign_mock_001",
    "objective": "conversions",
    "category": "beauty",
    "budget_amount": "25000.00",
    "currency": "USD",
    "observation_window_days": 30
  }
}
```

This shape is a **suggestion**, not an existing API contract. Rate basis, audience quality definition, platform metric definitions, campaign attribution window, and whether campaign context is required all need backend agreement.

### Expected output (proposed test contract)

The project architecture expects performance estimates such as reach, conversions, and ROI; uncertainty intervals; risk scoring; and feature attribution. The following mock response keeps numeric prediction output separate from a narrative explanation.

```json
{
  "creator_id": "creator_mock_001",
  "status": "ok",
  "data_mode": "synthetic_mock",
  "prediction_run_id": "prediction_mock_001",
  "model_version": "mock-model-v0",
  "predicted_performance": {
    "expected_reach": 27000,
    "expected_conversions": 68,
    "expected_roi": 1.9
  },
  "prediction_range": {
    "expected_reach": { "lower": 18000, "upper": 39000, "unit": "people" },
    "expected_conversions": { "lower": 40, "upper": 104, "unit": "conversions" },
    "expected_roi": { "lower": 0.8, "upper": 3.1, "unit": "ratio" }
  },
  "relevance_score": 0.83,
  "trust_score": 0.71,
  "prediction_confidence": "medium",
  "risk_level": "low",
  "risk_factors": [],
  "supporting_evidence": [
    {
      "feature": "engagement_rate",
      "value": 0.061,
      "unit": "fraction",
      "direction": "positive",
      "source": "creator_metrics.snapshot_at"
    },
    {
      "feature": "audience_quality_score",
      "value": 0.78,
      "unit": "score_0_to_1",
      "direction": "positive",
      "source": "creator_metrics.snapshot_at"
    }
  ],
  "ai_explanation": {
    "kind": "mock_explanation",
    "text": "Mock explanation: the input engagement and audience-quality signals support this estimate. The prediction range is wide enough that the point estimate should not be treated as guaranteed.",
    "cited_prediction_run_id": "prediction_mock_001"
  }
}
```

**Field semantics to settle before integration:** the project docs do not define relevance score, trust score, confidence categories, risk-level thresholds, evidence attribution format, or metric units. Treat `relevance_score` as campaign fit and `trust_score` as source/data reliability only if the backend defines them that way. Neither should be presented as prediction confidence. `prediction_confidence` should be separately defined and calibrated against observed error/coverage.

## Test scenarios

All numeric inputs and expected outputs in this section are synthetic fixtures. “Pass” means the future endpoint/UI meets the behavior described; none of these cases has been run against an ML implementation.

| ID | Scenario and mock input | Expected result |
| --- | --- | --- |
| T01 | **Normal creator:** complete, in-range metrics; current snapshot; relevant category/platform; campaign context supplied. | Return `status: "ok"`; include creator ID, point estimates and lower/upper ranges for each target, evidence, scores, confidence, risk, run ID, model version, and synthetic/mock provenance. Ensure every lower bound ≤ estimate ≤ upper bound. |
| T02 | **Low engagement:** `engagement_rate: 0.003` with otherwise valid, recent values. | Return a lower engagement-sensitive estimate than a matched baseline fixture. Do not claim low engagement alone proves fraud or high risk. Include evidence and the same range/metadata fields. |
| T03 | **High engagement:** `engagement_rate: 0.11`, valid count/rate relationship, current snapshot. | Return an appropriately higher engagement-sensitive estimate than T01 under the same campaign context. Keep prediction bounds and explain that unusually high performance is not guaranteed. |
| T04 | **Missing required input:** omit `follower_count` or `snapshot_at`. | Return a typed validation error identifying the missing field, or an explicit “insufficient data” result if the backend contract permits partial inputs. Do not silently fill unknown values with zero or return a normal-confidence prediction. |
| T05 | **Invalid input:** negative follower count, rate outside its declared range (for example `engagement_rate: 1.4` if rates are fractions), malformed timestamp, or nonnumeric budget. | Reject with field-level validation details and no prediction values. Do not coerce invalid values silently. Confirm whether a rate is fraction or percent in the API contract. |
| T06 | **Unusual/anomalous metrics:** very high engagement relative to reach, abrupt follower change, stale snapshot, or inconsistent counts. | Preserve source values, flag the anomaly, lower confidence or return an insufficient-data state, and expose a reason in `risk_factors`/evidence. Do not hide the issue by clipping without disclosure. Thresholds require domain/model-owner definition. |
| T07 | **Low-confidence prediction:** valid but sparse/stale history or weak model support. | Return a prediction only if allowed by the model contract; mark `prediction_confidence: "low"`, widen the range as justified, and state why. UI must show the range and confidence limitation together; never display the point estimate alone as certain. |
| T08 | **High-risk creator:** valid inputs plus mock risk signals such as abnormal growth/engagement patterns. | Return `risk_level: "high"` and named evidence-backed risk factors. Keep risk separate from expected performance and relevance. Do not automatically hide or disqualify the creator unless a documented policy says so. |
| T09 | **Model unavailable or inference failure:** artifact missing at startup, model timeout, or runtime exception. | Return a clear unavailable/error state with a stable error code and retry guidance. No stale or fabricated success result; AI explanation must not invent a replacement prediction. Distinguish validation errors, model unavailable, and inference failure. |

## Mock prediction fixtures

The examples below are deliberately invented fixtures to exercise response rendering; they are not derived from creator data or an ML model. All values must display a visible **Mock prediction · Synthetic data** label.

### P01 — normal

```json
{
  "creator_id": "creator_mock_001",
  "predicted_performance": { "expected_reach": 27000, "expected_conversions": 68, "expected_roi": 1.9 },
  "prediction_range": {
    "expected_reach": { "lower": 18000, "upper": 39000 },
    "expected_conversions": { "lower": 40, "upper": 104 },
    "expected_roi": { "lower": 0.8, "upper": 3.1 }
  },
  "relevance_score": 0.83,
  "trust_score": 0.71,
  "prediction_confidence": "medium",
  "risk_level": "low",
  "supporting_evidence": [
    { "feature": "engagement_rate", "value": 0.061, "direction": "positive" },
    { "feature": "audience_quality_score", "value": 0.78, "direction": "positive" }
  ]
}
```

### P02 — low engagement

```json
{
  "creator_id": "creator_mock_002",
  "predicted_performance": { "expected_reach": 19000, "expected_conversions": 24, "expected_roi": 0.8 },
  "prediction_range": {
    "expected_reach": { "lower": 11000, "upper": 29000 },
    "expected_conversions": { "lower": 8, "upper": 46 },
    "expected_roi": { "lower": 0.1, "upper": 1.7 }
  },
  "relevance_score": 0.68,
  "trust_score": 0.64,
  "prediction_confidence": "medium",
  "risk_level": "low",
  "supporting_evidence": [
    { "feature": "engagement_rate", "value": 0.003, "direction": "negative" },
    { "feature": "average_reach", "value": 20500, "direction": "positive" }
  ]
}
```

### P03 — high engagement

```json
{
  "creator_id": "creator_mock_003",
  "predicted_performance": { "expected_reach": 39000, "expected_conversions": 105, "expected_roi": 2.7 },
  "prediction_range": {
    "expected_reach": { "lower": 22000, "upper": 58000 },
    "expected_conversions": { "lower": 55, "upper": 164 },
    "expected_roi": { "lower": 0.9, "upper": 4.8 }
  },
  "relevance_score": 0.89,
  "trust_score": 0.73,
  "prediction_confidence": "medium",
  "risk_level": "low",
  "supporting_evidence": [
    { "feature": "engagement_rate", "value": 0.11, "direction": "positive" },
    { "feature": "audience_quality_score", "value": 0.81, "direction": "positive" }
  ]
}
```

### P04 — low-confidence, but not high-risk

```json
{
  "creator_id": "creator_mock_004",
  "predicted_performance": { "expected_reach": 31000, "expected_conversions": 52, "expected_roi": 1.2 },
  "prediction_range": {
    "expected_reach": { "lower": 6000, "upper": 72000 },
    "expected_conversions": { "lower": 4, "upper": 156 },
    "expected_roi": { "lower": -0.6, "upper": 5.4 }
  },
  "relevance_score": 0.76,
  "trust_score": 0.71,
  "prediction_confidence": "low",
  "risk_level": "low",
  "risk_factors": [],
  "supporting_evidence": [
    { "feature": "engagement_rate", "value": 0.051, "direction": "positive" },
    { "feature": "historical_observation_count", "value": 2, "direction": "limited_support" }
  ]
}
```

P04 must render the wide interval and low confidence prominently even though the separate creator-trust score and risk level are not low/high. Its point estimates must not visually dominate those caveats. Negative ROI in a range is allowed in this mock fixture to verify loss-range rendering; actual bounds and ROI scale need backend definitions.

### P05 — high-risk creator

```json
{
  "creator_id": "creator_mock_008",
  "predicted_performance": { "expected_reach": 31000, "expected_conversions": 52, "expected_roi": 1.2 },
  "prediction_range": {
    "expected_reach": { "lower": 6000, "upper": 72000 },
    "expected_conversions": { "lower": 4, "upper": 156 },
    "expected_roi": { "lower": -0.6, "upper": 5.4 }
  },
  "relevance_score": 0.76,
  "trust_score": 0.32,
  "prediction_confidence": "low",
  "risk_level": "high",
  "risk_factors": ["engagement_spike", "stale_metrics"],
  "supporting_evidence": [
    { "feature": "engagement_rate", "value": 0.31, "direction": "anomaly" },
    { "feature": "snapshot_age_days", "value": 210, "direction": "risk" }
  ]
}
```

P05 must surface the high-risk factors and wide uncertainty range together; it must not imply that a low trust score is the same thing as low prediction confidence.

### Error fixtures

```json
{
  "creator_id": "creator_mock_005",
  "status": "invalid_input",
  "data_mode": "synthetic_mock",
  "error": {
    "code": "MISSING_REQUIRED_FIELD",
    "message": "Creator metric snapshot is missing follower_count.",
    "field_errors": [{ "field": "creator_metrics.follower_count", "reason": "required" }]
  }
}
```

```json
{
  "creator_id": "creator_mock_009",
  "status": "model_unavailable",
  "data_mode": "synthetic_mock",
  "error": {
    "code": "MODEL_ARTIFACT_UNAVAILABLE",
    "message": "A prediction could not be generated because the model is unavailable.",
    "retryable": true
  }
}
```

```json
{
  "creator_id": "creator_mock_010",
  "status": "inference_failed",
  "data_mode": "synthetic_mock",
  "error": {
    "code": "INFERENCE_ERROR",
    "message": "The mock inference request failed. No prediction values are available.",
    "retryable": true
  }
}
```

## Frontend display review

The current dashboard has a footer stating that all figures are illustrative, mock campaign rows, engagement values on creator cards, dashboard spend/engagement totals, and a static narrative card now labelled **AI EXPLANATION · MOCK**. It does **not** currently render a model prediction response. There is no prediction interval, confidence field, model/run version, risk assessment, or evidence panel.

The labelled “AI EXPLANATION · MOCK” copy includes numeric claims (“2.4×” and “10%”) but has no cited prediction run ID. It is static frontend copy, not a model output. The current creator-card engagement percentage is also a mock display metric, not a predicted result. Do not conflate either with inference output.

Before model integration, add a prediction view that:

1. Displays model numbers in a dedicated **Model prediction** section with units, interval, confidence, risk level/factors, model version, run ID, and synthetic/real provenance.
2. Displays AI-generated narrative in a separate **AI explanation** section, labels it as mock/provider-generated, and cites the prediction/optimization run IDs it explains.
3. Prevents the explanation from modifying or restating numeric results without a matching cited output; test numeric consistency between narrative claims and source runs.
4. Shows wide/low-confidence intervals and high-risk flags before or alongside the point estimate, not behind a tooltip alone.
5. Uses explicit loading, insufficient-data, unavailable, and failed states; never reuses an old successful result as if it were current.

## Issues and missing dependencies

- Backend `ml/` implementation, validation schemas, and `/api/v1/ml/*` endpoint are absent.
- No creator/campaign database schema or generated synthetic seed data is present, so input semantics and realistic test fixtures cannot yet be grounded in a project dataset.
- No trained model, artifact/version registry, uncertainty method, calibration evidence, risk thresholds, or feature attribution implementation exists.
- Response choices (`relevance_score`, `trust_score`, `prediction_confidence`, risk enum, range representation, error codes) are proposed only. Their exact meanings and scales need agreement.
- ROI definition, currency/accounting rules, observation windows, attribution, and expected metric units are unspecified.
- No automated model unit, API contract, calibration, or frontend contract tests can run until the backend API and test harness exist.

## Recommendations for future model integration

1. Finalize a versioned Pydantic/OpenAPI contract for input/output and generate matching TypeScript types. Document required fields, units, ranges, enums, and nullable values.
2. Keep a deterministic mock provider for UI/API contract tests. Include `data_mode`, `model_version`, and `prediction_run_id` in every successful fixture.
3. Test schemas and failure handling before model quality. Add property checks that estimates lie within returned bounds, counts are nonnegative, risk enums are valid, and evidence references actual input features.
4. Calibrate prediction intervals on held-out, time/group-separated data; report empirical coverage and interval width. A confidence label should map to documented calibration/support criteria.
5. Define risk thresholds with the model owner and retain reason codes. Keep risk distinct from predicted performance, creator relevance, and data trust.
6. Evaluate predictive quality only on licensed, suitable, observed campaign outcomes. The project’s dataset research found no cleared end-to-end creator/campaign dataset; synthetic data can test code paths but cannot establish real-world accuracy.
7. Add parity tests between model outputs and the frontend mock/API contract, plus tests that narrative numeric claims cite and match the source model/optimizer response.

## Test execution

These scenarios are a written test plan only. No ML model or backend endpoint exists to execute them against, and no prediction values in this document are real. The existing insight card was relabelled **AI EXPLANATION · MOCK** to distinguish its static narrative from model output. Frontend ESLint passed and the production build succeeded after that change.
