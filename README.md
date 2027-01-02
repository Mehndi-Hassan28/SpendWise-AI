# SpendWise-AI

An AI-powered **creator investment intelligence platform** designed to help brands evaluate creators, predict campaign performance, assess risks, and optimize influencer marketing budgets using machine learning, deterministic mathematical optimization, and grounded AI agents.

> **Current Position:** M1–M12 implementation is in place for final review. The M8 versioned Ridge artifact is validated by the application loader. Predictions remain preliminary and are trained on synthetic data; live browser-to-backend verification is environment-dependent and is not claimed by this guide.

---

## Project Objective

SpendWise-AI turns creator marketing spend from guesswork into an auditable decision workflow:

1. **Evaluate Creators** — Aggregate audience quality, engagement metrics, content consistency, cost structure, and historical performance.
2. **Predict Campaign Performance** — Predict creator `campaign_engagement_rate` with symmetric validation-set residual standard error bounds (`scikit-learn` Ridge vs `XGBoost` CPU comparison, winning model saved reproducibly), combined with a deterministic pre-campaign impressions heuristic (`avg_views * deliverables_count * 2`). Conversions, EMV, and ROI are **not** predicted by ML.
3. **Assess Risks** — Flag engagement anomalies, follower volatility, audience mismatch, brand-safety concerns, and concentration risk.
4. **Optimize Budgets** — Allocate influencer budgets deterministically across creators under real-world business constraints using mathematical optimization.
5. **Explain Decisions** — Generate concise, grounded executive briefs citing exact database, ML, and optimizer outputs without hallucinated calculations.

---

## Approved Technology Stack

| Layer | Technology | Role |
| :--- | :--- | :--- |
| **Frontend** | Next.js + TypeScript | Interactive dashboard, creator explorer, budget optimizer, and brief viewer |
| **Backend** | FastAPI + Python 3.12 | Modular monolith REST API, validation, and orchestration |
| **Database** | PostgreSQL 16 (SQLAlchemy 2.x, Psycopg 3, Alembic) | Relational store for creators, campaigns, metrics, runs, and audit records |
| **ML Engine** | Scikit-learn + XGBoost (CPU) | Preliminary engagement-rate prediction (Ridge vs XGBoost comparison), RSE bounds, and heuristic risk scoring |
| **Optimization** | Google OR-Tools | Deterministic MIP/CP-SAT budget allocation under hard constraints |
| **AI Agents** | LangGraph | Stateful workflow orchestrating tool-grounded evaluation and executive briefs |
| **LLM Integration** | Mock-first, OpenAI-compatible adapter | Deterministic offline fallback with stdlib HTTP support for free tiers (Gemini, Groq, OpenRouter) and local Ollama |
| **Data Strategy** | Calibrated synthetic dataset (initial) | Realistic, documented synthetic data prior to any external dataset integration |
| **Packaging** | Docker Compose | Reproducible multi-service environment with pinned LTS base images |

---

## Core Architectural Principle

SpendWise-AI strictly separates prediction, optimization, and explanation:

- **ML (`scikit-learn`, `xgboost-cpu`)** predicts `campaign_engagement_rate` with residual standard error bounds and computes heuristic risk signals.
- **Optimization (`Google OR-Tools`)** computes mathematically valid budget allocations.
- **Agents (`LangGraph`)** run a single 5-node linear `StateGraph` (`validate_campaign_input` → `predict_campaign` → `assess_campaign_risk` → `optimize_budget` → `generate_recommendation`) plus `HistoricalCreatorRiskProvider` and a grounded explanation adapter (`deterministic_mock` fallback or free OpenAI-compatible / Ollama endpoint).

The LLM never performs arithmetic or invents financial projections.

---

## Repository Layout

