# Optimization UI Requirements

## Scope

This document describes a frontend-only preparation preview for a future budget optimizer. The current UI uses fixed illustrative mock data. It does not calculate allocations, call an API, or claim any combination is optimal.

## Interface

The dashboard includes a **Budget allocation preview** with two switchable display states:

1. **Sample options** compares a mock feasible combination with a mock infeasible combination. It shows creator count, mega-creator count, planned spend, selected combination summary, creator-wise spend, budget utilization, and individual constraint checks.
2. **No feasible result** displays a clear message that no creator combination or spend plan is available, along with the constraints that failed.

The result components live under `frontend/src/components/optimization/`:

- `CreatorComparison` — compares named combinations and labels each as a feasible or infeasible mock.
- `BudgetAllocationSummary` — shows total campaign budget, planned allocation, remaining budget, utilization, and creator counts.
- `CreatorSpendingBreakdown` — lists creator IDs, follower counts, tier, posts, cost per post, total cost, budget share, and explicitly mock expected reach/conversions.
- `BudgetUtilization` — shows allocated/remaining amounts and a labelled progress bar.
- `OptimizationResults` — composes results or the no-feasible state.
- `ConstraintWarnings` — lists passed or violated constraints with actual values and limits.

All sample combinations are marked **mock**. “Feasible” means only that the hard-coded sample passes the displayed sample constraints; it does not mean an optimizer selected it or proved it optimal. Expected performance values are mock estimates, not model output.

## Mock constraints and examples

The fixed example uses a campaign budget of **₹10,00,000** with these constraints:

| Constraint | Mock rule |
| --- | --- |
| Minimum creators | At least 4 |
| Mega creators | At most 2 creators with 1M+ followers |
| Posts per creator | At most 3 |
| Single-creator spend | At most 35% of total campaign budget (₹3,50,000) |
| Total planned creator spend | Cannot exceed ₹10,00,000 |

The balanced sample contains four creators, two mega creators, and a total planned spend of ₹8,50,000. Its remaining budget is ₹1,50,000 and its displayed utilization is 85%. The highest per-creator allocation is ₹3,00,000 (30% of total budget); no creator has more than three posts.

The reach-led sample is labelled **infeasible mock**: ₹10,80,000 planned spend, three mega creators, a creator with four posts, and one creator receiving 38% of the total budget. These violations are fixed examples and are not computed by an optimizer.

## Frontend data requirements (proposed)

These TypeScript shapes are UI needs, not existing database fields or finalized API contracts:

- **Campaign request/context:** campaign ID, total budget, currency, objective, planned dates, target platforms/categories, and constraint settings.
- **Candidate creator:** stable creator ID, display label, platform, follower count, tier definition, relevant metrics, eligibility, and provenance/as-of timestamp.
- **Creator pricing:** currency, cost per post, deliverable/post count, rate basis, and any per-creator minimum/maximum.
- **Combination/result:** result ID, scenario name, explicit status (`feasible`, `infeasible`, `optimal`, or `timeout` as agreed), creator IDs, posts, cost per post, total cost, budget remaining, utilization, and constraint checks/violations.
- **Performance estimate:** expected outcome metrics (for example reach, conversions, ROI), units, ranges/uncertainty where available, source model/run ID, and an explicit mock/synthetic provenance marker. Keep predicted performance separate from observed campaign results.
- **Audit metadata:** optimization run ID, solver/model version, creation timestamp, run duration, and structured diagnostics.

The UI must not treat solver status, feasibility, or optimality as interchangeable. It must not add up, rebalance, or “fix” a server result in the browser. If returned values are inconsistent (such as allocation total above budget while status says feasible), show an error/warning and preserve the response for debugging.

## Future backend dependencies

- An authenticated, versioned optimization API and OpenAPI/Pydantic request/response schemas.
- A real campaign and creator schema, creator eligibility data, validated currency/rate semantics, and licensed data.
- Agreed definitions for mega-creator thresholds, post/deliverable unit, budget-share denominator, creator minimum/maximum spend, and rounding.
- Server-side solver status and diagnostics, including infeasible constraints, timeout/unknown states, and whether a result is proven optimal or only feasible.
- Versioned ML prediction outputs for expected performance, with uncertainty and provenance kept distinct from solver allocations and AI-generated explanations.
- Loading, empty, input-validation, API-failure, stale-result, and no-feasible response contracts.
- Contract tests for budget arithmetic, all hard constraints, returned status, scenario determinism, and response-to-UI mapping.

## Mock-data safety

Every displayed example is fixed mock data using generated creator IDs (`creator_mock_*`). The UI has no backend integration or optimization logic. Keep the **MOCK** and **Illustrative** labels visible, and do not describe these combinations as real creator recommendations or mathematically optimal allocations.
