# Frontend Workbench Report

**Status:** M6 code-complete for API integration & static verification; live end-to-end browser-to-backend verification pending running full stack (`backend` + `db` + ML artifact).

**Base commit:** `main` (`b7949de`) with uncommitted local M6 fixes and preserved M7 auth-UI drafts (not yet committed).

## Implemented Screens (Live `/api/v1` Integrations)

All workbench screens import typed clients from `frontend/src/lib/api/` rather than local mock fixtures:

- **Dashboard (`/dashboard`)** — loads live counts and records from `GET /api/v1/brands`, `/campaigns`, `/creators`, and `/ml/evaluation/summary`. Displays loading, error-with-retry, empty, and loaded-page truncation notices when totals exceed page limits.
- **Campaign Creation (`/campaigns/new`)** — submits live `POST /api/v1/campaigns` (and inline `POST /api/v1/brands`). Enforces required fields, finite positive budgets (including optional brand monthly budget), `[0, 1]` risk ceiling, date ordering, and brand-dropdown truncation notice.
- **Creator Discovery (`/creators`)** — paginated `GET /api/v1/creators`, creator/profile/snapshot management, deactivation, and `POST /api/v1/ml/predict/creator`. Displays accurate total snapshot counts (`snapshotTotalsByProfile`), loading/empty/error states, and roster selection handoff links.
- **Campaign Performance (`/campaigns/performance`)** — paginated campaign list, live campaign update/delete, participation assignment, immutable campaign result logging, aggregated live KPIs, truncation notices (`participations`, `results`, `creators`), and finite positive budget / `[0, 1]` risk-ceiling validation on updates.
- **Risk Analysis (`/risk-analysis`, `/ai-studio/campaign-auditor`)** — calls `POST /api/v1/ml/predict/campaign`, `POST /api/v1/ml/assess/risk`, and `GET /api/v1/ml/evaluation/summary`. Preserves `0` risk ceiling (no silent `|| 0.35` or `|| 15000` fallbacks), clears stale predictions on rerun/failure, displays campaign/creator truncation notices, and surfaces evaluation-summary errors instead of swallowing them.
- **Budget Optimization (`/budget-optimization`, `/ai-studio/budget-optimization`)** — calls `POST /api/v1/optimization/allocate`, `/scenarios`, and `/compare`. Validates finite budgets, strict integer min/max creator bounds, risk/share bounds, and infeasible `422` diagnostics. Computes utilization from the solved plan's own budget, clears stale scenarios on failure, displays campaign/creator truncation notices, and shows scenario comparison errors with retry.
- **AI Recommendations (`/ai-recommendations`, `/ai-studio/trend-scout`, `/ai-studio/influencer-intel`)** — calls `POST /api/v1/agents/analyze` and decoupled `POST /api/v1/agents/explain` (`Re-explain (M5-B)`). Displays workflow trace, node timings, merged workflow warnings, adapter warnings, grounded allow-listed evidence, immutable Evidence Ledger with provenance badges, caveats, and creator/campaign truncation notices. Never fabricates AI results when upstream calls fail.

Note: Local auth-UI work (`frontend/src/app/login/page.tsx`, `frontend/src/app/register/page.tsx`, `frontend/src/components/auth/auth-context.tsx`, and token-refresh/auth additions in `client.ts`, `index.ts`, `types.ts`, `layout.tsx`, `app-shell.tsx`) is preserved as separate M7-scoped uncommitted work.

Orphaned mock fixture files (`frontend/src/data/mock/*`, `frontend/src/components/agents/mock-agent-responses.ts`) remain unused in the repo and are imported by zero components.

## M6 Fixes Applied in This Pass

- **Dashboard (`dashboard.tsx`):** Added loaded-page truncation banner when brand, campaign, or creator totals exceed loaded limits and clarified KPI notes.
- **Campaign Creation (`campaign-creation.tsx`):** Validated optional brand typical monthly budget (finite, positive USD) and added brand-dropdown truncation notice.
- **Creator Discovery (`creator-discovery.tsx`):** Tracked `snapshotTotalsByProfile` from API `total` so snapshot count headers match stored snapshots.
- **Campaign Performance (`campaign-performance.tsx`):** Validated campaign update budget (finite, positive) and risk ceiling (`[0, 1]`).
- **Risk Analysis (`risk-analysis.tsx`):** Removed silent `|| 15000` / `|| 0.35` fallbacks, cleared stale prediction/risk state on rerun or error, added campaign/creator truncation notices, and surfaced `getEvaluationSummary` errors.
- **Budget Optimization (`optimization-preview.tsx`):** Derived utilization from `plan.summary.total_spending_usd + plan.summary.remaining_budget_usd`, tightened strict integer validation for min/max creators, cleared stale scenarios on error, and added campaign truncation notice.
- **AI Recommendations (`agent-workspace-preview.tsx`):** Bound recommendation panel, adapter warning, Evidence Ledger, caveats, and node timings to `explainResult` after M5-B re-explain, surfaced `explainResult` errors and merged workflow warnings, and added campaign truncation notice.

## Verification Results

### Frontend static & build checks (executed in `frontend/`)
- `npx tsc --noEmit` — **PASSED** (0 errors)
- `npm run lint` (`eslint .`) — **PASSED** (0 errors, 0 warnings)
- `NODE_OPTIONS=--max-old-space-size=1024 npm run build` — **PASSED** (18/18 static pages prerendered + standalone server prepared)
- `git diff --check` — **PASSED** (clean)
- Note: `frontend/package.json` defines no automated unit/E2E test script (`npm test` / Playwright are not installed).

### Targeted backend contract tests (executed read-only in cached `python:3.12-slim` + `sw_m7_venv`)
```text
pytest tests/test_agents_explain.py tests/test_evidence_ledger.py tests/test_adapter_and_creator_risk.py tests/test_workflow.py tests/test_brands_api.py tests/test_campaigns_api.py tests/test_creators_api.py tests/test_snapshots_api.py tests/test_participations_results_api.py -q
82 passed in 309.68s (0:05:09)
```

### Live integration verification status
- **Not verified in this pass:** No FastAPI backend was listening on `http://127.0.0.1:8000` during this session, and the gitignored ML artifact `backend/models/creator_performance_v1.joblib` is not built locally (it is built inside `backend/Dockerfile`).
- Accordingly, live browser click-through flows against FastAPI + PostgreSQL 16 (and live ML/OR-Tools/LangGraph HTTP calls) remain **unverified** until the full stack is started.

## Remaining Limitations & Follow-Up

- End-to-end live browser verification (both `API_AUTH_ENABLED=false` and `API_AUTH_ENABLED=true`) against running Docker Compose (`db` + `migrate` + `backend` + `frontend`) is pending (M7).
- List/dropdown selectors load bounded page sizes (e.g., 20–100 items) with truncation notices rather than full server-side pagination/typeahead across every screen.
- Model/optimization/agent outputs remain preliminary and synthetic where backed by the M2–M4 baseline.
- `frontend/src/data/mock/*` and `frontend/src/components/agents/mock-agent-responses.ts` are unused remnants and can be removed in a dedicated cleanup.