```text
SpendWise-AI/
├── .env.example          # Documented placeholder configuration
├── .gitignore            # Repo hygiene rules
├── docker-compose.yml    # Local Compose stack (PostgreSQL, migrate, backend, frontend)
├── README.md             # Project overview and local setup guide
├── docs/                 # Architecture, setup, requirements, roadmap, and reports
│   ├── architecture/     # System architecture and ADRs
│   ├── requirements/     # Frontend and optimization requirements
│   ├── setup/            # Installation and Docker instructions
│   ├── reports/          # Phase 3–6 milestone reports
│   └── development-roadmap.md
├── backend/              # FastAPI + Python 3.12 modular monolith
│   ├── Dockerfile        # Multi-stage python:3.12-slim non-root image
│   ├── alembic.ini       # Alembic config (reads DATABASE_URL from settings)
│   ├── alembic/          # Migration environment, template, and versions/
│   ├── app/              # FastAPI app, core config/errors/middleware, db, schemas, API v1
│   └── tests/            # Pytest unit and regression suite
├── frontend/             # Next.js + TypeScript workbench
├── backend/data/         # Versioned synthetic seed data
├── backend/models/       # Model metadata; artifact generated reproducibly when absent
└── .github/workflows/    # Backend, PostgreSQL, frontend, and Compose CI
```

---

## Documentation

- [Development Roadmap](docs/development-roadmap.md) — Existing phases, verified milestone status, dependencies, and remaining work.
- [System Architecture](docs/architecture/architecture.md) — System overview, modular monolith design, boundaries, data flow, and security model.
- [Architecture Decision Records](docs/architecture/decisions.md) — Approved technology, runtime, data, and design decisions.
- [Phase 3 reports](docs/reports/phase-3/README.md) — M3.1–M3.7 data, ML, risk, evaluation, and API reports.
- [Phase 3 final report](docs/reports/phase-3/PHASE_3_FINAL_REPORT.md)
- [Phase 4 reports](docs/reports/phase-4/README.md) — M4.1–M4.6 optimization reports.
- [Phase 4 final report](docs/reports/phase-4/PHASE_4_FINAL_REPORT.md)
- [Phase 5 LangGraph workflow design](docs/reports/phase-5/LANGGRAPH_WORKFLOW_DESIGN.md) — M5.1–M5.7 workflow, grounded recommendations, and mock-first explanation adapter.
- [Phase 6 frontend workbench report](docs/reports/phase-6/FRONTEND_WORKBENCH_REPORT.md)
- [Phase 6 frontend testing report](docs/reports/phase-6/FINAL_TESTING_REPORT.md)
- [Docker setup](docs/setup/DOCKER_SETUP.md)
- [Five-minute demo script](docs/demo/DEMO_SCRIPT.md)
- [M7 final report](docs/reports/phase-7/M7_FINAL_REPORT.md)
- [Final verification checklist](docs/FINAL_VERIFICATION_CHECKLIST.md)
- [Frontend data requirements](docs/requirements/FRONTEND_DATA_REQUIREMENTS.md)
- [Optimization UI requirements](docs/requirements/OPTIMIZATION_UI_REQUIREMENTS.md)
- [AI agent UI requirements](docs/requirements/AI_AGENT_UI_REQUIREMENTS.md)

---

## Local Development Guide

### Prerequisites

- **Docker Engine** and **Docker Compose** (v2/v5+)
- **Git**
- Optional (for running tests outside Docker): **Python 3.12**

### 1. Environment Setup

Create `.env` from `.env.example` only when a local `.env` does not already exist, then replace placeholder secrets locally. This command preserves an existing `.env`. Never commit `.env` (it is ignored by Git).

```bash
test -f .env || cp .env.example .env
```

Required variables validated by Docker Compose (fail-fast if omitted):
- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`
- `DATABASE_URL` (must match `POSTGRES_*` values above)
- `APP_SECRET_KEY`

**Password encoding note:** If `POSTGRES_PASSWORD` contains special URL characters, percent-encode them inside `DATABASE_URL` (for example: `@` → `%40`, `#` → `%23`, `/` → `%2F`, `:` → `%3A`). Bare `postgresql://` URLs are automatically normalized to the installed Psycopg 3 driver (`postgresql+psycopg://`).

### 2. Validate Configuration and Start the Stack

```bash
docker compose config --quiet
docker compose up --build -d
```

Startup order enforced by Compose:
1. **`db`** (`postgres:16-alpine`) starts on an internal-only Docker network with a persistent named volume (`postgres_data`), tuned for low-RAM machines (`shared_buffers=64MB`, `work_mem=2MB`, `max_connections=30`, `mem_limit: 256m`). No host port is exposed by default.
2. **`migrate`** (one-shot container using the backend image, non-root `appuser`, `restart: "no"`) waits for `db` to become healthy and runs `alembic -c alembic.ini upgrade head`.
3. **`backend`** (FastAPI, non-root `appuser`, `BACKEND_WORKERS=1`) waits for `db` health and successful `migrate` completion, then binds **`127.0.0.1:8000`** only.
4. **`frontend`** (Next.js standalone server) waits for backend health and binds **`127.0.0.1:3000`** only.

