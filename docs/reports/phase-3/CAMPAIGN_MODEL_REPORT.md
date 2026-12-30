# Campaign Performance Prediction Report — M3.4

> [!WARNING]
> **Preliminary Synthetic Pipeline Result:** All predictions below use the tiny deterministic M3.1 synthetic dataset (**2 campaigns, 8 creator participations**) and the preliminary M3.3 Ridge model (`m3.3-creator-ridge-v1`). Outputs verify integration, aggregation math, leakage prevention, and error handling only — **not real-world campaign forecasting accuracy**.

## Approach

Implemented in `backend/app/ml/campaign_model.py` (`m3.4-campaign-aggregation-v1`), directly reusing:
- **M3.1:** `backend/data/synthetic/creator_campaign_seed_v1.json` via `load_dataset()`.
- **M3.2:** `build_creator_prediction_features()` and `build_campaign_prediction_features()` from `backend/app/ml/feature_engineering.py`.
- **M3.3:** `load_creator_model()` and `predict_creator_performance()` from `backend/app/ml/creator_model.py` (using the saved `backend/models/creator_performance_v1.joblib` bundle).

No duplicate ML models were trained, no `campaign_results` outcomes are read during prediction, and no frontend files or database schemas were modified.

## Calculations

For each participating creator in a campaign:
1. Missing campaign context (`campaign_objective`, `campaign_target_category`, `campaign_target_region`, and `audience_relevance_score`) is attached to a copy of the creator's feature dictionary without mutating caller inputs.
2. M3.3 predicts `raw_predicted_engagement_rate`. It is clipped to `[0.0, 1.0]` as `predicted_engagement_rate` to prevent physically invalid negative or >100% engagement counts; any clipping is flagged (`was_clipped: true`) and recorded in `warnings`.
3. Pre-campaign expected impressions are computed strictly from baseline fields:
   - `expected_impressions = avg_views * deliverables_count` (when both are finite and `> 0`; otherwise `None` and excluded from totals with a warning).
   - `expected_engagements = expected_impressions * predicted_engagement_rate`

At the campaign level:
- `expected_impressions`: sum of valid creator `expected_impressions` (or `None` if none available).
- `expected_engagements`: sum of valid creator `expected_engagements` (or `None` if none available).
- `expected_engagement_rate`:
  - `expected_engagements / expected_impressions` (`rate_basis: "impressions_weighted"`) when `expected_impressions > 0`.
  - Falls back to the unweighted mean of valid creator `predicted_engagement_rate` (`rate_basis: "unweighted_creator_mean"`) when no impressions estimates exist.
  - `None` (`rate_basis: "unavailable"`) when no valid creator predictions exist.
- Pre-campaign efficiency metrics (when supported by available data):
  - `expected_cpm_usd = (total_estimated_creator_fees_usd / expected_impressions) * 1000`
  - `expected_cost_per_engagement_usd = total_estimated_creator_fees_usd / expected_engagements`

## Structured Output

`predict_campaign_performance(campaign, creator_features_list, ...)` and `predict_campaigns_from_dataset(dataset, ...)` return dictionaries containing:
- Identifiers & provenance: `campaign_id`, `campaign_model_version`, `creator_model_version`, `is_preliminary`, `is_synthetic`, `impressions_formula`, `rate_basis`.
- Counts: `creator_count`, `predicted_creator_count`, `impressions_creator_count`.
- Campaign metrics: `expected_impressions`, `expected_engagements`, `expected_engagement_rate`, `expected_cpm_usd`, `expected_cost_per_engagement_usd`.
- Context: `campaign_context` (`budget_usd`, `duration_days`, `objective`, `target_category`, `target_region`, `target_platform`, `total_estimated_creator_fees_usd`, `fee_to_budget_ratio`, `mean_followers`, `mean_trust_score`, `audience_relevance_score`).
- Breakdown & diagnostics: `creator_predictions` (per-creator rate, impressions, engagements, fee, clipping flag) and `warnings`.

## Preliminary M3.1 Results

| Campaign ID (prefix) | Platform / Category | Creators | Expected Impressions | Expected Engagements | Expected Eng. Rate | Expected CPM (USD) | Expected Cost/Eng. (USD) | Total Fees / Budget |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `35825fea` | `instagram` / `beauty` | `4` | `486,200` | `28,509.24` | `0.05864` | `3.85` | `0.0656` | `1,870 / 12,000` (`0.156`) |
| `e77e66e3` | `youtube` / `technology` | `4` | `1,862,000` | `77,637.53` | `0.04170` | `1.99` | `0.0478` | `3,710 / 12,000` (`0.309`) |

No warnings or rate clippings occurred on the M3.1 fixture.

*Note on impressions baseline:* The pre-campaign `avg_views * deliverables_count` estimate intentionally does **not** use the hidden `× 2` multiplier from the synthetic data generator (`prepare_synthetic_dataset.py`), keeping the calculation strictly leak-free.

## Input Validation and Error Handling

- Non-mapping `campaign`, non-sequence (or string/bytes) `creator_features_list`, and non-mapping creator entries raise `ValueError`.
- Empty creator lists return structured `None` totals with `rate_basis: "unavailable"` and a warning.
- Missing/invalid/non-positive `budget_usd`, incomplete or unparseable dates, and reversed ranges (`end_date < start_date`) are safely set to `None` with warnings instead of crashing.
- Missing `avg_views` or `deliverables_count` exclude the creator from impressions/engagement totals while still including their rate prediction (falling back to `unweighted_creator_mean` if needed).
- Creator fees exceeding `budget_usd` (`fee_to_budget_ratio > 1.0`) trigger a warning.
- Out-of-bounds M3.3 predictions (`< 0.0` or `> 1.0`) are clipped and logged in `warnings`.

## Tests and Reproduction

From `backend/`:

```bash
python -m app.ml.campaign_model
python -m unittest tests.test_synthetic_dataset tests.test_feature_engineering tests.test_creator_model tests.test_campaign_model -v
```

Result: **21 tests passed (`0.140s`)**, including 5 new tests in `backend/tests/test_campaign_model.py` verifying:
- Exact formula consistency for expected impressions, engagements, engagement rate, CPM, and cost per engagement on M3.1.
- Zero leakage when mutating every `campaign_results` record.
- `ValueError` validation for invalid container inputs.
- Graceful handling of empty creator lists, invalid budgets/dates, missing `avg_views`/`deliverables_count`, raw creator dicts, non-mutation of caller dicts, and budget overruns.
- Clipping and warnings for out-of-bounds (`> 1.0` and `< 0.0`) creator predictions.

## Limitations

1. **Small synthetic dataset:** M3.1 contains only 2 campaigns and 8 creators; outputs are preliminary pipeline checks only.
2. **Simple impressions heuristic:** `avg_views * deliverables_count` ignores platform delivery variance, paid amplification, audience overlap, frequency capping, and seasonality.
3. **In-sample creator model:** Because the saved M3.3 model was fit on 6 of the 8 M3.1 rows (`random_state=42`), predictions on those same M3.1 campaigns are mostly in-sample and must not be interpreted as out-of-sample accuracy.
4. **No uncertainty intervals or conversion/ROAS modeling:** Predictions are point estimates for engagement only; CTR, conversions, and revenue/ROAS predictions require larger real-world historical data.
5. **Unmodeled audience overlap:** Summing individual creator `expected_impressions` assumes additive impressions rather than deduplicated reach.
