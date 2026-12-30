# Creator Performance Prediction Report — M3.3

> [!WARNING]
> **Preliminary Synthetic Pipeline Result:** The M3.1 dataset contains only **8 labeled synthetic creator-campaign rows across 2 campaigns**, and its campaign outcomes were deterministically generated from creator baseline inputs. These evaluation metrics verify end-to-end training, leakage prevention, persistence, and inference mechanics only. **They are insufficient to claim real-world accuracy or generalization.**

## Summary

Implemented a simple, reproducible Scikit-learn regression workflow in `backend/app/ml/creator_model.py` reusing the M3.1 fixture (`backend/data/synthetic/creator_campaign_seed_v1.json`) and the M3.2 feature engineering module (`backend/app/ml/feature_engineering.py`). No frontend files or database schemas were modified.

## Target Variable

- **Target name:** `campaign_engagement_rate`
- **Definition:** `engagements / impressions` computed strictly from each participation's existing final `campaign_results` record (`is_final = true`, `impressions > 0`).
- **Why chosen:** Uses only existing dataset fields (no invented targets), reuses the metric definition already established in M3.2 `_result_metrics()`, and is scale-invariant across nano (`8,500` followers) to mega (`1,450,000` followers) creators.
- **Observed range on M3.1 (`n = 8`):** min `0.0355`, max `0.0850`, mean `0.0590`, std `0.0174`.

## Models and Reproducibility

- **Primary model:** `Pipeline([StandardScaler(), Ridge(alpha=1.0, random_state=42)])` (`m3.3-creator-ridge-v1`). Ridge regularization is well-suited for high-dimensional small-sample tabular regression (`86` encoded training features vs. `6` training rows) and avoids unstable unregularized weights.
- **Baseline model:** `DummyRegressor(strategy="mean")`, which always predicts the training-set mean target value.
- **Environment:** Python `3.13.17`, `scikit-learn 1.10.0`, `numpy 2.6.0`, `scipy 1.18.1`, `joblib 1.6.0`.
- **Random seed:** Fixed `RANDOM_STATE = 42` for deterministic splitting and fitting.

## Data Splitting and Leakage Prevention

1. **Outcome isolation:** Input features come exclusively from M3.2 `build_creator_prediction_features(dataset)`, which never reads current-campaign `campaign_results`.
2. **Primary holdout split:** `train_test_split(test_size=0.25, random_state=42)` produces **6 training rows** and **2 test rows**.
3. **Training-only preprocessing:** `creator_preprocessor()` (`TabularPreprocessor`) and `StandardScaler` are fit strictly on the 6 training rows and then applied to the 2 test rows. On this split, the encoded matrix has **86 features** (rather than 87 on the full dataset) because test-only categories (e.g., `tier=mega`) are not leaked into the training vocabulary and are handled via `tier__unknown = 1.0`.
4. **Campaign-grouped check:** A secondary 2-fold `GroupKFold` grouped by `campaign_id` (4 train / 4 test per fold) refits preprocessing, baseline, and Ridge independently per fold to measure unseen-campaign behavior.

## Preliminary Evaluation Metrics

### Holdout Split (`6` train / `2` test, `random_state=42`)

| Model | Split | MAE | RMSE | R² |
| --- | --- | ---: | ---: | ---: |
| `DummyRegressor(strategy="mean")` | Train (`n=6`) | `0.01655` | `0.01723` | `0.0000` |
| `DummyRegressor(strategy="mean")` | Test (`n=2`) | `0.01561` | `0.01954` | `-1.7597` |
| `StandardScaler + Ridge(alpha=1.0)` | Train (`n=6`) | `0.00021` | `0.00023` | `0.9998` |
| `StandardScaler + Ridge(alpha=1.0)` | Test (`n=2`) | `0.00377` | `0.00459` | `0.8475` |

Individual holdout test predictions:

| Creator ID (prefix) | Campaign ID (prefix) | Actual | Baseline Predicted | Ridge Predicted |
| --- | --- | ---: | ---: | ---: |
| `f041be86` | `35825fea` | `0.05907` | `0.06291` | `0.06546` |
| `9fc6e21f` | `e77e66e3` | `0.03554` | `0.06291` | `0.03669` |

### Campaign-Grouped 2-Fold CV (`4` train / `4` test per fold)

| Fold | Held-Out Campaign | Baseline MAE / RMSE / R² | Ridge MAE / RMSE / R² |
| --- | --- | --- | --- |
| Fold 1 | `e77e66e3` (`technology` / `youtube`) | `0.02133` / `0.02282` / `-0.8178` | `0.00366` / `0.00510` / `0.9094` |
| Fold 2 | `35825fea` (`beauty` / `instagram`) | `0.01703` / `0.02090` / `-1.1574` | `0.00758` / `0.00948` / `0.5564` |
| **Overall** | Both campaigns (`n=8`) | `0.01918` / `0.02188` / `-0.5799` | `0.00562` / `0.00761` / `0.8090` |

## Saved Artifacts and Inference Reuse

Running `python -m app.ml.creator_model` from `backend/` trains and saves:
- `backend/models/creator_performance_v1.joblib` — fitted `model`, `baseline_model`, `preprocessor_state`, `feature_names`, `target_name`, `model_version`, and full evaluation dict.
- `backend/models/creator_performance_v1.meta.json` — human-readable JSON sidecar with model metadata, `feature_names`, fitted `preprocessor_state`, and evaluation results (without pickled estimators).

Note: `backend/models/` is ignored by `.gitignore`, matching repository policy for generated model artifacts.

Reusable inference function:
```python
from app.ml.creator_model import predict_creator_performance

prediction = predict_creator_performance(creator_features)
# -> {"target": "campaign_engagement_rate", "predicted_value": ..., "model_version": "m3.3-creator-ridge-v1"}
```

## Limitations

1. **Dataset size is critically small (`n=8`):** A 2-row test set and 2-campaign group CV cannot produce statistically reliable error estimates or R² confidence intervals.
2. **Severe feature-to-sample ratio (`p=86` vs. `n_train=6`):** Even with Ridge regularization, near-perfect training R² (`0.9998`) shows how easily the model interpolates 6 training points.
3. **Synthetic deterministic data:** M3.1 outcomes were generated from deterministic formulas tied to baseline snapshot fields, so strong fit metrics reflect synthetic formula recovery rather than real creator behavior.
4. **No prior campaign history:** All M3.1 historical performance averages (`historical_avg_*`) are missing (`None`), so the model has zero real signal on those columns.
5. **Untuned hyperparameters & single target:** Only default `alpha=1.0` and `campaign_engagement_rate` are implemented; hyperparameter tuning and multi-target prediction (CTR, conversions, ROAS) should wait for a larger, realistic dataset.

## Reproduction and Tests

From `backend/`:

```bash
python -m app.ml.creator_model
python -m unittest tests.test_synthetic_dataset tests.test_feature_engineering tests.test_creator_model -v
```

Result: **16 tests passed (`0.111s`)**, covering:
- Existing final-result target construction and exclusion of non-final results (`test_creator_model.py`).
- Deterministic reproducibility, train/test separation, group CV execution, and verification that mutating test targets does not affect fitted model predictions.
- `joblib` model + JSON metadata save/load round-trip and identical predictions in memory vs. from disk.
- Graceful handling of missing numeric values and unseen categories during inference.
- Minimum-example validation error on tiny inputs.
