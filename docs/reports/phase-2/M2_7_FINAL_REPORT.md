# M2.7 Final Verification & Acceptance Report — Domain CRUD HTTP APIs

**Status:** **ACCEPTED (Verified on `main` at `817d247` + test-harness fix in `backend/tests/test_postgres_integration.py`)**  
**Related Historical Report:** [M2_FINAL_REPORT.md](M2_FINAL_REPORT.md) (M2.1–M2.6 data layer & reproducibility baseline)

---

## 1. Objectives & Scope

M2.7 delivers the validated, PostgreSQL-backed `/api/v1` domain CRUD HTTP APIs on top of the M2.1–M2.6 relational schema:

| Stage | Pull Request | Merge Commit | Scope |
| --- | --- | --- | --- |
| **Stage 1** | PR #12 | `b4828d0` | Brand CRUD API (`backend/app/api/v1/brands.py`) |
| **Stage 2** | PR #14 | `45c212f` | Creator, Platform Profile & Campaign APIs (`creators.py`, `campaigns.py`) |
| **Stage 3** | PR #16 | `ebe9afe` | Append-only Metric Snapshots, Campaign Participations & Immutable Results (`snapshots.py`, `participations.py`, `schemas/domain.py`) |

Subsequent security/hardening updates on `main` (M7 PR #18, P0 PR #19, P1 PR #20) layered JWT authentication, RBAC, tenant isolation, and router-level single-checkout DB session safety on top of these routes without changing domain CRUD semantics.

---

## 2. Implemented API Surface

### Brands (`/api/v1/brands`)
- `GET /brands` — filter, sort, deterministic offset pagination (`brand` role scoped to own brand)
- `GET /brands/{brand_id}` — single brand (`403` for cross-brand access)
- `POST /brands` — admin-only manual brand creation (`is_synthetic=false`, `data_source="manual"`)
- `PATCH /brands/{brand_id}` — partial mutable update (own brand or admin)
- `DELETE /brands/{brand_id}` — admin-only Core `DELETE` relying on `ON DELETE RESTRICT` (`409` if referenced by campaigns)

### Creators & Platform Profiles (`/api/v1/creators`, `/api/v1/creator-profiles`)
- `GET /creators`, `GET /creators/{creator_id}` — shared catalog read access for authenticated users
- `POST /creators`, `PATCH /creators/{creator_id}`, `POST /creators/{creator_id}/deactivate` — admin-only writes; safe soft-deactivation preserving participation history
- `GET /creators/{creator_id}/profiles`, `POST /creators/{creator_id}/profiles` — profile listing and admin-only creation
- `GET /creator-profiles/{profile_id}`, `PATCH /creator-profiles/{profile_id}`, `POST /creator-profiles/{profile_id}/deactivate` — profile read, admin-only update (fee bounds enforced), and safe soft-deactivation

### Campaigns (`/api/v1/campaigns`)
- `GET /campaigns`, `GET /campaigns/{campaign_id}` — filtered/paginated listing and read (brand-scoped or admin)
- `POST /campaigns`, `PATCH /campaigns/{campaign_id}` — owner brand or admin; `brand_id` and `external_key` immutable after creation; date range validation enforced
- `DELETE /campaigns/{campaign_id}` — `SELECT ... FOR UPDATE` row lock verifying deletable status (`draft` / `planned`) and zero participations before atomic Core `DELETE`

### Creator Metric Snapshots (`/api/v1/creator-profiles/{profile_id}/snapshots`, `/api/v1/creator-metric-snapshots/{snapshot_id}`)
- `GET` (list with UTC timezone-aware `captured_from`/`captured_to`, spike, and synthetic filters) and `GET` by ID
- `POST` — admin-only append-only snapshot creation; unique `(profile_id, captured_at)` enforced (`409` on conflict)
- **Immutability:** No `PATCH`, `PUT`, or `DELETE` endpoints exist

### Campaign Participations (`/api/v1/campaigns/{campaign_id}/participations`, `/api/v1/campaign-participations/{participation_id}`)
- `GET` (campaign-scoped list), `GET` by ID, `POST`, `PATCH` (FK identity fields immutable), `DELETE` (guarded under `FOR UPDATE` lock checking no results exist)
- Ownership checks verify `profile.creator_id == payload.creator_id` and `baseline_snapshot.profile_id == payload.profile_id` before exposing active/deactivation status
- Active-state checks reject inactive creators and inactive profiles with `409 Conflict`

### Campaign Results (`/api/v1/campaign-participations/{participation_id}/results`, `/api/v1/campaigns/{campaign_id}/results`, `/api/v1/campaign-results/{result_id}`)
- `GET` (participation-scoped list, campaign-scoped list, and single result by ID)
- `POST` — manual outcome creation; unique `(participation_id, measurement_window)` enforced (`409` on conflict)
- **Immutability:** No `PATCH`, `PUT`, or `DELETE` endpoints exist

---

## 3. Ownership, RBAC & Authorization Enforcement

- All M2.7 routers (`brands.py`, `campaigns.py`, `creators.py`, `snapshots.py`, `participations.py`) enforce router-level `dependencies=[Depends(get_current_principal)]`, resolving and closing the auth DB session before route-level `Depends(get_db)` checks out a connection (P0 single-checkout safety).
- Shared catalog mutations (`POST/DELETE /brands`, `POST/PATCH/deactivate` on creators/profiles, `POST` snapshots) require `require_admin` when `API_AUTH_ENABLED=true`.
- Brand-owned resources (brands, campaigns, participations, results) enforce `assert_brand_access(principal, brand_id)`, isolating `brand` tenants from reading or mutating another brand's data (`403 Forbidden`).
- Server-owned fields (`id`, `created_at`, `updated_at`, `is_synthetic`, `data_source`, `seed_version`) are excluded from create/update payloads (`extra="forbid"`).

---

## 4. Append-Only Rules, Temporal Validation & PostgreSQL Concurrency Protections

- **Append-only / immutable tables:** `creator_metric_snapshots` and `campaign_results` expose only create and read operations.
- **Temporal validation (UTC):**
  - `create_campaign_participation`: rejects `baseline_snapshot.captured_at > campaign.start_date (UTC)`.
  - `create_participation_result`: rejects `measured_at < campaign.start_date (UTC)`.
  - Snapshot query filters reject naive timestamps lacking timezone offsets and `captured_to < captured_from`.
- **PostgreSQL row-level locking:**
  - `delete_campaign`: acquires `FOR UPDATE` on `campaigns` before checking deletable status and absence of participations, preventing cascade deletion of concurrently inserted participations.
  - `delete_participation`: acquires `FOR UPDATE` on `campaign_participations` before verifying zero results exist.
  - `create_campaign_participation`: acquires `FOR SHARE` (`with_for_update(read=True)`) in deterministic order (`Campaign` → `Creator` → `CreatorPlatformProfile`) so concurrent deactivation or `start_date` edits cannot race past validation.
  - `create_participation_result`: acquires `FOR SHARE` on `Campaign` before validating `measured_at` against `start_date`.

---

## 5. Test-Harness Fix (No Production Code Modified)

During final M2.7 verification on `main` (`817d247`), 4 live PostgreSQL 16 concurrency tests in `backend/tests/test_postgres_integration.py` failed with `AttributeError: 'Depends' object has no attribute 'auth_enforced'`. Those tests invoke endpoint functions directly in Python without passing the `principal` argument introduced in M7, so Python left `principal` as FastAPI's raw `Depends(...)` sentinel.

- **Fix applied (test-only):** Defined `_TEST_PRINCIPAL = AuthenticatedPrincipal(user_id=None, email="pg-test@local", role="admin", brand_id=None, auth_enforced=False)` in `backend/tests/test_postgres_integration.py` and passed `principal=_TEST_PRINCIPAL` at the 4 direct endpoint call sites (`delete_campaign`, `delete_participation`, `create_campaign_participation`, `create_participation_result`).
- **Preserved intact:** Original concurrency scenarios, `pg_locks` assertions, transaction semantics, and production auth/RBAC code were not modified.

---

## 6. Verification Results (Isolated Python 3.12 + PostgreSQL 16)

- **Environment:** Isolated `python:3.12-slim` container (`Python 3.12.16`, `pytest-9.2.0`, cached `sw_m7_venv`, `backend/` mounted read-only) + disposable `postgres:16-alpine` container (`--tmpfs`, no host ports, no user DBs touched).
- **Static checks:** `py_compile` on `backend/tests/test_postgres_integration.py` and `git diff --check` passed (`STATIC_OK`).

### A. Four Previously Failing PG16 Concurrency Tests (Individual Runs)
- `test_campaign_delete_concurrent_participation_safety` — **PASSED** (`9.24s`)
- `test_participation_delete_concurrent_result_safety` — **PASSED** (`8.45s`)
- `test_participation_create_blocks_on_concurrent_deactivation` — **PASSED** (`8.30s`)
- `test_result_create_blocks_on_concurrent_campaign_date_update` — **PASSED** (`8.42s`)

### B. Complete Live PostgreSQL 16 Integration Suite (`TEST_POSTGRES_URL` set)
```text
10 passed in 134.04s (0:02:14)
0 failed, 0 skipped, 0 errors
```
1. `test_alembic_upgrade_downgrade_upgrade_round_trip` — **PASSED** (active head `e8f1c3a5b2d7`)
2. `test_seed_cli_double_run_idempotency_and_conflict_refusal` — **PASSED**
3. `test_concurrent_seed_execution_and_advisory_lock_serialization` — **PASSED**
4. `test_jsonb_none_storage_behavior` — **PASSED**
5. `test_reproducibility_across_fresh_database_rebuild` — **PASSED**
6. `test_campaign_delete_concurrent_participation_safety` — **PASSED**
7. `test_participation_delete_concurrent_result_safety` — **PASSED**
8. `test_participation_create_blocks_on_concurrent_deactivation` — **PASSED**
9. `test_result_create_blocks_on_concurrent_campaign_date_update` — **PASSED**
10. `test_stage3_apis_live_postgres` — **PASSED**

### C. Complete Default Backend Regression Suite (`TEST_POSTGRES_URL` unset)
```text
212 passed, 10 skipped in 524.81s (0:08:44)
0 failed, 0 errors
```
- The 10 skipped tests are exclusively `tests/test_postgres_integration.py` (covered by Run B above).
- Includes all M2.7 domain CRUD tests: `test_brands_api.py` (7), `test_creators_api.py` (4), `test_campaigns_api.py` (3), `test_snapshots_api.py` (3), `test_participations_results_api.py` (3).

**Combined unique backend tests verified:** **222 passed, 0 failed, 0 errors**.

---

## 7. Migration & Database Verification

- Active linear Alembic chain: `c585e17233a6` (M2.3 initial domain schema) → `d4e2a8b1c9f0` (M7 `users`) → `e8f1c3a5b2d7` (P1 auth lifecycle, current head).
- `test_alembic_upgrade_downgrade_upgrade_round_trip` and `test_reproducibility_across_fresh_database_rebuild` both passed live on PostgreSQL 16.

---

## 8. Known Limitations & Security Observations

1. **Cross-tenant UUID probing (`404` vs `403`):** `campaigns.py` and `participations.py` fetch target rows (`404` if missing) before calling `assert_brand_access` (`403` if owned by another brand), whereas `brands.py` checks access before lookup. Tracked as a MEDIUM hardening item for later follow-up.
2. **`JSONB` `None` storage semantics:** `audience_summary` continues to use SQLAlchemy's default `none_as_null=False` (storing Python `None` as JSON `'null'` on PostgreSQL, documented and tested since M2.6).
3. **In-memory rate limiting:** CRUD routes are authenticated but not individually rate-limited; shared Redis-backed, proxy-aware rate limiting is tracked for P2.
4. **Synthetic provenance:** Seeded M2.4/M2.5 data remains synthetic (`is_synthetic=true`, `data_source="synthetic"`); manual API writes are explicitly tagged `is_synthetic=false`, `data_source="manual"`.

---

## 9. Acceptance Criteria Checklist

- [x] Brands, creators, profiles, metric snapshots, campaigns, participations, and immutable results CRUD APIs implemented and registered under `/api/v1`.
- [x] Append-only / immutability enforced for snapshots and campaign results.
- [x] Ownership, RBAC, tenant isolation, and server-owned provenance enforced across all routes.
- [x] Temporal validation (`captured_at <= start_date`, `measured_at >= start_date`) enforced in UTC.
- [x] PostgreSQL `FOR UPDATE` / `FOR SHARE` concurrency protections verified live on PostgreSQL 16.
- [x] **10/10** PostgreSQL 16 integration tests and **212/212** default backend regression tests pass (**222 unique tests, 0 failures, 0 errors**).
- [x] M2.7 report written and `M2_FINAL_REPORT.md` updated without discarding M2.6 historical evidence.
