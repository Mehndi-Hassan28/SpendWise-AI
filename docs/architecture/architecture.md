# SpendWise-AI System Architecture

> **Status:** As-built architecture for the M1–M12 implementation. Release and live browser verification status is tracked in the [final verification checklist](../FINAL_VERIFICATION_CHECKLIST.md).

## 1. System Overview

SpendWise-AI is a decision-support platform that helps brands allocate influencer marketing budgets with quantitative rigor and explainable reasoning.

The platform answers three core questions for a campaign:

1. **Who should we evaluate?** — Structured creator profiles, audience signals, cost benchmarks, and historical performance.
2. **What outcome and risk should we expect?** — Preliminary tabular estimates of engagement alongside heuristic risk scoring.
3. **How should we allocate the budget?** — Deterministic mathematical optimization subject to hard campaign constraints, accompanied by a grounded narrative brief.

```mermaid
flowchart LR
    User["Brand Strategist / User"] --> UI["Next.js + TypeScript Frontend"]
    UI -->|"REST / JSON (OpenAPI)"| API["FastAPI Modular Monolith"]
    API --> DB[("PostgreSQL")]
    API --> ML["ML Engine (scikit-learn / XGBoost)"]
    API --> OPT["Budget Optimizer (Google OR-Tools)"]
    API --> AGT["Agent Orchestrator (LangGraph)"]
    AGT -->|"Read-only Tools"| DB
    AGT -->|"Read-only Tools"| ML
    AGT -->|"Read-only Tools"| OPT
    AGT -->|"Provider Adapter (Mock-First)"| LLM["Mock or External LLM Provider"]
    ML --> ART[("Versioned Model Artifacts")]
```

---

## 2. Modular Monolith Architecture

SpendWise-AI uses a **modular monolith** backend inside a single FastAPI service rather than distributed microservices.

### Why a Modular Monolith?
- **Resource efficiency:** Minimizes baseline RAM/CPU overhead, important on constrained development machines (`3.7 GiB` host RAM baseline observed in Phase 1 audit).
- **Operational simplicity:** One backend container, one migration pipeline, one OpenAPI schema, and straightforward local debugging.
- **Clear extraction seams:** Internal domain packages communicate through typed Python interfaces and Pydantic schemas so compute-heavy components (ML training, solver workers) can later be split into background jobs or separate services if scale demands it.

### Planned Backend Module Boundaries

| Module (`backend/app/...`) | Responsibility | Must NOT Do |
| :--- | :--- | :--- |
| `core/` | Settings (`pydantic-settings`), structured logging, security helpers, error handling | Contain business rules or SQL queries |
| `db/` | SQLAlchemy models, engine/session management, Alembic migrations | Embed HTTP routing or LLM logic |
| `schemas/` | Versioned Pydantic v2 request/response DTOs | Access database sessions directly |
| `api/v1/` | HTTP routing, input validation, response serialization, status codes | Perform ML training, raw optimization modeling, or prompt assembly |
| `services/` | Application use-case orchestration and run persistence | Leak FastAPI request objects into domain engines |
| `ml/` | Feature engineering, model training, evaluation, artifact loading, inference, risk scoring, attribution | Call external LLMs or mutate campaign allocations |
| `optimization/` | OR-Tools problem formulation, constraint validation, solving, infeasibility diagnostics, scenario sweeps | Invent predicted metrics or call LLMs |
| `agents/` | LangGraph state graph, read-only tool wrappers, prompt construction, output verification, mock-first LLM adapter | Run raw SQL, bypass schema validation, or compute financial math |

---

## 3. Frontend, Backend & Database Boundaries

### Frontend Boundary (`Next.js + TypeScript`)
- Owns presentation, navigation, interactive filters, charts, scenario comparison views, and form validation.
- Communicates with the backend **exclusively** via the versioned REST API (`/api/v1`).
- Never connects directly to PostgreSQL, ML artifacts, OR-Tools, or external LLM providers.
- Uses TypeScript types aligned with the backend OpenAPI specification.
- Renders explicit provenance badges (e.g., `Synthetic Data`, `Mock Brief`, `Model Version`, `Run ID`).

### Backend Boundary (`FastAPI + Python 3.12`)
- Single source of truth for business logic, authorization, validation, ML inference, optimization, and agent orchestration.
- Exposes typed OpenAPI documentation and lightweight health/readiness endpoints.
- Loads and validates the versioned creator model artifact and JSON sidecar on demand; the in-process cache key includes both files so replacement invalidates cached bundles.
- Runs with explicit solver time limits and bounded worker counts.

### Database Boundary (`PostgreSQL`)
- Source of truth for structured state and auditability:
  - **Core entities:** creators, creator metric snapshots, campaigns, campaign requirements.
  - **Analytical records:** ML prediction runs, risk scores, model metadata/version references.
  - **Decision records:** optimization runs, candidate allocations, constraint configurations, solver status.
  - **Explanation records:** agent reports, cited artifact IDs, provider mode (`mock` vs. external LLM), timestamps.
- All schema changes are managed exclusively through Alembic migrations.
- No ad-hoc unparameterized SQL is permitted.

---

## 4. ML, Optimization & Agent Responsibilities

A foundational invariant of SpendWise-AI is **strict responsibility separation**:

