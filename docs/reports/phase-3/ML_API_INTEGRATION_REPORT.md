# ML API Integration Report — M3.7

> [!WARNING]
> **Preliminary Synthetic Model Notice:** All ML endpoints serve the preliminary M3.3–M3.6 pipeline backed by the tiny synthetic M3.1 fixture (`m3.1-synthetic-v1`). Every prediction and risk response explicitly sets `"is_preliminary": true` and `"is_synthetic": true`, and the evaluation summary reports `"model_status": "PRELIMINARY_NOT_PRODUCTION_READY"`.

## Summary

Integrated the existing M3.3–M3.6 modules into the FastAPI backend under `/api/v1/ml` following existing router, Pydantic schema, security header, logging, and standardized error-envelope conventions. No frontend files or database schemas were modified, no prediction/risk logic was duplicated inside route handlers, and existing `/api/v1/health` and `/api/v1/ready` endpoints remain intact.

## Files Added / Updated

- **Added:** `backend/app/schemas/ml.py` — strict Pydantic v2 request/response models (`extra="forbid"`, `allow_inf_nan=False`).
- **Added:** `backend/app/api/v1/ml.py` — FastAPI router mounted at `/api/v1/ml` with safe model artifact loading and mtime-keyed caching.
- **Updated:** `backend/app/api/v1/router.py` — registered `ml_router` alongside `health_router` and `ready_router`.
- **Updated:** `backend/requirements.txt` — pinned `scikit-learn==1.10.0` and `joblib==1.6.0` (genuinely required by FastAPI at runtime to serve `/api/v1/ml/*`).
- **Added:** `backend/tests/test_ml_api.py` — 7 API integration tests covering valid requests, validation/outcome rejection, missing/corrupt model artifacts, and OpenAPI registration.

## Endpoints

