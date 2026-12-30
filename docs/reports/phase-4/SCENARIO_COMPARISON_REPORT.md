# M4.5 Scenario Comparison

## Methodology

`backend/app/optimization/comparison_service.py` consumes an M4.4 `AlternativeScenarioSet` and compares the outcomes already returned by M4.3. It does not invoke a solver, create predictions, or mutate scenarios. The first recommendation-eligible scenario in the generated set is the comparison baseline. Scenario deltas are value minus baseline; they remain `null` when either side lacks the metric.

Predicted impressions, engagements, and engagement rate are kept distinct. Budget comparisons include total allocation, remaining budget, absolute differences, utilization as a percentage of the common campaign budget, and impressions or engagements per allocated USD where available. Creator count, risk score, risk level, and constraint validation are also reported.

## Ranking logic

Three rankings are returned separately: expected engagements, expected impressions, and expected engagement rate. Only scenarios with `AVAILABLE` or `DUPLICATE` status and a valid constraint result enter rankings. Higher metric values rank first. Exact or numerically negligible ties share a rank, and deterministic scenario-name ordering stabilizes the result list. Infeasible, unavailable, and error scenarios remain visible in metric comparisons with their status and explanation but are never ranked as recommendations.

The strongest scenario is reported independently for each objective. The service does not declare a universal winner. Budget utilization and outcome-per-dollar measures are comparison fields, not additional objectives or claims of causal return.

## Outputs and missing data

`ScenarioComparisonResult` includes objective rankings, per-scenario metric comparisons and baseline differences, risk trade-offs, constraint validation details, warnings, campaign budget, baseline name, and synthetic-data provenance. Missing outcome or risk values remain `null` and produce warnings where relevant. The result labels outcomes as `predicted_pre_campaign_estimates`, separate from actual campaign results.

## Limitations

Comparisons inherit M4.1–M4.4's supported metrics and M3.3/M3.5 prediction limitations. A baseline is only selected when at least one scenario is recommendation-eligible. Efficiency ratios are descriptive calculations over predicted outcomes and allocated budget; they do not establish marginal returns or actual performance. M3.5 risk scores remain preliminary campaign-level estimates. Synthetic provenance is carried through and does not support real-world performance claims.

## Tests

`backend/tests/test_comparison_service.py` covers metric and baseline differences, budget utilization and efficiency, objective-specific rankings, ties, missing values, risk trade-offs, and infeasible scenarios. Full backend suite result: **104 passed in 2.14s**, using `python -m pytest -q --basetemp=.pytest-tmp` from `backend/`.
