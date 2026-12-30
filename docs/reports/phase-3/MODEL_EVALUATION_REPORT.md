# Model Evaluation Report — M3.6

> [!CAUTION]
> **Model Status: `PRELIMINARY_NOT_PRODUCTION_READY`**
>
> All results below are evaluated on the **synthetic, deterministic M3.1 fixture** (`8` creator-campaign rows across `2` campaigns). They verify evaluation metrics, leakage isolation, persistence, and reporting mechanics only. **They do not reflect real-world model performance and must not be used to claim production readiness or reliable accuracy.**

## Scope and Architecture

Implemented in `backend/app/ml/model_evaluation.py` (`m3.6-model-evaluation-v1`), reusing existing modules without retraining duplicate models or altering prior behavior:
- **M3.1:** `load_dataset()` (`m3.1-synthetic-v1`, `data_mode: "synthetic"`).
- **M3.3:** `load_creator_model()` (saved `m3.3-creator-ridge-v1` bundle and its `DummyRegressor(strategy="mean")` baseline).
- **M3.4:** `predict_campaigns_from_dataset()` (pre-outcome campaign predictions only).
- **M3.5:** `assess_campaign_risk()` (pre-outcome heuristic risk assessments).
- No frontend files or database schemas were modified.

## Leakage Controls

- M3.3 preprocessing (`TabularPreprocessor` + `StandardScaler`) was fit strictly on the training split (`6` rows) and per fold during `GroupKFold`.
- M3.4 campaign predictions and M3.5 risk assessments never read `campaign_results`.
- Actual campaign-level outcomes are extracted separately inside `_extract_campaign_actuals()` strictly for post-prediction scoring.
- Verified by `test_generate_evaluation_report_structure_and_no_prediction_leakage`: mutating `campaign_results` alters only actuals/errors, never predicted values or risk summaries.

## Sample Sizes

| Dimension | Count |
| --- | ---: |
| Creator-campaign total (`M3.1`) | `8` |
| Creator training split (`M3.3`) | `6` |
| Creator holdout test split (`M3.3`) | `2` |
| Encoded training features (`M3.3`) | `86` |
| Campaigns total | `2` |
| Campaigns with final outcome targets | `2` |

## 1. Creator Model Evaluation (M3.3) — Synthetic Data

Target: `campaign_engagement_rate = engagements / impressions` from final `campaign_results`.

### Holdout Split (`n_train = 6`, `n_test = 2`, `random_state = 42`)

Recomputed directly from saved `test_predictions` in `creator_performance_v1.joblib`:

| Model | MAE | RMSE | R² |
| --- | ---: | ---: | ---: |
| `DummyRegressor(strategy="mean")` (train) | `0.01655` | `0.01723` | `0.0000` |
| `StandardScaler + Ridge(alpha=1.0)` (train) | `0.00021` | `0.00023` | `0.9998` |
| `DummyRegressor(strategy="mean")` (test) | `0.01561` | `0.01954` | `-1.7597` |
| `StandardScaler + Ridge(alpha=1.0)` (test) | `0.00377` | `0.00459` | `0.8475` |

Holdout comparison (`Ridge` vs. `DummyRegressor` mean baseline):
- `mae_delta`: `-0.01183` (**`75.8%`** reduction, `beats_baseline_mae: true`)
- `rmse_delta`: `-0.01495` (**`76.5%`** reduction, `beats_baseline_rmse: true`)
- `r2_delta`: `+2.6072` (`beats_baseline_r2: true`)

### Campaign-Grouped 2-Fold CV (`n = 8`, `4` train / `4` test per fold)

| Model | MAE | RMSE | R² |
| --- | ---: | ---: | ---: |
| `DummyRegressor(strategy="mean")` | `0.01918` | `0.02188` | `-0.5799` |
| `StandardScaler + Ridge(alpha=1.0)` | `0.00562` | `0.00761` | `0.8090` |

Group CV comparison (`Ridge` vs. `DummyRegressor` mean baseline):
- `mae_delta`: `-0.01356` (**`70.7%`** reduction, `beats_baseline_mae: true`)
- `rmse_delta`: `-0.01427` (**`65.2%`** reduction, `beats_baseline_rmse: true`)
- `r2_delta`: `+1.3889` (`beats_baseline_r2: true`)

## 2. Campaign Prediction Evaluation (M3.4) — Synthetic Data

