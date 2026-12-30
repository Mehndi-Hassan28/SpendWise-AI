# SpendWise-AI Development Roadmap

This roadmap records the project phases in the existing `docs/roadmap.md`, current source tree, README, and milestone reports. A status is marked complete only where project documentation or implemented and tested work supports it. “Partial” means some deliverables exist but the documented phase exit criteria are not all verified.

## Phase and milestone status

| Phase / milestone | Status | Evidence and remaining work |
| --- | --- | --- |
| Phase 1 — Foundation audit | Complete | Recorded as complete in the original roadmap and README. |
| M1.1 — Repository foundation | Complete | Root README, ignore/configuration files, and architecture documentation are present. |
| M1.2 — Infrastructure and service scaffolding | Complete | Docker Compose, backend, frontend, and health/readiness infrastructure are present. |
| M1.4 — Database foundation | Complete | SQLAlchemy models, Alembic setup, and initial schema migration are present. |
| M1.5 — Infrastructure integration | Complete, review noted | Existing README records this milestone as complete pending review. |
| M2 — Data layer and synthetic dataset | Partial | Domain schema, migration, and synthetic fixture exist. No completed M2 report or creator/campaign CRUD API verification was found. |
| M3.1–M3.7 — ML performance and risk | Complete, preliminary | Phase 3 final report documents all seven milestones and tests. The model uses a small synthetic dataset; see [Phase 3 reports](reports/phase-3/README.md). |
| M4.1–M4.6 — Intelligent budget optimization | Complete, preliminary | Phase 4 final report documents schemas, OR-Tools engine, allocation, scenarios, comparison, APIs, and full test verification; predictions and source data remain synthetic/preliminary. See [Phase 4 reports](reports/phase-4/README.md). |
| M5.1–M5.7 — Agent orchestration | Complete | The LangGraph workflow, M3 prediction/risk and M4 allocation connections, grounded recommendations, mock-first adapter, and unsupported-claim tests are present. See the [Phase 5 workflow design](reports/phase-5/LANGGRAPH_WORKFLOW_DESIGN.md). |
| M6 — Decision workbench | Partial | Frontend workbench and testing reports are present. The UI data remains illustrative/mock and backend workflow integration is not verified. See the [Phase 6 reports](reports/phase-6/FRONTEND_WORKBENCH_REPORT.md). |
| M7 — Hardening and demo readiness | Pending | No M7 final verification report or complete end-to-end demo readiness evidence was found. |

No M1.3 milestone was identified in the current README or original roadmap, so this document does not assign it a status.

## Recorded dependency order

The original `docs/roadmap.md` describes this dependency sequence: M1 foundation and infrastructure → M2 data layer → M3 ML and M4 optimization → M5 agent orchestration → M6 workbench → M7 hardening/demo readiness. M3 and M4 both depend on the data layer; M5 depends on M3 and M4; M6 depends on the data, ML, optimizer, and agent workflows.

## Current development position

Phase 5 agent orchestration is implemented and documented. M6 remains partially present as a mock/local workbench, and M7 hardening and demo readiness remain pending. This roadmap does not claim verified frontend-to-agent integration or M7 completion.

## Architecture and detailed reports

- [System architecture](architecture/architecture.md)
- [Architecture decision records](architecture/decisions.md)
- [Phase 3 report index](reports/phase-3/README.md)
- [Phase 4 report index](reports/phase-4/README.md)
- [Phase 5 workflow design](reports/phase-5/LANGGRAPH_WORKFLOW_DESIGN.md)
- [Phase 6 frontend workbench report](reports/phase-6/FRONTEND_WORKBENCH_REPORT.md)
- [Phase 6 frontend testing report](reports/phase-6/FINAL_TESTING_REPORT.md)