The database starts with an empty campaign and creator catalog. Load the committed, reproducible synthetic demo records with the idempotent seed command:

```bash
docker compose exec backend python -m app.db.seed
```

The seed command is safe to rerun for the same seed identity. These synthetic records support the demo workflows and are labeled as synthetic; they are not live social metrics.

### 3. Migration Behavior

- Migrations **never** run automatically during FastAPI startup or lifespan.
- Schema changes run exclusively via the one-shot `migrate` service (or manually via `docker compose run --rm migrate`).
- The backend includes an initial domain schema revision in `backend/alembic/versions/`; `alembic upgrade head` applies the checked-in schema migration.

### 4. Health and Readiness Checks

- **Liveness** (independent of PostgreSQL; used by Docker container `HEALTHCHECK`):
  ```bash
  curl -i http://127.0.0.1:8000/api/v1/health
  ```
  Returns HTTP `200` with `status: "ok"` even if PostgreSQL is temporarily unavailable.

- **Readiness** (runs a lightweight `SELECT 1` database check via Psycopg 3 **and** verifies the required ML model artifact is present and loadable):
  ```bash
  curl -i http://127.0.0.1:8000/api/v1/ready
  ```
  Returns HTTP `200` (`status: "ready"`, `checks: {"database": "ok", "ml_model": "ok"}`) when both PostgreSQL and the ML artifact are ready, and HTTP `503` (`status: "not_ready"`, with `checks.database` as `"unavailable"` / `"not_configured"` and/or `checks.ml_model` as `"missing"` / `"invalid"` / `"unavailable"`) otherwise—never exposing credentials, file paths, SQL internals, or stack traces.

### 5. Logs and Troubleshooting

```bash
docker compose ps
docker compose logs -f backend
docker compose logs migrate
docker compose logs db
docker stats --no-stream
```

Common checks:
- **Compose config error on startup:** Ensure `.env` exists and defines all required variables (`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DATABASE_URL`, `APP_SECRET_KEY`).
- **Database auth failure:** Confirm `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB` match `DATABASE_URL`, and percent-encode special characters in `DATABASE_URL`.
- **Host port collision on `8000`:** Change `BACKEND_PORT` in `.env` (PostgreSQL is internal-only and does not collide with host port `5432`).
- **Re-run migrations:** `docker compose run --rm migrate`

### 6. Safe Shutdown and Persistent Storage

```bash
# Stop and remove containers & networks while PRESERVING database data
docker compose down
```

PostgreSQL data is stored in the named Docker volume **`postgres_data`** and persists across `docker compose down` and `docker compose up -d`.

> **Warning:** Running `docker compose down -v` permanently **deletes** the `postgres_data` volume and all local database data. Avoid `-v` unless you intentionally want a clean wipe.

### 7. Running checks

The backend test suite uses Python 3.12. It builds the deterministic creator model artifact automatically when absent:

```bash
# Inside a pinned Python 3.12 container (no host Python dependency)
docker run --rm --user root \
  -v "$(pwd)/backend:/workspace:ro" \
  -w /workspace \
  -e PYTHONDONTWRITEBYTECODE=1 \
  spendwise-ai-backend:local \
  sh -c "pip install --no-cache-dir -q -r requirements-dev.txt && python -m pytest -q -o cache_dir=/tmp/pytest_cache"
```

