# SpendWise-AI Architecture Decision Records (ADRs)

This document records the approved foundational technology and architecture decisions guiding SpendWise-AI. Each decision reflects the project objective, hackathon velocity, maintainability, and verified host constraints from the Phase 1 audit.

---

## ADR-001: Modular Monolith Backend (FastAPI)
- **Status:** Approved
- **Context:** The platform combines data CRUD, ML inference, mathematical optimization, and agent workflows. Microservices would add deployment overhead, inter-service networking, and extra RAM consumption on a constrained host.
- **Decision:** Build a single FastAPI backend organized into strictly separated internal domain modules (`api`, `services`, `db`, `ml`, `optimizer`, `agents`).
- **Consequences:** Faster development, simpler debugging, single OpenAPI contract, and low memory footprint. Compute-heavy modules remain isolated behind clean interfaces for future extraction if needed.

## ADR-002: Containerized Pinned LTS Runtimes
- **Status:** Approved
- **Context:** Phase 1 audit found the host runs `Python 3.14.6` and `Node v26.5.1` with no version managers (`pyenv`, `uv`, `nvm`, `pnpm`). Native bindings (`xgboost`, `ortools`) and web tooling carry compatibility risks on bleeding-edge runtimes.
- **Decision:** Run project services inside Docker containers pinned to stable LTS/widely supported versions: **`python:3.12-slim`**, **`node:22-alpine`**, and **`postgres:16-alpine`**.
- **Consequences:** Reproducible builds across developer and judge machines, reliable prebuilt wheels, and zero dependency on host runtime versions.

## ADR-003: PostgreSQL as Primary Relational Store
- **Status:** Approved
- **Context:** SpendWise-AI manages relational entities (creators, metrics, campaigns, allocations) plus auditable analytical records (prediction runs, optimization runs, agent reports).
- **Decision:** Use **PostgreSQL** (`postgres:16-alpine` in Compose) accessed via SQLAlchemy and versioned with **Alembic** migrations. Defer optional extensions (e.g., `pgvector`) unless semantic search becomes a concrete requirement.
- **Consequences:** Strong integrity constraints, transactional auditability, standard SQL analytics, and minimal operational complexity.

## ADR-004: Strict Separation of ML, Optimization, and Agent Responsibilities
- **Status:** Approved
- **Context:** Asking an LLM to predict ROI or allocate budgets directly causes hallucinated numbers and violated constraints.
- **Decision:**
  - **ML (`scikit-learn`, `XGBoost`)** produces predictions, uncertainty bounds, and risk scores.
  - **Optimization (`Google OR-Tools`)** solves budget allocation deterministically with hard constraints.
  - **Agents (`LangGraph`)** only synthesize narratives and critiques from verified tool outputs—no arithmetic and no database write access.
- **Consequences:** Auditable, mathematically valid decisions with trustworthy explanations suitable for technical and business evaluation.

## ADR-005: Scikit-learn + XGBoost for Predictive & Risk Modeling
- **Status:** Approved
- **Context:** Creator campaign metrics and historical performance are primarily structured tabular data with non-linear relationships and limited sample size compared to deep-learning workloads.
- **Decision:** Use **scikit-learn** for preprocessing pipelines, baseline estimators, and anomaly/risk scoring, and **XGBoost** for primary campaign performance/ROI prediction, with shared train/serve feature transforms and versioned artifacts.
- **Consequences:** Fast training/inference on CPU (`4` cores, `3.7 GiB` RAM), strong tabular accuracy, and straightforward feature attribution.

## ADR-006: Google OR-Tools for Deterministic Budget Optimization
- **Status:** Approved
- **Context:** Influencer budget allocation involves discrete/continuous spend decisions plus hard business constraints (budget caps, creator bounds, diversification, risk ceilings, exclusivity).
- **Decision:** Formulate and solve allocation problems using **Google OR-Tools** (MIP / CP-SAT) with explicit solve time limits, bounded workers, and structured infeasibility diagnostics.
- **Consequences:** Exact constraint satisfaction, deterministic outputs, fast interactive solves, and transparent trade-off scenarios (conservative / balanced / aggressive).

## ADR-007: LangGraph with Mock-First, Provider-Independent LLM Integration
- **Status:** Approved
- **Context:** External LLM providers require API keys, network access, and quota, which can break demos or slow local testing. Lock-in to a single vendor adds risk.
- **Decision:** Orchestrate agent workflows with **LangGraph** behind a **provider-independent LLM adapter** that defaults to **mock-first deterministic mode** (`LLM_PROVIDER=mock`) and supports optional external providers via environment configuration with automatic fallback.
- **Consequences:** Full workflow testability offline, zero hardcoded vendor lock-in, predictable demo reliability, and explicit disclosure when mock mode is active.

## ADR-008: Calibrated Synthetic Dataset Initially
- **Status:** Approved
- **Context:** No real brand/creator dataset exists in the repository, and live scraping introduces legal, ToS, reliability, and privacy issues.
- **Decision:** Start with a **calibrated synthetic dataset** generated deterministically with documented marketing priors, realistic noise, non-linear saturation, and injected risk/anomaly cases. Label all derived views/API responses clearly as synthetic data.
- **Consequences:** Ethical, reproducible, legally clean baseline for ML and optimization development. Real or licensed public datasets can be plugged in later behind the same schema.

## ADR-009: Resource-Constrained Docker Compose Baseline
- **Status:** Approved
- **Context:** Phase 1 audit recorded `3.7 GiB` total host RAM (`1.6 GiB` available) with active swap, alongside `4` CPU cores and `408 GiB` free disk.
- **Decision:** Design `docker-compose.yml` (in `M1.2`) using multi-stage slim/alpine images, single Uvicorn worker by default, Node heap caps (`NODE_OPTIONS=--max-old-space-size=1024`), modest Postgres buffers, and explicit per-container memory limits. Avoid local LLMs.
- **Consequences:** Reliable local execution without OOM kills or heavy swap thrashing; scales upward cleanly on larger machines via environment tuning.

## ADR-010: Next.js + TypeScript Frontend with OpenAPI-Aligned Contracts
- **Status:** Approved
- **Context:** The platform needs an executive-friendly, type-safe interactive workbench for creator evaluation, scenario comparison, and intelligence briefs.
- **Decision:** Build the frontend with **Next.js + TypeScript** communicating strictly with FastAPI `/api/v1` endpoints, using types aligned with FastAPI's OpenAPI schema and Next.js standalone production output in Docker.
- **Consequences:** Strong end-to-end type safety, clean UI/backend separation, and low runtime memory usage.