Campaign predictions use pre-campaign `avg_views * deliverables_count` (without peeking at M3.1's synthetic `× 2` impressions multiplier or outcomes). Each campaign contains `3` of its `4` creators from M3.3's training split (`in_sample_creator_overlap: 3`).

### Aggregate Metrics (`n = 2` campaigns)

| Metric | MAE | RMSE | R² |
| --- | ---: | ---: | ---: |
| `impressions` | `1,174,100.0` | `1,360,778.17` | `0.0217` |
| `engagements` | `50,850.12` | `56,788.93` | `-0.2979` |
| `engagement_rate` | `0.00171` | `0.00216` | `0.9091` |

### Per-Campaign Comparison

| Campaign ID | Pred. Impressions | Actual Impressions | Pred. Engagements | Actual Engagements | Pred. Eng. Rate | Actual Eng. Rate | In-Sample Overlap |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `35825fea` | `486,200` | `972,400` | `28,509.24` | `54,076` | `0.05864` | `0.05561` | `3 / 4` |
| `e77e66e3` | `1,862,000` | `3,724,000` | `77,637.53` | `153,771` | `0.04170` | `0.04129` | `3 / 4` |

Interpretation: The large negative errors on `impressions` and `engagements` occur directly because M3.4 applies an uncalibrated conservative `1× avg_views * deliverables_count` baseline rather than knowing M3.1's synthetic `× 2` multiplier. The normalized `engagement_rate` aligns closely in this fixture, largely reflecting deterministic synthetic data and 75% in-sample creator overlap.

## 3. Risk Assessment Summary (M3.5)

- **Campaigns evaluated:** `2`
- **Overall risk-level distribution:** `LOW: 2`, `MEDIUM: 0`, `HIGH: 0`
- **Overall risk score stats:** min `0.140717`, max `0.180189`, mean `0.160453`
- **Risk ceiling (`0.35`):** `0` exceeded, `2` within ceiling

| Risk Factor | Weight | Assessed / Insufficient | Level Distribution | Score (min / mean / max) |
| --- | ---: | ---: | --- | --- |
| `budget_overrun_risk` | `0.30` | `2 / 0` | `LOW: 2` | `0.049` / `0.073` / `0.097` |
| `low_engagement_risk` | `0.25` | `2 / 0` | `LOW: 2` | `0.080` / `0.112` / `0.144` |
| `data_sufficiency_risk` | `0.25` | `2 / 0` | `LOW: 2` | `0.000` / `0.000` / `0.000` |
| `creator_concentration_risk` | `0.20` | `2 / 0` | `MEDIUM: 2` | `0.530` / `0.553` / `0.576` |

## Limitations

1. **Synthetic-data evaluation only:** Metrics do not represent real-world creator or campaign performance.
2. **Critically small sample size:** `n_test = 2` for creator holdout and `n = 2` for campaign evaluation cannot support statistically meaningful R² or error confidence intervals.
3. **High dimensionality vs. sample size:** M3.3 fits `86` encoded features on `6` training rows, explaining near-perfect training R² (`0.9998`).
4. **In-sample campaign overlap:** Each evaluated campaign shares `3` of `4` creators with M3.3's training split.
5. **Simple impressions heuristic:** `avg_views * deliverables_count` underestimates M3.1's synthetic impressions by `2×` and ignores real delivery factors (paid boost, overlap, seasonality).
6. **Uncalibrated risk heuristics:** M3.5 cutoffs and weights are transparent engineering heuristics, not learned from historical campaign losses.
7. **Status:** **`PRELIMINARY_NOT_PRODUCTION_READY`** — real historical creator and campaign outcome datasets are required before production use.

## Reproduction and Tests

From `backend/`:

```bash
python -m app.ml.model_evaluation
python -m unittest tests.test_synthetic_dataset tests.test_feature_engineering tests.test_creator_model tests.test_campaign_model tests.test_risk_model tests.test_model_evaluation -v
```

Result: **32 tests passed (`0.139s`)**, including 6 new tests in `backend/tests/test_model_evaluation.py` verifying:
- Exact `MAE`, `RMSE`, and `R²` math plus single-sample, constant-target, missing/NaN/bool skipping, empty-input, and mismatched-length handling.
- Baseline comparison deltas, improvement percentages, and zero/missing baseline guards.
- Creator evaluation consistency against the saved M3.3 bundle metrics.
- Campaign evaluation handling of missing `campaign_results` and `in_sample_creator_overlap` reporting.
- Risk summary aggregation for empty and mixed-level/insufficient-data inputs.
- Full structured report schema, `PRELIMINARY_NOT_PRODUCTION_READY` status, and zero leakage of `campaign_results` into predictions or risk summaries.
