# M7 Final Report — Hardening, Testing, and Demo Readiness

**Review snapshot:** 2026-12-31

**Scope:** Existing checkout, including the uncommitted M6 frontend and auth UI work.

## Completed M7 work

- Reworked the concurrent refresh test so both workers synchronize before creating their per-thread `TestClient` event loops. Worker exceptions and timeouts are returned through futures.
- Added on-demand deterministic creator model generation for clean pytest checkouts, plus `backend/scripts/ensure_model_artifact.py` for local/container setup.
- Added GitHub Actions jobs for backend tests, PostgreSQL 16 integration tests, frontend type-check/lint/build, and Compose configuration validation.
- Changed cross-brand resource authorization to return a not-found response. Regression coverage compares foreign and missing UUID status/error codes across brand, campaign, and campaign-list routes.
- Updated the root README, Docker setup, and current development roadmap. Added the reproducible [five-minute demo script](../../demo/DEMO_SCRIPT.md).

## Verification evidence

| Check | Result | Environment / limits |
| --- | --- | --- |
| Complete backend suite | **255 passed** in 783.54s | Python 3.12; PostgreSQL integration enabled against disposable PostgreSQL 16 on port 55433 with tmpfs data; pytest cache disabled. |
| Frontend TypeScript | **Passed** (`npm run typecheck`) | Node v22.24.0, npm 10.9.9; clean `npm ci` install in a disposable writable workspace. |
| Frontend ESLint | **Passed** (`npm run lint`) | Node v22.24.0, npm 10.9.9. |
| Frontend production build | **Passed** (`npm run build`); 18 routes generated and standalone packaging completed | Node v22.24.0, npm 10.9.9. |
| Frontend dependency audit | **0 vulnerabilities** | Clean Node 22 install with the PostCSS 8.5.35 override; Next.js remains on major version 15. |
| Docker Compose configuration | **Passed** (`docker compose --env-file .env.example config --quiet`) | Configuration-only validation; no project Compose services or persistent volumes were started. |
| Frontend build memory | **Peak 1,553,272,832 bytes (~1.45 GiB)** | Disposable Node 22 container limited to 1,610,612,736 bytes (1.5 GiB); includes clean install, checks, and build. |
| Host resources after checks | **2.0 GiB available RAM; 7.7 GiB swap free; 1.9 GiB `/tmp` with 43 MiB used** | Read-only `free -h` and `df -h /tmp` snapshots. |
| GitHub Actions workflow execution | Not run | Workflow reviewed locally; no GitHub CI result is claimed. |
| Demo instructions | **Source-verified; not live E2E-tested** | Confirmed routes/actions against the frontend and seed CLI. The final step uses `/ai-recommendations` and its LangGraph/explanation actions. |

The backend first-run runner used Python 3.12 and an ephemeral model directory. The model-generation hook executed as part of pytest in that clean environment. The host Python 3.14 could not install the pinned OR-Tools release, so it was not used for backend verification.

## Security review

- Foreign and nonexistent tenant UUIDs now return HTTP 404 with the same standardized `NOT_FOUND` error code on resource and brand-filter routes. Access checks remain enforced; this does not grant cross-tenant access.
- The concurrent refresh endpoint retains its atomic single-use compare-and-swap update. The harness now tests it without placing client startup inside the barrier.
- No `.env` credentials were changed. The PostgreSQL integration database used temporary test-only credentials, a disposable PostgreSQL 16 container, and tmpfs storage. The regular Compose database and named volume were not used.
- No dependency was added for this work. CI uses GitHub-hosted runners and the existing pinned package manifests.
- The two PostCSS advisories were resolved by overriding Next.js's nested PostCSS 8.4.31 dependency to the already-present patched 8.5.35 release. A clean Node 22 install and `npm audit --audit-level=low` both passed with zero findings. Next.js remains on 15.5.31; no major framework upgrade was required.
- The frontend currently stores access and refresh JWTs in browser `localStorage`, where same-origin JavaScript can read them. This is a known security limitation. A future auth improvement should move session token handling to appropriately configured `Secure`, `HttpOnly`, `SameSite` cookies; authentication is unchanged in this milestone.

## Remaining verification items

1. Confirm the reviewed workflow completes on GitHub Actions.
2. Run the five-minute demo against a live Compose stack; this pass verified the documented routes and commands against source but did not start the project stack or browser.

## Readiness verdict

The full backend suite, PostgreSQL 16 integration tests, zero-finding Node 22 frontend audit/checks, Compose configuration, and a bounded build memory benchmark have direct passing evidence. **SpendWise-AI is not yet fully release-verified** because GitHub Actions and live browser E2E remain unverified.