| Method | Path | Reused Module | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/ml/predict/creator` | M3.3 (`predict_creator_performance`) | Predict single creator `campaign_engagement_rate` |
| `POST` | `/api/v1/ml/predict/campaign` | M3.4 (`predict_campaign_performance`) | Predict campaign impressions, engagements, engagement rate, and efficiency metrics |
| `POST` | `/api/v1/ml/assess/risk` | M3.4 + M3.5 (`assess_campaign_risk`) | Return overall risk level (`LOW`/`MEDIUM`/`HIGH`), score, factor breakdown, and explanations |
| `GET` | `/api/v1/ml/evaluation/summary` | M3.6 (`generate_evaluation_report`) | Return sanitized evaluation metrics, baseline comparisons, risk summary, and limitations |

## Request & Response Examples

### 1. `POST /api/v1/ml/predict/creator`

Request:
```json
{
  "followers": 42000,
  "follower_growth_rate_30d": 0.052,
  "avg_views": 18000,
  "engagement_rate": 0.064,
  "trust_score": 0.93,
  "audience_relevance_score": 1.0,
  "estimated_fee_usd": 295.0,
  "deliverables_count": 2,
  "platform": "instagram",
  "tier": "micro",
  "niche": "beauty",
  "campaign_objective": "awareness",
  "campaign_target_category": "beauty",
  "campaign_target_region": "US"
}
```

Response (`200 OK`):
```json
{
  "target": "campaign_engagement_rate",
  "predicted_value": 0.07460375270087446,
  "model_version": "m3.3-creator-ridge-v1",
  "is_preliminary": true,
  "is_synthetic": true
}
```

### 2. `POST /api/v1/ml/predict/campaign`

Request:
```json
{
  "campaign": {
    "campaign_id": "api-test-campaign-001",
    "budget_usd": 12000.0,
    "risk_ceiling": 0.35,
    "start_date": "2026-07-01",
    "end_date": "2026-07-31",
    "objective": "awareness",
    "target_category": "beauty",
    "target_region": "US",
    "target_platform": "instagram",
    "currency": "USD"
  },
  "creators": [
    {
      "creator_id": "creator-a",
      "followers": 42000,
      "avg_views": 18000,
      "engagement_rate": 0.064,
      "trust_score": 0.93,
      "deliverables_count": 2,
      "estimated_fee_usd": 295.0,
      "platform": "instagram",
      "niche": "beauty"
    },
    {
      "creator_id": "creator-b",
      "followers": 186000,
      "avg_views": 74000,
      "engagement_rate": 0.047,
      "trust_score": 0.89,
      "deliverables_count": 3,
      "estimated_fee_usd": 410.0,
      "platform": "instagram",
      "niche": "beauty"
    }
  ]
}
```

Response (`200 OK`):
```json
{
  "campaign_id": "api-test-campaign-001",
  "campaign_model_version": "m3.4-campaign-aggregation-v1",
  "creator_model_version": "m3.3-creator-ridge-v1",
  "is_preliminary": true,
  "is_synthetic": true,
  "impressions_formula": "avg_views * deliverables_count (pre-campaign baseline; no outcome data used)",
  "rate_basis": "impressions_weighted",
  "creator_count": 2,
  "predicted_creator_count": 2,
  "impressions_creator_count": 2,
  "expected_impressions": 258000.0,
  "expected_engagements": 17124.581528263152,
  "expected_engagement_rate": 0.0663743470087719,
  "expected_cpm_usd": 2.7325581395348837,
  "expected_cost_per_engagement_usd": 0.04116888922724549,
  "campaign_context": {
    "budget_usd": 12000.0,
    "duration_days": 31.0,
    "objective": "awareness",
    "target_category": "beauty",
    "target_region": "US",
    "target_platform": "instagram",
    "total_estimated_creator_fees_usd": 705.0,
    "fee_to_budget_ratio": 0.05875,
    "mean_followers": 114000.0,
    "mean_trust_score": 0.91,
    "audience_relevance_score": 1.0
  },
  "creator_predictions": [
    {
      "creator_id": "creator-a",
      "raw_predicted_engagement_rate": 0.06857456915829416,
      "predicted_engagement_rate": 0.06857456915829416,
      "was_clipped": false,
      "avg_views": 18000.0,
      "deliverables_count": 2.0,
      "expected_impressions": 36000.0,
      "expected_engagements": 2468.6844896985895,
      "fee_usd": 295.0
    },
    {
      "creator_id": "creator-b",
      "raw_predicted_engagement_rate": 0.06601755422776831,
      "predicted_engagement_rate": 0.06601755422776831,
      "was_clipped": false,
      "avg_views": 74000.0,
      "deliverables_count": 3.0,
      "expected_impressions": 222000.0,
      "expected_engagements": 14655.897038564564,
      "fee_usd": 410.0
    }
  ],
  "warnings": []
}
```

### 3. `POST /api/v1/ml/assess/risk`

Accepts the same `CampaignPredictionRequest` payload as `/predict/campaign`.

Response (`200 OK`, key fields):
```json
{
  "campaign_id": "api-test-campaign-001",
  "risk_model_version": "m3.5-campaign-risk-v1",
  "thresholds_version": "preliminary-heuristic-v1",
  "is_preliminary": true,
  "is_synthetic": true,
  "overall_risk_score": 0.197352,
  "overall_risk_level": "LOW",
  "risk_ceiling": 0.35,
  "exceeds_risk_ceiling": false,
  "risk_factors": {
    "budget_overrun_risk": { "score": 0.018359, "level": "LOW", "status": "assessed" },
    "low_engagement_risk": { "score": 0.051096, "level": "LOW", "status": "assessed" },
    "data_sufficiency_risk": { "score": 0.0, "level": "LOW", "status": "assessed" },
    "creator_concentration_risk": { "score": 0.895349, "level": "HIGH", "status": "assessed", "hhi": 0.75987, "max_share": 0.860465 }
  },
  "summary": "Overall risk is LOW (score 0.197); primary driver is creator_concentration_risk (HIGH, score 0.895).",
  "warnings": []
}
```

### 4. `GET /api/v1/ml/evaluation/summary`

Returns `200 OK` with `evaluation_version`, `data_mode`, `is_synthetic`, `is_preliminary`, `is_production_ready: false`, `model_status: "PRELIMINARY_NOT_PRODUCTION_READY"`, `sample_sizes`, `leakage_controls`, aggregate `creator_model` metrics/comparisons, aggregate `campaign_prediction` metrics, aggregate `risk_summary`, and `limitations`. Raw creator/campaign ID lists and individual row arrays (`train_creator_ids`, `test_predictions`, `per_campaign`) are stripped.

## Safety, Error Codes, and Leakage Controls

- **Standardized error envelope:** Uses `app.core.errors` (`ServiceUnavailableError`, `BadRequestError`, global `RequestValidationError` handler).
- **HTTP `422 VALIDATION_ERROR`:** Rejects unknown/outcome fields (`impressions`, `engagements`, `conversions`, `attributed_revenue_usd`, etc.) via `extra="forbid"`, non-finite floats (`NaN`/`inf`) via `allow_inf_nan=False`, empty `creators` lists, and out-of-range numeric values. Raw input values are stripped by existing validation sanitization.
- **HTTP `503 MODEL_ARTIFACT_MISSING` / `MODEL_ARTIFACT_INVALID` / `MODEL_ARTIFACT_UNAVAILABLE`:** Raised when the saved `.joblib` artifact is missing, inaccessible, or corrupt. Internal file paths, filenames, and tracebacks are never exposed in responses.
- **HTTP `400 BAD_REQUEST`:** Raised on domain `ValueError` from reused ML modules.
- **No internal disclosures:** No secrets, filesystem paths, model weights, preprocessor arrays, or raw entity IDs appear in API responses.

## Setup Requirements

From `backend/`:

```bash
pip install -r requirements-dev.txt
python -m app.ml.creator_model          # generates gitignored backend/models/creator_performance_v1.joblib
uvicorn app.main:app --reload           # serves API under http://127.0.0.1:8000/api/v1
```

## Verification and Test Results

- **Relevant API + startup + M3.1–M3.7 suite (51 tests):**
  ```text
  python -m pytest tests/test_app_startup.py tests/test_health.py tests/test_ml_api.py tests/test_synthetic_dataset.py tests/test_feature_engineering.py tests/test_creator_model.py tests/test_campaign_model.py tests/test_risk_model.py tests/test_model_evaluation.py -v
  51 passed
  ```
- **FastAPI startup probe (`TestClient(app)`):**
  - `GET /api/v1/health` → `200 OK`
  - `GET /api/v1/openapi.json` → registers all 4 `/api/v1/ml/*` paths alongside `/api/v1/health` and `/api/v1/ready`
  - All 4 ML endpoints returned `200 OK` with the expected schemas
- **Full repository pytest run (`82` tests):** `81 passed, 1 failed` — the single failure is a pre-existing unrelated Python `3.13` `ResourceWarning: unclosed <sqlite3.Connection>` triggered under `filterwarnings = error` in existing database tests (`tests/test_database.py::test_get_db_preserves_original_exception_when_rollback_and_close_fail`, which was also observed once in `test_error_handling.py` due to GC timing after `test_readiness.py`). No database test files were modified in M3.7.
