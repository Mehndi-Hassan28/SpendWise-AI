# Campaign Budgets & Business Constraints Report — M4.1

> [!WARNING]
> **Problem Definition Only (No Solver Yet):** This milestone defines and validates the campaign budget optimization problem, constraints, eligibility rules, and objectives. **No OR-Tools solver is implemented yet.** Any M3.1 example data and attached M3.3–M3.5 ML estimates remain **synthetic and preliminary**.

## Summary

Aligned directly with existing SQLAlchemy models (`Brand`, `Campaign`, `Creator`, `CreatorPlatformProfile`, `CreatorMetricSnapshot`, `CampaignParticipation`) and M3.1–M3.5 modules. No frontend files, database schemas, or existing API endpoints were modified.

## Files Created

- `backend/app/schemas/optimization.py` — strict Pydantic v2 schemas (`extra="forbid"`, `allow_inf_nan=False`) for optimization inputs, constraints, candidates, objectives, eligibility results, and validation reports.
- `backend/app/optimization/__init__.py` — Phase 4 optimization package marker.
- `backend/app/optimization/constraints.py` — reusable constraint-cap calculation, creator eligibility screening, pre-solver feasibility checks, objective definitions, unsupported-constraint registry, and M3.1 dataset adapter (`build_optimization_problem_from_dataset`).
- `backend/tests/test_budget_constraints.py` — 6 unit tests covering M3.1 integration, invalid budgets/currency, allocation caps, eligibility exclusions, contradictory/infeasible constraints, and warnings.

## Supported Optimization Objectives

Grounded exclusively in existing M3.2–M3.4 outputs (no invented conversion or revenue predictors):

| Objective | Direction | Expression | Source Modules | Requires ML |
| --- | --- | --- | --- | --- |
| `maximize_expected_engagements` (default) | Maximize | `sum(x_i * avg_views_i * deliverables_i * predicted_engagement_rate_i)` | M3.3 `creator_model`, M3.4 `campaign_model` | Yes |
| `maximize_expected_impressions` | Maximize | `sum(x_i * avg_views_i * deliverables_i)` | M3.2 `feature_engineering`, M3.4 `campaign_model` | No |
| `maximize_engagement_rate` | Maximize | `sum(x_i * expected_engagements_i) / sum(x_i * expected_impressions_i)` | M3.3 `creator_model`, M3.4 `campaign_model` | Yes |

## Supported Constraints & Validation Rules

All schemas enforce `extra="forbid"` and `allow_inf_nan=False`. Domain enums reuse `PLATFORMS`, `CREATOR_TIERS`, and `CAMPAIGN_OBJECTIVES` from `app.db.models.mixins`.

| Constraint | Field(s) | Validation Rule |
| --- | --- | --- |
| Total campaign budget | `total_budget_usd`, `currency` | Must be `> 0`, finite; currency fixed to `"USD"` (matching DB invariant). |
| Roster size | `min_creators`, `max_creators` | Both `>= 1`; `min_creators <= max_creators`. |
| Per-creator spend floor/cap | `min_allocation_per_creator_usd`, `max_allocation_per_creator_usd` | Floor `>= 0`, cap `> 0`; floor `<=` cap, floor `<= total_budget_usd`, and `min_creators * floor <= total_budget_usd`. |
| Per-creator budget share | `max_budget_share_per_creator` | In `(0, 1]`. Tightest effective cap = `min(total_budget_usd, max_allocation_per_creator_usd, total_budget_usd * max_budget_share_per_creator)`. Floor must not exceed effective cap. |
| Campaign risk ceiling | `max_risk_score`, `max_risk_level` | Score in `[0, 1]` (default `0.35`, matching `Campaign.risk_ceiling`); optional level cap (`LOW`/`MEDIUM`/`HIGH`) checked against M3.5 cutoffs (`0.34`, `0.67`). |
| Platform eligibility | `allowed_platforms` | Non-empty allow-list validated against backend `PLATFORMS`. |
| Category/niche eligibility | `required_categories` | Non-empty case-folded allow-list matching `primary_category` or `niche`. |
| Region/language eligibility | `allowed_countries`, `required_language` | ISO-2 uppercase country codes (`country_code`); normalized `primary_language`. |
| Mega-creator limit | `max_mega_creators` | `>= 0`; matches `tier == "mega"` (`CreatorPlatformProfile.tier`). |
| Trust & safety filters | `min_trust_score`, `require_active`, `exclude_suspicious_spike` | Uses M3.2 `trust_score`, `is_active`, and `suspicious_spike_flag`. |
| Deliverables & duration | `min_deliverables_per_creator`, `max_deliverables_per_creator`, `start_date`, `end_date`, `campaign_duration_days` | Min `<=` max; both dates required together with `end_date >= start_date`; duration must match `(end_date - start_date).days + 1` when both given. |
| Candidate uniqueness & fees | `candidates`, `min_fee_usd`, `max_fee_usd` | Unique `creator_id`; fees `> 0`; `min_fee_usd <= max_fee_usd`. |

