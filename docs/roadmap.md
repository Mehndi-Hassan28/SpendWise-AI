# SpendWise-AI Development Roadmap

> Historical baseline plan. For current, evidence-based milestone status, see [development-roadmap.md](development-roadmap.md).

> **Current Position:** `M1.1 — Repository Foundation` (awaiting human review).  
> Each milestone must meet its exit criteria before dependent milestones begin.

## Milestone Dependency Graph

```mermaid
flowchart TD
    P1["Phase 1: Foundation Audit (Done)"] --> M11["M1.1: Repository Foundation (Current)"]
    M11 --> M12["M1.2: Docker & Service Scaffolding"]
    M12 --> M2["M2: Data Layer & Synthetic Dataset"]
    M2 --> M3["M3: ML Performance & Risk Engine"]
    M2 --> M4["M4: OR-Tools Budget Optimizer (Data Schema)"]
    M3 --> M4
    M3 --> M5["M5: LangGraph Agent Orchestration"]
    M4 --> M5
    M2 --> M6A["M6.1: UI Shell & Creator Explorer"]
    M4 --> M6B["M6.2: Campaign & Optimizer Workbench"]
    M5 --> M6B
    M6A --> M6B
    M6B --> M7["M7: Hardening, Testing & Demo Readiness"]
```

---

## Milestones Overview

| Milestone | Status | Depends On | Primary Goal |
| :--- | :--- | :--- | :--- |
| **Phase 1 — Foundation Audit** | Complete | — | Inspect environment, host constraints, and risks |
| **M1.1 — Repository Foundation** | Current (review) | Phase 1 | Git init, `.gitignore`, `.env.example`, README, core docs |
| **M1.2 — Infrastructure & Service Scaffolding** | Pending | M1.1 | Docker Compose, pinned base images, empty healthy FastAPI + Next.js + Postgres shells |
| **M2 — Data Layer & Synthetic Dataset** | Pending | M1.2 | PostgreSQL schema, Alembic migrations, calibrated synthetic data generator, creator/campaign CRUD API |
| **M3 — ML Performance & Risk Engine** | Pending | M2 | Feature pipeline, scikit-learn baseline, XGBoost predictor, risk/anomaly scorer, attribution, prediction API |
| **M4 — OR-Tools Budget Optimizer** | Pending | M2, M3 | Deterministic MIP/CP-SAT allocator, constraints, Pareto scenarios, infeasibility diagnostics, optimizer API |
| **M5 — LangGraph Agent Orchestration** | Pending | M3, M4 | Mock-first provider-independent LLM adapter, stateful LangGraph workflow, grounded brief API |
| **M6 — Frontend Decision Workbench** | Pending | M2–M5 | Next.js + TypeScript UI connecting creator explorer, risk details, optimizer scenarios, and agent briefs |
| **M7 — Hardening & Demo Readiness** | Pending | M6 | Security checks, automated test suite, memory/latency verification, reproducible demo guide |

---

## Detailed Milestone Breakdown

### M1.1 — Repository Foundation *(Current)*
- **Deliverables:** Git repository initialized on `main`, `.gitignore`, `.env.example`, `README.md`, `docs/architecture/architecture.md`, `docs/roadmap.md`, `docs/architecture/decisions.md`.
- **Exit Criteria:** Clean read-only audit of all docs, no secrets or fake code committed, approved by human reviewer.

### M1.2 — Infrastructure & Service Scaffolding
- **Depends On:** M1.1 approval.
- **Deliverables:** `docker-compose.yml` (`postgres:16-alpine`, `python:3.12-slim` backend, `node:22-alpine` frontend) tuned with explicit memory limits; minimal FastAPI `/health` + Alembic config; minimal Next.js + TypeScript shell; dependency manifests and lockfiles.
- **Exit Criteria:** `docker compose up` starts all three services cleanly, health checks pass, and memory usage stays viable on the `3.7 GiB` host baseline.

### M2 — Data Layer & Calibrated Synthetic Dataset
- **Depends On:** M1.2.
- **Deliverables:** Relational schema (`creators`, `creator_metrics`, `campaigns`, `prediction_runs`, `optimization_runs`, `campaign_allocations`, `agent_reports`), Alembic migration, deterministic synthetic data generator with documented priors/noise/fraud-like anomalies, idempotent seed script, validated CRUD endpoints under `/api/v1`.
- **Exit Criteria:** Clean DB migration + seed works from scratch; API tests cover CRUD, validation errors, and empty/edge cases; synthetic provenance metadata is exposed on responses.

### M3 — ML Performance & Risk Engine
- **Depends On:** M2.
- **Deliverables:** Shared train/serve feature pipeline, scikit-learn baseline model, XGBoost performance/ROI model, uncertainty interval estimation, risk/anomaly scoring model, feature attribution (e.g., SHAP or model-native contributions), artifact versioning/metadata registry, `/api/v1/ml/*` endpoints, training/evaluation CLI script.
- **Exit Criteria:** Offline evaluation metrics beat baseline on held-out split; artifacts reload deterministically at startup; prediction endpoint passes unit and contract tests; limitations of synthetic data are documented.

### M4 — OR-Tools Budget Optimization Engine
- **Depends On:** M2, M3.
- **Deliverables:** Google OR-Tools formulation supporting total budget cap, per-creator min/max spend or selection bounds, category/platform diversification, risk ceiling, and optional exclusivity rules; multi-scenario sweep (conservative, balanced, aggressive); clear infeasibility diagnostics; bounded solver timeout; `/api/v1/optimize/*` endpoints.
- **Exit Criteria:** Unit tests verify constraint satisfaction, deterministic results, timeout handling, and graceful `INFEASIBLE` responses.

### M5 — LangGraph Agent Orchestration
- **Depends On:** M3, M4.
- **Deliverables:** Provider-independent LLM interface defaulting to deterministic `mock` mode; LangGraph workflow (Gather Context → Risk Critique → Scenario Comparison → Structured Brief); read-only tool wrappers over DB/ML/optimizer artifacts; numeric consistency check; fallback handling; `/api/v1/agents/*` endpoints.
- **Exit Criteria:** End-to-end brief generation works offline with `LLM_PROVIDER=mock`; swapping provider requires config only; outputs cite verified run IDs and exact numbers.

### M6 — Next.js Decision Workbench UI
- **Depends On:** M2 for initial shell (`M6.1`); M4 & M5 for full workflow (`M6.2`).
- **Deliverables:** Typed API client aligned to OpenAPI; Creator Explorer with filters/sorting; Creator Detail with performance & risk breakdown; Campaign Builder & Budget Optimizer UI with scenario comparison charts; Agent Intelligence Brief viewer; loading, empty, and error states; visible `synthetic` / `mock` provenance badges.
- **Exit Criteria:** Complete user flow (explore creator → configure campaign → predict & optimize → generate brief) passes cleanly without console or API errors.

### M7 — Hardening, Testing & Demo Readiness
- **Depends On:** M6.
- **Deliverables:** Automated smoke/integration test run, security checklist review (secrets, CORS, validation, prompt-injection safeguards), RAM/latency check across Docker services, updated `README.md` with reproducible quickstart and demo script.
- **Exit Criteria:** Clean clone boots via Docker Compose and passes the full demo scenario and automated test suite.