| Engine | Primary Role | Input | Output | Guarantees |
| :--- | :--- | :--- | :--- | :--- |
| **ML Engine** (`scikit-learn`) | Estimate creator/campaign engagement and assess risk | Validated creator + campaign features | Engagement estimates with residual-based intervals, heuristic risk scores, and evaluation metadata | Shared train/serve feature transforms; point-in-time snapshot/history cutoffs; versioned artifact and sidecar; reproducible synthetic training provenance |
| **Optimization Engine** (`Google OR-Tools`) | Select creators under budget and business constraints | Candidate creators, engagement estimates, risk scores, budget & business constraints | Feasible creator selection, fee bounds, binding constraints, objective value, scenario comparisons | Hard constraint validation and explicit solver status with bounded solve time. Selection is binary; there is no spend-to-return curve, so budget can remain unallocated. |
| **Agent Orchestrator** (`LangGraph`) | Synthesize grounded intelligence | Read-only tool access to DB records, ML predictions, risk flags, and optimization runs | Structured recommendation, risk caveats, trade-off narrative, numeric references | Validated claims grounded in available evidence; provider-independent adapter; deterministic fallback is configurable |

---

## 5. End-to-End Data Flow

```mermaid
sequenceDiagram
    participant U as User (Next.js UI)
    participant A as FastAPI API
    participant DB as PostgreSQL
    participant ML as ML Engine
    participant O as OR-Tools Optimizer
    participant G as LangGraph Agent

    U->>A: 1. Create / select campaign & constraints
    A->>DB: Persist campaign definition
    A->>DB: Fetch eligible creator profiles & metrics
    A->>ML: 2. Predict performance, uncertainty & risk scores
    ML-->>A: Structured predictions + feature drivers
    A->>DB: Persist prediction run (with model version)
    A->>O: 3. Optimize budget under hard constraints
    O-->>A: Allocation plan + solver status + diagnostics
    A->>DB: Persist optimization run & allocations
    A->>G: 4. Request intelligence brief for run IDs
    G->>DB: Read-only lookup of verified run artifacts
    G-->>A: Structured brief (mock or LLM provider)
    A->>DB: Persist agent report + provider metadata
    A-->>U: Return unified decision package
```

### Current Data Provenance
- The canonical creator model is trained from the deterministic `m2.1-generator-synthetic-v1` dataset. Its artifact and sidecar record the contract/schema versions, feature fingerprint, seed, generator identity, and training configuration.
- Creator training and serving share the canonical feature builder. Historical and snapshot inputs are cutoff at the campaign prediction date to avoid using future observations.
- The model estimates engagement rate only. It does not predict conversions, revenue, or ROAS. Evaluation is small and synthetic; intervals use residual error and are not guarantees. Risk thresholds remain preliminary heuristics.
- Seeded records and derived API/UI outputs identify their synthetic source where the response contract provides provenance.

---

## 6. Security Boundaries

### Trust Boundaries
1. **Browser → FastAPI API:** Untrusted external input. Protected via strict Pydantic validation, explicit CORS allowlist, request size caps, and optional API-key/auth middleware.
2. **FastAPI → PostgreSQL:** Internal Docker network only. Database port is not exposed publicly in production-like configurations; all access uses SQLAlchemy parameterized queries and least-privilege credentials.
3. **FastAPI → External LLM Provider (optional):** External egress boundary. Only minimal, structured, non-secret campaign/metric context is sent. API keys live strictly in environment variables.
4. **LLM Input/Output Handling:** Creator bios, campaign notes, and any free-text fields are treated as **untrusted data** to mitigate prompt injection. Agent outputs are validated against Pydantic schemas and checked against source run figures; the agent has **no write tools** and **no shell/network execution tools**.
5. **Secrets & Configuration:** `.env` files, keys, and raw datasets are excluded via `.gitignore`. Only documented placeholders appear in `.env.example`.

### Operational Safeguards
- **Bounded compute:** Hard timeouts on OR-Tools solves and LLM API calls.
- **Graceful degradation:** Automatic fallback to deterministic mock briefs when external LLM credentials are absent or calls fail.
- **Auditability:** Every prediction, optimization, and brief is persisted with a `run_id`, timestamp, input snapshot, and model/provider version.
- **Container isolation:** Non-root execution where feasible, pinned LTS base images (`python:3.12-slim`, `node:22-alpine`, `postgres:16-alpine`), and per-service memory limits.

---

## 7. Runtime and API Flow

- The browser calls the FastAPI `/api/v1` routes through the typed frontend API client. It does not read model files or access PostgreSQL directly.
- The backend validates campaign and creator inputs, applies point-in-time feature enrichment, and loads the model bundle and sidecar through the M8 contract checks.
- Optimization enforces candidate eligibility and fee constraints. Because the objective selects creators rather than optimizing continuous spend-to-return curves, a feasible plan may leave budget unused.
- The agent workflow builds an evidence ledger and validates the response against it. The local mock adapter is deterministic; external adapters and fallback behavior are configuration controlled.
- Setup, demo commands, current verification evidence, and environment blockers are recorded in the [README](../../README.md), [demo script](../demo/DEMO_SCRIPT.md), and [final verification checklist](../FINAL_VERIFICATION_CHECKLIST.md).

## 8. Scalability Path (Post-Hackathon)

The modular monolith is structured to evolve incrementally without rewrites:
1. Move long-running training/optimization sweeps behind an async task queue (e.g., ARQ/Celery + Redis).
2. Extract `ml/` inference or `optimizer/` solvers into dedicated worker containers if CPU/RAM contention grows.
3. Add authentication/RBAC, multi-tenant workspace isolation, and rate limiting backed by shared state.
4. Swap calibrated synthetic ingestion for licensed external data connectors behind a unified ingestion interface.
5. Add automated evaluation/monitoring for model drift and data quality.
