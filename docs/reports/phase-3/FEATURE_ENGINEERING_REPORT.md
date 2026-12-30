# Feature Engineering Report — M3.2

## Scope and M3.1 dataset review

This milestone adds a reusable, pure-stdlib Python feature engineering module on top of the deterministic M3.1 fixture (`backend/data/synthetic/creator_campaign_seed_v1.json`). No ML models were trained, and no database schemas or frontend files were modified.

M3.1 provides:
- 2 brands, 8 creators, 8 platform profiles, and 8 pre-campaign `creator_metric_snapshots` (dated `2026-06-01`, before campaign start dates `2026-07-01`).
- 2 campaigns (`2026-07-01` to `2026-07-31`), 8 `campaign_participations` linked to their baseline snapshots, and 8 final `campaign_results` stored separately as outcome labels.
- Decimal-like numeric values stored as JSON strings (e.g., `"0.0640"`, `"295.00"`) and no prior completed campaigns before `2026-07-01`.

## Module created

Implemented in `backend/app/ml/feature_engineering.py` (with package marker `backend/app/ml/__init__.py`). It provides:
- `load_dataset()` / `default_dataset_path()` — loads the M3.1 JSON fixture or a compatible dataset dictionary.
- `build_creator_prediction_features(dataset)` — one pre-campaign feature row per `campaign_participation` (`creator_id`, `campaign_id`, `features`).
- `build_campaign_prediction_features(dataset)` — one pre-outcome feature row per `campaign` (`campaign_id`, `features`).
- `TabularPreprocessor` — fitted, reusable numeric median-imputation and categorical one-hot preprocessor with JSON-serializable `state_dict()` / `from_state_dict()`.
- `creator_preprocessor()` and `campaign_preprocessor()` — factory helpers returning unfitted preprocessors configured with each feature set.

## Separate feature sets

### Creator prediction features (`8` rows on M3.1)

- **Numeric (`20` features):**
  - Audience & reach: `followers`, `follower_growth_rate_30d`, `avg_views`, `avg_likes`, `avg_comments`, `avg_shares`, `engagement_rate`, `posts_last_30d`, `engagement_volatility`
  - Trust & relevance: `audience_authenticity_score`, `brand_safety_score`, `trust_score` (mean of `brand_safety_score` and `audience_authenticity_score`), `audience_relevance_score` (case-insensitive exact match between `profile.niche` and `campaign.target_category`: `1.0` match, `0.0` mismatch, `None` if missing)
  - Cost & scope: `estimated_fee_usd`, `deliverables_count`
  - Historical campaign performance (strictly from final results of campaigns with `end_date < current start_date`): `historical_campaign_count`, `historical_avg_engagement_rate`, `historical_avg_ctr`, `historical_avg_conversion_rate`, `historical_avg_roas`
- **Categorical (`9` features):** `platform`, `tier`, `primary_category`, `niche`, `country_code`, `primary_language`, `campaign_objective`, `campaign_target_category`, `campaign_target_region`
- **Encoded output dimensions on M3.1:** `87` finite float columns (`20` numeric + `20` `__missing` indicators + `29` one-hot categories + `9` `__missing` + `9` `__unknown`).

### Campaign prediction features (`2` rows on M3.1)

- **Numeric (`17` features):**
  - Campaign plan: `budget_usd`, `risk_ceiling`, `duration_days` (inclusive days when `end_date >= start_date`, else `None`)
  - Aggregated creator baseline: `creator_count`, `total_followers`, `mean_followers`, `mean_engagement_rate`, `mean_avg_views`, `mean_trust_score`, `audience_relevance_score` (mean across participating creators), `total_estimated_creator_fees_usd` (sum of `agreed_fee_usd` in linked participations), `fee_to_budget_ratio`
  - Historical brand campaign performance (strictly from prior brand campaigns with `end_date < current start_date`): `historical_campaign_count`, `historical_avg_engagement_rate`, `historical_avg_ctr`, `historical_avg_conversion_rate`, `historical_avg_roas`
- **Categorical (`6` features):** `objective`, `status`, `target_category`, `target_region`, `target_platform`, `currency`
- **Encoded output dimensions on M3.1:** `56` finite float columns (`17` numeric + `17` `__missing` indicators + `10` one-hot categories + `6` `__missing` + `6` `__unknown`).