Or with a local Python 3.12 virtual environment:

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v
```

Frontend checks from `frontend/`: `npm ci`, `npm run typecheck`, `npm run lint`, and `npm run build`. For PostgreSQL integration tests, provide `TEST_POSTGRES_URL` pointing at an isolated disposable PostgreSQL 16 database whose name follows the safety rule (`test`, `test_*`, or `*_test`). Never point it at the local Compose data database.

---

## Project Status

| Phase / Milestone | Status |
| :--- | :--- |
| Phase 1 — Foundation Audit | Complete |
| M1.1 — Repository Foundation | Complete |
| M1.2 — Backend Foundation | Complete |
| M1.4 — Database Foundation | Complete |
| M1.5 — Infrastructure Integration | Complete (pending review) |
| M2 — Data Layer & Calibrated Synthetic Dataset | Complete; see [M2 report](docs/reports/phase-2/M2_FINAL_REPORT.md) |
| M3.1–M3.7 — ML Performance & Risk Engine | Complete; preliminary and synthetic (see Phase 3 report) |
| M4.1–M4.6 — Intelligent Budget Optimization | Complete; preliminary predictions and synthetic data (see Phase 4 report) |
| M5.1–M5.7 — LangGraph Agent Orchestration | Complete; deterministic workflow and provider-independent mock adapter (see Phase 5 design report) |
| M6 — Next.js Decision Workbench UI | Implemented; live browser E2E remains environment-dependent |
| M7 — Hardening, Testing & Demo Readiness | Implemented; see [M7 final report](docs/reports/phase-7/M7_FINAL_REPORT.md) for verified checks and blockers |
| M8 — ML Model Artifact Alignment | Complete; versioned artifact contract, feature fingerprint, provenance, point-in-time features, serving parity, and loader checks are implemented. Canonical Ridge artifact was installed and verified. |
| M9–M10 — Integration & Reliability | Complete; prediction/risk/optimization workflows and API response contracts were aligned with focused regressions. |
| M11–M12 — UI, Documentation & Demo Readiness | Implementation and documentation complete; typecheck and lint are the focused frontend checks. Live browser-to-backend verification remains unverified in this environment. |

---

## Local Resource Notes

Container images use **`python:3.12-slim`**, **`postgres:16-alpine`**, and **`node:22-alpine`**. Compose includes memory limits for the database, backend, and frontend. The local full-stack RAM and browser E2E benchmarks are not claimed unless recorded as run in the [final verification checklist](docs/FINAL_VERIFICATION_CHECKLIST.md).

## ML pipeline, provenance, and limits

The creator model predicts campaign engagement rate. Offline rows use historical creator snapshots cut off at the campaign prediction time; serving uses the same feature contract. Model bundles and sidecars record the artifact contract, feature schema version and deterministic fingerprint, evaluation metadata, and training provenance. The loader rejects missing, stale, or incompatible contracts. The current synthetic generator dataset is versioned as `m2.1-generator-synthetic-v1`; its deterministic seed and configuration are recorded in model provenance. The canonical model and sidecar are `backend/models/creator_performance_v1.joblib` and `backend/models/creator_performance_v1.meta.json`.

To deliberately train a separate artifact (do not point outputs at canonical paths during review), run from `backend/`:

```bash
python -c 'from app.ml.creator_model import train_creator_model, save_creator_model; b=train_creator_model(); save_creator_model(b, model_path="/tmp/creator-review.joblib", metadata_path="/tmp/creator-review.meta.json")'
```

Training is reproducible for the pinned synthetic generator and configuration. The model does not establish real-world creator performance: the dataset is synthetic and small, metrics are preliminary, and prediction intervals reflect validation residual error rather than guaranteed outcomes. It does not predict conversions, revenue, or ROAS. Risk classifications are heuristic signals. Budget optimization is a deterministic constrained allocation and can leave budget unspent when constraints or candidate quality require it.

## API and main workflows

All application routes use the `/api/v1` prefix. Liveness and readiness are `GET /health` and `GET /ready`. Domain APIs cover authentication, brands, creators/profiles/snapshots, campaigns, participations, and results. ML routes include `POST /ml/predict/creator`, `POST /ml/predict/campaign`, `POST /ml/assess/risk`, and `GET /ml/evaluation/summary`. Optimization routes include `POST /optimization/allocate`, `/optimization/scenarios`, and `/optimization/compare`. Agent workflows are exposed through `POST /agents/analyze` and `/agents/explain`. Authenticated routes require the configured local auth flow; see the generated OpenAPI page at `http://127.0.0.1:8000/docs` while the backend is running.

The demo sequence creates a campaign, selects creators, reviews prediction and risk evidence, audits campaign performance, and runs constrained optimization. The detailed commands and operator cues are in [the demo script](docs/demo/DEMO_SCRIPT.md).
