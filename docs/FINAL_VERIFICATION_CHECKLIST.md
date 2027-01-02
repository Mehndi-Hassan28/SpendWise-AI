# Final verification checklist

Use this record for the current recovered checkout before a release review. “Implemented” does not mean production validated; model and dataset limitations still apply.

## Code and interface checks

- [x] M8 canonical Ridge artifact and sidecar exist and were previously loader-verified; the M8 alignment record reports 25 focused tests.
- [x] M9/M10 integration fixes have focused regression coverage (45 passed, per milestone record).
- [x] Frontend TypeScript check: `cd frontend && npm run typecheck` passed on 2027-01-02.
- [x] Frontend ESLint: `cd frontend && npm run lint` passed on 2027-01-02.
- [x] M8 alignment tests: 8 passed with the cache provider disabled because `backend/.pytest_cache` is owned by `nobody`.
- [x] Focused optimization/comparison/agent-adapter tests: 30 passed.
- [x] Feature/model and direct ML, optimization, and agent route tests: 31 passed.
- [ ] ML HTTP API tests remain unverified: shared AnyIO-backed `TestClient` startup hangs before the first HTTP request; no assertion result is produced.
- [x] Final `git diff --check` passed; no changes are staged.
- [ ] Production build remains unverified under the available Node version, v26.5.1 (the frontend requires Node 22): the in-project build failed to unlink the protected diagnostics file with `EACCES`; an alternate `/tmp` build reached Next.js webpack and failed. Node 22 is unavailable.

## Preservation inventory

- [x] Existing `.env` and `.env.example` are present; setup instructions now create `.env` only when absent.
- [x] Canonical model artifact, metadata sidecar, and `docs/SpendWise-AI-Complete-Project-Guide.pdf` are present.
- [ ] Requested backup path `/tmp/spendwise-m8-canonical-backup.MITSFA` was not present during recovery inspection; no substitute backup was created.

## Local stack and browser demo

- [x] `docker compose config --quiet` passed.
- [ ] Start services, wait for `/api/v1/ready`, and seed the local demo database.
- [ ] Open the frontend and complete the browser demo: create campaign, select creators, run prediction/risk, review campaign audit, run optimization, and inspect evidence and error states.
- [ ] Verify frontend requests and responses against the running backend.

## Current environment evidence and limitations

- Local service binding is restricted: backend startup completed application startup but could not bind to `127.0.0.1:18000`; creating a local socket directly returned `PermissionError: Operation not permitted`. Docker service startup and backend/PostgreSQL health were not verified.
- Browser-to-backend verification is unavailable: no browser executable is installed, and local service binding is restricted, so no live click-through is claimed. The existing ignored `frontend/.next/diagnostics/build-diagnostics.json` is owned by `nobody`; its recorded owner, size, and modification time remained unchanged after the failed in-place build.
- The creator engagement model uses synthetic data and is preliminary. Its residual-based interval is not a guarantee. It does not predict conversions, revenue, or ROAS. Risk scores are heuristic. Budget optimization can leave budget unallocated when constraints or candidate quality require it.
- Release review remains gated on ML HTTP API tests, a successful production build under the supported Node version, local service binding, and browser-to-backend verification.
