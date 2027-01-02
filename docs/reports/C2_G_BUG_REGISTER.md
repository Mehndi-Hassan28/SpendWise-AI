# C2-G Bug Register

Audit findings for the five core SpendWise-AI workflows. Findings and fixes
preserve unrelated staged, unstaged, and untracked work.

## Confirmed bugs

### SW-C2G-001 — Shortlisted creators can be replaced or omitted in AI workflows

- **Priority:** P1
- **Feature:** Creator performance prediction, campaign risk analysis, budget
  optimization, and grounded AI recommendations
- **Reproduction:** Have more than 25 active creators sorted by display name.
  Select creators outside the first 25 in Creator Discovery, then open Trend
  Scout and generate recommendations. If none of the selected IDs are in the
  loaded first 25, Trend Scout falls back to the first eight loaded creators and
  submits those instead. If only some selected IDs are loaded, it submits only
  that subset. In Budget Optimization, selected IDs outside the loaded first 25
  are silently omitted. Campaign Auditor also intersects campaign participation
  IDs with that capped bundle list and can forecast only a subset of an assigned
  campaign roster.
- **Root cause:** `WorkflowProvider.refreshSharedData` loads detailed bundles for
  only the first 25 creator records. Consumers do not consistently load their
  required IDs or reject incomplete input; Trend Scout specifically substitutes
  a fallback roster when an explicit shortlist has no matches.
- **Affected files:**
  - `frontend/src/components/workflow/workflow-context.tsx`
  - `frontend/src/components/ai-studio/trend-scout-view.tsx`
  - `frontend/src/components/ai-studio/campaign-auditor-view.tsx`
  - `frontend/src/components/optimization-preview.tsx`
- **Regression tests:** Verify explicit selection never triggers the fallback
  roster; partial or missing requested IDs are surfaced instead of silently
  omitted; and the required-ID load set includes IDs beyond the default page.
  Provider/API integration for those IDs is source-reviewed, not runtime-tested.
- **Status:** Fixed with explicit-ID hydration and fail-closed selection in the
  AI workflows. Nine dependency-free regression tests pass under Node 26.5.1.
  Browser E2E remains unavailable in this environment.

### SW-C2G-002 — Trend Scout falls back to unrelated creators when a campaign category has no matches

- **Priority:** P2
- **Feature:** Trend Scout
- **Reproduction:** Open Trend Scout with an active campaign whose target category
  has no creator match in the loaded catalog, leave the shortlist empty, and run
  the analysis. The category-filtered pool is empty, so the previous fallback
  submitted the first eight creators regardless of category.
- **Root cause:** Trend Scout used the first eight loaded creators whenever its
  candidate pool was empty, including when a campaign category constraint
  excluded every creator.
- **Affected files:**
  - `frontend/src/components/ai-studio/trend-scout-view.tsx`
  - `frontend/src/lib/workflow-creator-selection.ts`
- **Regression tests:** Verify an unmatched campaign category produces no
  candidates and a missing category uses only the bounded default roster.
- **Status:** Fixed. Nine dependency-free selection regression tests pass under
  Node 26.5.1.

### SW-C2G-003 — Workflows silently drop shortlisted creators without platform profiles

- **Priority:** P2
- **Feature:** Trend Scout, Campaign Auditor, and budget optimizer
- **Reproduction:** Shortlist two creators where one has no platform profile,
  then run a workflow. The profileless creator is silently removed from the
  request while the workflow proceeds with the other creator.
- **Root cause:** Callers filtered missing profiles after resolving creator IDs,
  without reporting that an explicitly requested creator was unusable.
- **Affected files:**
  - `frontend/src/lib/workflow-creator-selection.ts`
  - `frontend/src/components/ai-studio/trend-scout-view.tsx`
  - `frontend/src/components/ai-studio/campaign-auditor-view.tsx`
  - `frontend/src/components/optimization-preview.tsx`
- **Regression tests:** Verify explicit selection resolution reports creators
  without profiles instead of proceeding with a partial roster. Caller wiring
  is source-reviewed; component behavior is not runtime-tested.
- **Status:** Fixed. Nine dependency-free selection regression tests pass under
  Node 26.5.1.

### SW-C2G-004 — Campaign Auditor can show stale results after a campaign switch

