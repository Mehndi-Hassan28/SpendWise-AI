# SpendWise-AI

An AI-powered **creator investment intelligence platform** designed to help brands evaluate creators, predict campaign performance, assess risks, and optimize influencer marketing budgets using machine learning, deterministic mathematical optimization, and grounded AI agents.

> **Current Milestone:** `M1.5 — Infrastructure Integration`
>
> Local Docker Compose orchestration (`db`, one-shot `migrate`, `backend`) is wired with health/readiness endpoints and Alembic migrations. Domain models, ML pipelines, optimization, agents, and frontend UI are planned for subsequent milestones.

---

## Project Objective

SpendWise-AI turns creator marketing spend from guesswork into an auditable decision workflow:

1. **Evaluate Creators** — Aggregate audience quality, engagement metrics, content consistency, cost structure, and historical performance.
2. **Predict Campaign Performance** — Estimate expected reach, conversions, earned media value (EMV), and ROI with uncertainty bounds using tabular ML.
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
| **ML Engine** | Scikit-learn + XGBoost | ROI/performance prediction, uncertainty estimation, and risk/anomaly scoring |
| **Optimization** | Google OR-Tools | Deterministic MIP/CP-SAT budget allocation under hard constraints |
| **AI Agents** | LangGraph | Stateful workflow orchestrating tool-grounded evaluation and executive briefs |
| **LLM Integration** | Mock-first, provider-independent adapter | Deterministic offline fallback with pluggable external LLM providers |
| **Data Strategy** | Calibrated synthetic dataset (initial) | Realistic, documented synthetic data prior to any external dataset integration |
| **Packaging** | Docker Compose | Reproducible multi-service environment with pinned LTS base images |

---

## Core Architectural Principle

SpendWise-AI strictly separates prediction, optimization, and explanation:

- **ML (`scikit-learn`, `XGBoost`)** predicts expected outcomes and risk signals.
- **Optimization (`Google OR-Tools`)** computes mathematically valid budget allocations.
- **Agents (`LangGraph`)** inspect verified outputs and draft grounded decision memos.

The LLM never performs arithmetic or invents financial projections.

---

## Repository Layout

```text
SpendWise-AI/
├── .env.example          # Documented placeholder configuration
├── .gitignore            # Repo hygiene rules
├── docker-compose.yml    # Local Compose stack (db, migrate, backend)
├── README.md             # Project overview and local setup guide
├── docs/                 # Architecture, roadmap, and ADRs
│   ├── architecture.md
│   ├── decisions.md
│   └── roadmap.md
├── backend/              # FastAPI + Python 3.12 modular monolith
│   ├── Dockerfile        # Multi-stage python:3.12-slim non-root image
│   ├── alembic.ini       # Alembic config (reads DATABASE_URL from settings)
│   ├── alembic/          # Migration environment, template, and versions/
│   ├── app/              # FastAPI app, core config/errors/middleware, db, schemas, API v1
│   └── tests/            # Pytest unit and regression suite
├── frontend/             # Next.js + TypeScript application (planned)
├── data/                 # Raw (gitignored) & synthetic seed data (planned: M2)
└── scripts/              # Data generation & training utilities (planned: M2–M3)
```

---

## Documentation

- [System Architecture](docs/architecture.md) — System overview, modular monolith design, boundaries, data flow, and security model.
- [Development Roadmap](docs/roadmap.md) — Sequential milestones, dependencies, deliverables, and exit criteria.
- [Architecture Decision Records](docs/decisions.md) — Approved technology, runtime, data, and design decisions.

---

## Local Development Guide

### Prerequisites

- **Docker Engine** and **Docker Compose** (v2/v5+)
- **Git**
- Optional (for running tests outside Docker): **Python 3.12**

### 1. Environment Setup

Copy `.env.example` to `.env` and replace all placeholder secrets locally. Never commit `.env` (it is ignored by Git).

```bash
cp .env.example .env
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
3. **`backend`** (FastAPI, non-root `appuser`, `BACKEND_WORKERS=1`, `mem_limit: 256m`) waits for `db` health and successful `migrate` completion, then binds **`127.0.0.1:8000`** only.

### 3. Migration Behavior

- Migrations **never** run automatically during FastAPI startup or lifespan.
- Schema changes run exclusively via the one-shot `migrate` service (or manually via `docker compose run --rm migrate`).
- Because `alembic/versions/` currently has no revisions yet (`M1.5` precedes domain models), `alembic upgrade head` completes cleanly as a no-op verifying database connectivity and Alembic wiring.

### 4. Health and Readiness Checks

- **Liveness** (independent of PostgreSQL; used by Docker container `HEALTHCHECK`):
  ```bash
  curl -i http://127.0.0.1:8000/api/v1/health
  ```
  Returns HTTP `200` with `status: "ok"` even if PostgreSQL is temporarily unavailable.

- **Readiness** (runs a lightweight `SELECT 1` check via Psycopg 3):
  ```bash
  curl -i http://127.0.0.1:8000/api/v1/ready
  ```
  Returns HTTP `200` (`status: "ready"`, `checks.database: "ok"`) when PostgreSQL is reachable, and HTTP `503` (`status: "not_ready"`, `checks.database: "unavailable"` or `"not_configured"`) otherwise—never exposing credentials, SQL internals, or stack traces.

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

### 7. Running Backend Unit Tests

Tests run cleanly without requiring a running PostgreSQL server:

```bash
# Inside a pinned Python 3.12 container (no host Python dependency)
docker run --rm --user root \
  -v "$(pwd)/backend:/workspace:ro" \
  -w /workspace \
  -e PYTHONDONTWRITEBYTECODE=1 \
  spendwise-ai-backend:local \
  sh -c "pip install --no-cache-dir -q -r requirements-dev.txt && pytest -v -o cache_dir=/tmp/pytest_cache"
```

Or with a local Python 3.12 virtual environment:

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v
```

---

## Project Status

| Phase / Milestone | Status |
| :--- | :--- |
| Phase 1 — Foundation Audit | Complete |
| M1.1 — Repository Foundation | Complete |
| M1.2 — Backend Foundation | Complete |
| M1.4 — Database Foundation | Complete |
| M1.5 — Infrastructure Integration | Complete (pending review) |
| M2 — Data Layer & Calibrated Synthetic Dataset | Not started |
| M3 — ML Performance & Risk Engine | Not started |
| M4 — OR-Tools Budget Optimization Engine | Not started |
| M5 — LangGraph Agent Orchestration | Not started |
| M6 — Next.js Decision Workbench UI | Not started |
| M7 — Hardening, Testing & Demo Readiness | Not started |

---

## Local Resource Notes

Container images pin **`python:3.12-slim`**, **`postgres:16-alpine`**, and (in a later milestone) **`node:22-alpine`**. Each M1.5 service caps memory at `256m` (`db` + `backend` steady state comfortably fits within the `3.7 GiB` host RAM baseline).
