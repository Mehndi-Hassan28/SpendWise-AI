# SpendWise-AI

An AI-powered **creator investment intelligence platform** designed to help brands evaluate creators, predict campaign performance, assess risks, and optimize influencer marketing budgets using machine learning, deterministic mathematical optimization, and grounded AI agents.

> **Current Milestone:** `M1.1 — Repository Foundation`  
> This repository currently contains documentation and repository configuration only. Application code, Docker infrastructure, datasets, and ML models have not been implemented yet.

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
| **Database** | PostgreSQL | Relational store for creators, campaigns, metrics, runs, and audit records |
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

## Planned Repository Layout

```text
SpendWise-AI/
├── .env.example          # Documented placeholder configuration (present)
├── .gitignore            # Repo hygiene rules (present)
├── README.md             # Project overview (present)
├── docs/                 # Architecture, roadmap, and ADRs (present)
│   ├── architecture.md
│   ├── decisions.md
│   └── roadmap.md
├── backend/              # FastAPI + Python 3.12 modular monolith (planned: M1.2+)
├── frontend/             # Next.js + TypeScript application (planned: M1.2+)
├── data/                 # Raw (gitignored) & synthetic seed data (planned: M2)
├── scripts/              # Data generation & training utilities (planned: M2–M3)
└── docker-compose.yml    # Container orchestration (planned: M1.2)
```

---

## Documentation

- [System Architecture](docs/architecture.md) — System overview, modular monolith design, boundaries, data flow, and security model.
- [Development Roadmap](docs/roadmap.md) — Sequential milestones, dependencies, deliverables, and exit criteria.
- [Architecture Decision Records](docs/decisions.md) — Approved technology, runtime, data, and design decisions.

---

## Configuration

Copy `.env.example` to `.env` once infrastructure scaffolding (`M1.2`) is complete and replace all placeholder values locally. Never commit `.env` or real credentials.

```bash
cp .env.example .env
```

---

## Project Status

| Phase / Milestone | Status |
| :--- | :--- |
| Phase 1 — Foundation Audit | Complete |
| M1.1 — Repository Foundation | Complete (pending review) |
| M1.2 — Infrastructure & Service Scaffolding | Not started |
| M2 — Data Layer & Calibrated Synthetic Dataset | Not started |
| M3 — ML Performance & Risk Engine | Not started |
| M4 — OR-Tools Budget Optimization Engine | Not started |
| M5 — LangGraph Agent Orchestration | Not started |
| M6 — Next.js Decision Workbench UI | Not started |
| M7 — Hardening, Testing & Demo Readiness | Not started |

---

## Local Development Notes

Host environments vary; container images in `M1.2` will pin **`python:3.12-slim`**, **`node:22-alpine`**, and **`postgres:16-alpine`** to avoid host-runtime drift and keep memory usage compatible with constrained machines (audit baseline: `3.7 GiB` RAM, `4` CPU cores).