### Pre-Solver Feasibility Checks (`validate_optimization_problem`)

1. **`INSUFFICIENT_ELIGIBLE_CREATORS` (error):** Fewer eligible creators remain than `min_creators`.
2. **`MEGA_CREATOR_LIMIT_INFEASIBLE` (error):** Reaching `min_creators` forces more `mega` creators than `max_mega_creators`.
3. **`MIN_COST_EXCEEDS_BUDGET` (error):** The `min_creators` lowest-cost eligible creators exceed `total_budget_usd`.
4. **Warnings (non-blocking):** `ML_MODEL_UNAVAILABLE`, `ML_ESTIMATES_NOT_ATTACHED`, `RISK_CEILING_STRICTER_BY_LEVEL`, and `PARTIAL_BUDGET_UTILIZATION_CAP` (when `max_creators * max_budget_share_per_creator < 1.0`).

Note: `min_possible_budget_usd` and `max_possible_budget_usd` are computed strictly from eligible creators' fee bounds and allocation caps.

## Unsupported Constraints (Explicitly Documented)

1. **Audience demographic overlap** (`age`/`gender`/location breakdown) — `audience_summary` is `null` in M3.1.
2. **Deduplicated cross-creator reach** — current M3.4 baseline sums additive impressions.
3. **Conversion, attributed revenue, and ROAS objectives** — not yet predicted by M3.3/M3.4.
4. **Competitor exclusivity history & booking-calendar availability** — not present in backend models.
5. **Multi-currency FX conversion** — backend database enforces `USD` only (unlike the illustrative ₹ mock UI in [`OPTIMIZATION_UI_REQUIREMENTS.md`](../../requirements/OPTIMIZATION_UI_REQUIREMENTS.md)).

## Preliminary M3.1 Dataset Screening (`is_synthetic: true`)

With `min_creators = 2`, `max_creators = 4`, `max_budget_share_per_creator = 0.50`, and M3.3 predictions attached:

| Campaign | Eligible / Total | Potentially Feasible | Effective Per-Creator Cap (USD) | Min Possible Spend (USD) | Max Possible Spend (USD) | Issues |
| --- | --- | --- | ---: | ---: | ---: | --- |
| `synthetic_campaign_001` (`beauty` / `instagram`) | `2 / 8` | `true` | `6,000.00` | `570.00` | `900.00` | `[]` |
| `synthetic_campaign_002` (`technology` / `youtube`) | `2 / 8` | `true` | `6,000.00` | `1,290.00` | `2,020.00` | `[]` |

## Tests and Results

Ran from `backend/`:

```bash
python -m pytest -q
```

Result: **`88 passed in 2.17s`** (`0` failed) — all `82` existing repository tests plus `6` new tests in `backend/tests/test_budget_constraints.py`.

## Limitations

1. **No solver yet:** Feasibility screening checks necessary bounds only (roster count, mega count, min-cost sum); exact combinatorial optimization belongs to the upcoming OR-Tools milestone.
2. **Risk is campaign-level, not additive:** M3.5 computes risk on the selected combination's predicted engagement and HHI concentration, so final risk-ceiling enforcement must occur inside/after solver selection.
3. **Synthetic data & fixed currency:** M3.1 has only 8 synthetic creators (`2` eligible per campaign under exact platform + category matching) and strictly USD pricing.
