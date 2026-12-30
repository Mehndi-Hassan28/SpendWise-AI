# M4.3 Creator Allocation Service

## Workflow

`backend/app/optimization/allocation_service.py` exposes `allocate_campaign()`. It accepts the structured M4.1 `OptimizationProblemInput`, optional existing M3.3 model bundle, and prediction attachment setting. It calls the M4.2 `optimize_campaign()` engine for validation, prediction attachment, creator selection, and cent-precision allocation. It then enriches selected creators from the supplied problem data and runs the existing M3.5 `assess_campaign_risk()` on the selected roster.

## Selection and risk logic

M4.1 remains authoritative for creator eligibility, fee bounds, creator caps, active status, supported platform/category/country/language filters, trust requirements, suspicious-spike rules, deliverables, and roster limits. M4.2 CP-SAT selects the roster for the configured engagements, impressions, or engagement-rate objective and enforces campaign and individual allocation limits.

M3.5 provides the campaign-level risk score and level. The service applies the configured maximum score and, when present, the configured risk-level threshold. If a roster breaches the ceiling, the service asks M4.2 to solve again with an exact-roster exclusion cut. This allows the existing solver to find another combination without implementing a second optimization algorithm. Search is limited to 100 roster attempts; if it reaches that limit, no recommendation is returned and the output status is `RISK_REJECTED`.

M3.5 does not produce individual creator risk scores. Each creator breakdown therefore exposes only supplied indicators such as trust, brand safety, audience authenticity, engagement volatility, and suspicious-spike flag. No individual risk score or missing input value is inferred.

## Allocation outputs

The returned `CreatorAllocationPlan` includes campaign/objective identifiers, feasibility, solver status, objective value, warnings, synthetic-data provenance, and a detailed breakdown for every recommended creator. Each breakdown contains the supplied profile fields, allocated USD, percentage of campaign budget, available predicted impressions/engagements/rate, and available risk indicators.

The summary contains creator count, total spend, remaining budget, and supported aggregate performance. A rejected or infeasible plan has an empty breakdown and zero recommended spend. `is_synthetic` and `data_source` are propagated from the input problem.

## Limitations

Risk restrictions are based on M3.5's preliminary campaign-level heuristic; the M3.5 model and thresholds are not independent proof of real-world safety. Its assessment is performed on M4.2's predicted roster and existing inputs. A risk-compliant result is only optimal for the M4.2 encoded objective among combinations the service reaches within its 100-roster search cap. Predictions do not change with spend, so this service cannot infer marginal performance from additional dollars. M4.1's unsupported constraints (including deduplicated reach, demographic overlap, conversion, revenue/ROAS, creator calendars, and foreign exchange) remain unsupported. Synthetic input results are labelled and do not establish real-world performance.

## Tests

`backend/tests/test_allocation_service.py` covers detailed breakdowns, percentages, budget totals, provenance, M3.5 risk rejection, retained M4.1 risk restrictions, and infeasible output. `backend/tests/test_optimization_engine.py` continues to cover M4.2 objective and solver behavior.
