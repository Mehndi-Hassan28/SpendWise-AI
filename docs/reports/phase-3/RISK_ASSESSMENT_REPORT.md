# Campaign Risk Assessment Report — M3.5

> [!WARNING]
> **Preliminary Heuristic & Synthetic Result:** Risk scores and thresholds (`preliminary-heuristic-v1`) are transparent rule-based heuristics evaluated on the tiny deterministic M3.1 synthetic dataset (**2 campaigns, 8 creator participations**) via M3.4 outputs. They are **not** empirically calibrated on real campaign failures or historical outcomes and must be treated as preliminary pipeline outputs only.

## Approach

Implemented in `backend/app/ml/risk_model.py` (`m3.5-campaign-risk-v1`), directly reusing:
- **M3.1:** `backend/data/synthetic/creator_campaign_seed_v1.json` via `load_dataset()` (including declared campaign `risk_ceiling`).
- **M3.2–M3.4:** `predict_campaigns_from_dataset()` from `backend/app/ml/campaign_model.py` (which reuses M3.2 features and the saved M3.3 creator prediction model).

No additional ML model was trained, no final `campaign_results` outcomes are used as inputs, and no frontend files or database schemas were modified.

## Risk Factors, Weights, and Documented Thresholds

Overall risk score is the weighted sum of four normalized factors in `[0.0, 1.0]`:

| Risk Factor | Weight | Primary Metric | `LOW` Condition | `MEDIUM` Condition | `HIGH` Condition |
| --- | ---: | --- | --- | --- | --- |
| `budget_overrun_risk` | `0.30` | `fee_to_budget_ratio` | `<= 0.80` (score `0.00–0.25`) | `0.80 < r <= 1.00` (score `0.34–0.66`) | `> 1.00` (score `0.70–1.00`) |
| `low_engagement_risk` | `0.25` | `expected_engagement_rate` | `>= 0.04` (score `0.00–0.15`; `0.08` ref.) | `0.02 <= r < 0.04` (score `0.35–0.65`) | `< 0.02` (score `0.70–1.00`) |
| `data_sufficiency_risk` | `0.25` | `impressions_coverage_ratio` + penalties | score `< 0.34` | `0.34 <=` score `< 0.67` | score `>= 0.67` (or `0` creators = `1.00`) |
| `creator_concentration_risk` | `0.20` | `HHI` & `max_share` | `max_share <= 0.40` **and** `HHI <= 0.30` | `max_share <= 0.60` **and** `HHI <= 0.50` | `max_share > 0.60` **or** `HHI > 0.50` |

Additional documented rules:
- **Overall risk level cutoffs:** `LOW` (`< 0.34`), `MEDIUM` (`0.34 <= score < 0.67`), `HIGH` (`>= 0.67`).
- **Missing/invalid factor inputs:** `budget_overrun_risk`, `low_engagement_risk`, and `creator_concentration_risk` assign `status: "insufficient_data"` and a neutral-cautious score of `0.50` (`MEDIUM`) rather than silently defaulting to `0.0`.
- **`data_sufficiency_risk` additive penalties (capped at `1.0`):** missing prediction coverage (`* 0.50`), missing impressions coverage (`* 0.40`), single-creator roster (`+0.20`), missing `mean_trust_score` (`+0.15`), missing `audience_relevance_score` (`+0.15`), and any clipped creator prediction (`+0.15`).
- **Concentration basis:** Uses creator shares of `expected_impressions` (`expected_impressions_share`), falling back to `fee_usd` shares (`fee_share`) if impressions are unavailable, or `unavailable` if neither exists.
- **Empty roster escalation:** When `creator_count == 0`, `overall_risk_level` is explicitly escalated to `HIGH` even though the weighted heuristic average would otherwise be `0.625` (`MEDIUM`).
- **Risk ceiling check:** Compares `overall_risk_score > risk_ceiling` when a valid `risk_ceiling` in `[0.0, 1.0]` is provided (informational flag `exceeds_risk_ceiling`; does not alter the score).

## Preliminary M3.1 Outputs

| Campaign ID (prefix) | Platform / Category | Overall Score | Overall Level | Risk Ceiling (`0.35`) | Budget Risk | Engagement Risk | Data Sufficiency | Concentration Risk (`basis: expected_impressions_share`) |
| --- | --- | ---: | --- | --- | --- | --- | --- | --- |
| `35825fea` | `instagram` / `beauty` | `0.140717` | **`LOW`** | Not exceeded (`false`) | `0.049` (`LOW`, `15.6%` of budget) | `0.080` (`LOW`, `5.86%` ER) | `0.000` (`LOW`, full coverage) | `0.530` (`MEDIUM`, max share `45.7%`, HHI `0.419`) |
| `e77e66e3` | `youtube` / `technology` | `0.180189` | **`LOW`** | Not exceeded (`false`) | `0.097` (`LOW`, `30.9%` of budget) | `0.144` (`LOW`, `4.17%` ER) | `0.000` (`LOW`, full coverage) | `0.576` (`MEDIUM`, max share `54.8%`, HHI `0.398`) |

Both campaigns score `LOW` overall primarily because fees are well below budget, predicted engagement exceeds `4%`, and all 4 creators have complete pre-campaign inputs. Their primary risk driver is **moderate creator concentration (`MEDIUM`)**, where the top creator contributes `45.7%` (Campaign 1) and `54.8%` (Campaign 2) of expected impressions.

## Input Validation and Error Handling

- Non-mapping `campaign_prediction` raises `ValueError`.
- Invalid `campaign_context`, invalid `creator_predictions`, non-mapping creator entries, out-of-range `expected_engagement_rate` (`> 1.0` or `< 0.0`), non-finite/bool numbers, and invalid `risk_ceiling` values are handled safely with explicit `warnings`.

## Tests and Reproduction

From `backend/`:

```bash
python -m app.ml.risk_model
python -m unittest tests.test_synthetic_dataset tests.test_feature_engineering tests.test_creator_model tests.test_campaign_model tests.test_risk_model -v
```

Result: **26 tests passed (`0.151s`)**, including 5 new tests in `backend/tests/test_risk_model.py` verifying:
- Structured M3.1 outputs, exact weight sum (`1.0`), `overall_risk_score == sum(weighted_score)`, and `risk_ceiling` comparison.
- Zero leakage when mutating every `campaign_results` row.
- `LOW`, `MEDIUM`, and `HIGH` overall risk classification and individual factor thresholds (including `fee_share` concentration fallback).
- Safe empty/missing-input handling and `HIGH` escalation for empty creator rosters.
- Graceful handling of invalid fields and `ValueError` for non-mapping root input.

## Limitations

1. **Uncalibrated heuristic thresholds:** Cutoffs (`0.80`/`1.00` budget ratio, `2%`/`4%` engagement rate, `0.40`/`0.60` max share, `0.30`/`0.50` HHI) and weights are transparent engineering heuristics, not learned from historical campaign losses.
2. **Small synthetic dataset:** M3.1 has only 2 campaigns and 8 creators, and M3.4 relies on M3.3 predictions trained on 6 of those same 8 rows.
3. **Unmodeled risk dimensions:** Brand-safety/spike flags (`suspicious_spike_flag`), audience overlap, contract/exclusivity risk, creator fraud history, and currency/FX volatility are not yet incorporated into risk scoring.
4. **Point-estimate inputs:** Risk scoring consumes M3.4 point estimates without predictive uncertainty bounds.