On M3.1, both campaigns produce `duration_days = 31.0`, `creator_count = 4`, and `audience_relevance_score = 0.5`:
- Campaign 1 (`beauty` / `instagram`): `total_followers = 916500.0`, `mean_engagement_rate = 0.056`, `mean_trust_score = 0.9075`, `total_estimated_creator_fees_usd = 1870.0`, `fee_to_budget_ratio = 0.155833`.
- Campaign 2 (`technology` / `youtube`): `total_followers = 2691000.0`, `mean_engagement_rate = 0.03775`, `mean_trust_score = 0.8675`, `total_estimated_creator_fees_usd = 3710.0`, `fee_to_budget_ratio = 0.309167`.

## Leakage prevention and preprocessing reuse

- **Outcome isolation:** Raw feature dicts never read `campaign_results` fields (`impressions`, `reach`, `engagements`, `clicks`, `conversions`, `attributed_revenue_usd`, `estimated_emv_usd`) for the target campaign.
- **Temporal history guard:** `_is_before_date()` parses ISO dates and requires `end_date < before_date` strictly; missing, null, invalid, same-day, or future end dates are excluded from history. Only `is_final=True` results contribute to historical averages.
- **Type normalization:** Numeric inputs stored as strings (e.g., `"0.0640"`) are converted to `float` during feature building, while booleans and non-finite values (`NaN`, `inf`) are treated as missing (`None`).
- **Missing values:** Because M3.1 has no prior campaigns before `2026-07-01`, `historical_campaign_count` is `0` and all four `historical_avg_*` metrics remain `None` in the raw feature rows rather than being manufactured. During preprocessing, missing numeric values are imputed with the fitted training median (or `0.0` if a column is all-missing in training), paired with explicit `<col>__missing` indicator flags.
- **Categorical handling:** Values are trimmed and case-folded before one-hot encoding against sorted categories learned during `fit()`. Missing values set `<col>__missing = 1.0`, and unseen categories at prediction time set `<col>__unknown = 1.0` instead of crashing or changing column shape.
- **Training/prediction reuse:** `fit()` learns medians and category vocabularies; `state_dict()` exports a JSON-serializable snapshot; `TabularPreprocessor.from_state_dict()` restores the exact preprocessor for inference so column ordering and imputation match training.

## Fixes completed during review

1. Added the missing `from datetime import date` import in `backend/app/ml/feature_engineering.py` (previously `build_campaign_prediction_features` raised `NameError` when computing `duration_days`).
2. Hardened historical date filtering via `_is_before_date()` and consistent string ID comparisons so missing or null `end_date` values cannot leak into historical features or raise `TypeError`.
3. Guarded `duration_days` against null/reversed date ranges (`end_date >= start_date`).
4. Normalized numeric fields in extracted creator and campaign feature dicts with `_number()` so raw features contain numeric values or `None` instead of JSON decimal strings.

## Tests and results

Added `backend/tests/test_feature_engineering.py` (6 tests) and ran it alongside `backend/tests/test_synthetic_dataset.py` (5 tests) from `backend/`:

```bash
python -m unittest tests.test_synthetic_dataset tests.test_feature_engineering -v
```

Result: **11 tests passed (`0.017s`)**.

Verified behaviors:
- Separate creator and campaign schemas match expected keys and contain no outcome columns.
- Extracted M3.1 values (`followers`, `engagement_rate`, `trust_score`, `audience_relevance_score`, `duration_days`, `fee_to_budget_ratio`) match expectations, and `historical_avg_*` metrics remain `None`.
- Mutating `campaign_results` for current campaigns does not alter creator or campaign feature outputs.
- Synthetic multi-campaign test verifies historical averages include only prior `is_final=True` results and exclude interim results, missing `end_date` campaigns, and campaigns ending on the target start date.
- `TabularPreprocessor` rejects unfitted `transform()` / `state_dict()`, imputes numeric medians (including `NaN`/`inf`/bool handling), handles missing/unseen/case-variant categories, and round-trips identically through JSON `state_dict()`.
- Both M3.1 preprocessors produce finite, consistently ordered feature vectors.

## Limitations and notes for later milestones

- `audience_relevance_score` is a baseline exact category/niche match indicator (`0.0` / `1.0`), not a semantic or audience-demographics overlap score.
- `suspicious_spike_flag` from `creator_metric_snapshots` is not yet included in `CREATOR_NUMERIC_FEATURES` and can be added when expanding risk features.
- `total_estimated_creator_fees_usd` currently sums `participation.agreed_fee_usd` (which equals `profile.estimated_fee_usd` in M3.1). For strictly pre-contract inference, consider separating estimated vs. agreed fees.
- M3.1 contains only 8 creator rows and 2 campaign rows with zero prior history; it is suitable for pipeline testing only, not model training or evaluation.
- `pytest` is not installed in the local Python 3.13 environment, so tests were run with Python's standard-library `unittest` runner.