- **Priority:** P2
- **Feature:** Campaign Auditor and shared campaign workflow
- **Reproduction:** Switch from campaign A to campaign B while A's participation
  and result requests are pending, then let A's responses finish after B's.
  The prior implementation allowed A's rows and totals to replace B's data.
- **Root cause:** The observed-data loader applied every completed response
  without checking whether it still belonged to the active campaign request.
- **Affected files:**
  - `frontend/src/components/ai-studio/campaign-auditor-view.tsx`
- **Regression tests:** No component-level harness is installed. The loader now
  ignores stale request completions; delayed-response browser verification is
  still required.
- **Status:** Fixed in source; race behavior remains unverified at runtime.

## Audited with no confirmed defect

- Campaign CRUD persistence and validation paths have API test coverage in the
  repository. This pass source-reviewed those paths, but could not execute their
  tests in the available Python environment.
- Creator model prediction and campaign risk endpoints validate inputs, mark
  preliminary/synthetic provenance, and return structured errors. Runtime tests
  could not be executed in the current Python environment.
- OR-Tools distinguishes infeasible constraints from solver errors at the API
  boundary. The documented unallocated-budget behavior follows the current
  binary-roster objective and is not recorded as a defect.
- Recommendation generation builds an evidence ledger and verifies adapter
  output against allow-listed facts; deterministic fallback is explicit and
  grounded. No fabricated-claim defect was confirmed in this pass.
- Authentication still stores access and refresh JWTs in browser
  `localStorage`; this is a known security risk, but changing it requires a
  coordinated backend/cookie/CSRF design and is not treated as a safe targeted
  fix during the active merge.
- Reviewed tenant-scoped campaign access, catalog write RBAC, transaction
  persistence, and standardized backend error envelopes; no additional
  confirmed defect was established by source inspection.

## Workflow verification matrix

| Workflow | Current evidence | Still unverified |
|---|---|---|
| Campaign and creator CRUD / creator discovery | Source reviewed; frontend TypeScript and ESLint pass. | API persistence, pagination, and shortlist handoff were not exercised against a backend in this pass. |
| Creator prediction and Influencer Intel | Frontend request/response types reviewed against backend Pydantic schemas; source and static checks pass. | Backend model tests and live prediction calls could not run. |
| Trend Scout / grounded recommendations | Selection regressions pass; request payloads and response fields were source-reviewed against backend contracts. | Full agent workflow, evidence ledger, and browser interaction were not run. |
| Campaign Auditor | Stale request guard is typechecked and linted; selection regressions pass. | Campaign-switch race, campaign prediction/risk calls, and observed-data rendering need delayed-response/browser or live API verification. |
| Budget optimizer | Explicit selection resolution is regression-tested; frontend payload types were source-reviewed against optimization schemas. | OR-Tools allocation, infeasible handling, scenarios, and comparison were not executed in this pass. |

## Verification constraints and current evidence

- Host runtime is Node 26.5.1 while the frontend requires Node 22. No Node 22
  binary/version manager was found; an isolated offline npm recovery attempt
  failed because the Node 22 package is not cached.
- Host runtime is Python 3.14.6; Python 3.12, a project virtual environment,
  and pytest are unavailable. The backend suite command exits with
  `No module named pytest`.
- The only frontend regression file is
  `frontend/tests/workflow-creator-selection.test.mjs`; its nine tests pass
  when invoked directly. There is no frontend test script or component test
  harness, so the Campaign Auditor request-race fix has no automated component
  regression test yet.
- Frontend TypeScript and ESLint pass under Node 26.5.1. These checks do not
  replace verification under the declared Node 22 runtime.
- Docker daemon socket access is denied.
- No browser or Playwright is installed; all interactive workflows remain
  unverified end to end.
- PostgreSQL integration tests additionally require the opt-in disposable test
  database described in `backend/tests/test_postgres_integration.py`.
- The merge commit was created with the staged whitespace findings preserved:
  trailing spaces on the date line in
  `docs/reports/CONSOLIDATION_AND_AUDIT_REPORT.md` and blank lines at EOF in
  three AI Studio route files and `frontend/src/components/optimization-preview.tsx`.
  No staged source file was edited to resolve them because the optimizer also
  has unrelated unstaged work. `git diff --check` passes for current unstaged
  changes, and the current Stage 1 index is whitespace-clean.
