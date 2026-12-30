# M4.2 OR-Tools Optimization Engine

## Implementation

`backend/app/optimization/engine.py` implements campaign roster selection and budget allocation with Google OR-Tools CP-SAT (`ortools==9.14.6206`). `optimize_campaign()` first calls the M4.1 `validate_optimization_problem()` function, which continues to own eligibility, risk, and prediction behavior. The engine consumes those eligibility results and predictions without duplicating M3 logic.

## Mathematical approach

For each eligible creator `i`, the model has a Boolean selection variable `y_i` and an integer allocation variable `a_i` measured in cents. The model enforces the campaign budget, minimum and maximum roster sizes, each creator's fee and allocation bounds, and the optional mega-creator cap. Creator eligibility also carries the M4.1 platform, category, geography, language, active status, trust, risk, suspicious-spike, and deliverables checks.

The engagements and impressions objectives maximize the corresponding M4.1 prediction multiplied by `y_i`. Predictions are scaled to integer coefficients for CP-SAT. Engagement rate is the ratio of total predicted engagements to total predicted impressions for the selected roster. The engine solves this fractional objective with Dinkelbach updates: each CP-SAT iteration maximizes `E - qI`, then updates `q` from the chosen roster's `E/I`. It stops when the scaled ratio stabilizes or after 30 iterations.

Allocation variables allow any cent value between the effective minimum and maximum, but the current M3 predictions do not model a response to spending above creator fee minimums. Therefore an optimal allocation uses the least valid allocation for each selected creator; unused budget remains unallocated. Allocation remains a solver variable so all budget and individual caps are enforced directly.

## Solver configuration

- Solver: OR-Tools CP-SAT.
- Currency precision: integer cents.
- Search: one worker and random seed zero for reproducible results.
- Engagement-rate ratio: up to 30 deterministic parametric solves.
- If the engagement-rate ratio does not stabilize within 30 iterations, the result includes a warning that ratio optimality was not confirmed.
- A missing required prediction, pre-solver infeasibility, solver error, or no feasible solution returns an empty allocation and a structured status/warning.

## Result shape

`OptimizationResult` contains selected creators with each allocation and available creator-level predictions; total allocated and remaining USD; aggregate impressions, engagements, and impressions-weighted engagement rate when supported; solver status and objective value; warnings; and synthetic-data provenance (`is_synthetic`, `data_source`).

## Limitations

M4.1's unsupported-constraint list remains applicable, including audience demographic overlap, deduplicated reach, conversion/revenue/ROAS, booking calendars, and foreign exchange. The current prediction outputs are creator-level estimates and do not vary with allocation amount, so the engine cannot infer marginal returns from spending more on a creator. Engagement-rate optimization uses predicted impressions and engagements and returns no roster when the required values are missing. CP-SAT results are optimal for the encoded model when status is `OPTIMAL`; this does not establish real-world campaign performance. Dataset-generated inputs retain their synthetic labels, and synthetic-data results are not evidence of optimal real-world performance.

## Tests

`backend/tests/test_optimization_engine.py` covers each objective, budget and individual allocation limits, infeasibility, missing predictions, malformed empty candidate lists, and deterministic output. The complete backend test suite is intended to be run with `pytest` from `backend/` after installing `requirements-dev.txt`.
