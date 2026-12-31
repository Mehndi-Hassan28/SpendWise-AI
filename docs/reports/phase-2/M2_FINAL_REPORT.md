# M2 Final Verification Report — Data Layer, Synthetic Seed & Reproducibility

> **Historical Scope Note:** This report records the completed **M2.1–M2.6** verification baseline (domain schema, ORM models, initial Alembic migration, deterministic synthetic generator, idempotent PostgreSQL seed CLI, and live PostgreSQL 16 integrity/reproducibility verification). The subsequent **M2.7 Domain CRUD HTTP APIs** milestone is now implemented and documented separately in [M2_7_FINAL_REPORT.md](M2_7_FINAL_REPORT.md).

## 1. Completed Milestones

| Milestone | Key Deliverables | Tests / Verification |
| --- | --- | --- |
| **M2.1 / M2.2** Domain Schema & ORM Models | Seven-table SQLAlchemy 2.x schema (`brands`, `creators`, `creator_platform_profiles`, `campaigns`, `creator_metric_snapshots`, `campaign_participations`, `campaign_results`), composite `ON DELETE RESTRICT` FKs, provenance and USD-only CHECKs, `JSONB` variant for `audience_summary`, dataset `Settings` | `backend/tests/test_models.py` (`7`), `backend/tests/test_database.py` (`14`) |
| **M2.3** Initial Alembic Migration | `backend/alembic/versions/c585e17233a6_initial_domain_schema.py` matching all seven ORM models and constraints | Verified live `upgrade head` → `downgrade base` → `upgrade head` on PostgreSQL 16.16 |
| **M2.4** Deterministic Synthetic Generator | `backend/app/db/seed/generator.py` (`PR #8`), pure in-memory UUID5-based generator with leak-free chronological splits | `backend/tests/test_seed_generator.py` (`8`) |
| **M2.5** Idempotent PostgreSQL Seed CLI | `backend/app/db/seed/{loader,cli,__main__}.py` (`PR #10`), transactional FK-order bulk inserts (`ON CONFLICT DO NOTHING RETURNING id`), `pg_advisory_xact_lock` with `SET LOCAL lock_timeout = '30000ms'`, UUID/natural-key/FK consistency preflight, conflict truncation at `25`, pure JSON `stdout`, `stderr` logs, production/non-synthetic/missing-schema/non-PostgreSQL guards | `backend/tests/test_seed_cli.py` (`15`) |
| **M2.6** Data Layer Integrity & Reproducibility | `backend/tests/test_postgres_integration.py` (opt-in via `TEST_POSTGRES_URL`, safely skipped when unset, accepts only explicit `test` / `test_*` / `*_test` DB names and rejects `DATABASE_URL` matches) | `5 / 5` passed live on PostgreSQL 16.16; type-preserving canonical SHA-256 schema rebuild match |

## 2. Verification Environment

- **Branch:** `feat/m2-6-data-integrity` (branched from `main` at `140d9ae`)
- **Python / Runtime:** Isolated `python:3.12-slim` container (`Python 3.12.16`, `pytest-9.2.0`, `ortools==9.14.6206`, `requirements-dev.txt`)
- **PostgreSQL:** Disposable `postgres:16-alpine` container (`PostgreSQL 16.16 on x86_64-pc-linux-musl, compiled by gcc (Alpine 15.2.0) 15.2.0, 64-bit`) using `--tmpfs` storage on an isolated bridge network with no published host ports. User databases were never touched.
- **Phase 3 Model Artifact Note:** The gitignored `backend/models/creator_performance_v1.joblib` was generated inside the disposable container copy (`/tmp/work`) via `python -m app.ml.creator_model` so tracked Phase 3 files (`creator_performance_v1.meta.json`) remained untouched.

## 3. Test Results

### Phase A — Complete Merged Backend Suite (`TEST_POSTGRES_URL` unset)

Command: `python -m pytest -q -o cache_dir=/tmp/pytest_cache`

```text
134 passed, 5 skipped in 153.93s (0:02:33)
0 failed, 0 errors
```

- All existing foundation, DB, ORM, M2.4 generator, M2.5 seed CLI, Phase 3 ML/API, and Phase 4 OR-Tools/optimization tests passed (`134 / 134`).
- All `5` tests in `tests/test_postgres_integration.py` skipped cleanly with: `TEST_POSTGRES_URL is not set; skipping PostgreSQL 16 integration tests.`

### Phase B — Live PostgreSQL 16 Integration Suite (`TEST_POSTGRES_URL` set)

Command: `TEST_POSTGRES_URL="$PG_URL" python -m pytest tests/test_postgres_integration.py -v -o cache_dir=/tmp/pytest_cache`

```text
5 passed in 141.13s (0:02:21)
0 failed, 0 skipped, 0 errors
```

Verified tests:
1. `test_alembic_upgrade_downgrade_upgrade_round_trip` — **PASSED** (`c585e17233a6` applied, cleanly reverted to empty schema, cleanly reapplied).
2. `test_seed_cli_double_run_idempotency_and_conflict_refusal` — **PASSED** (`--dry-run` reports `5212/0` with `0` rows committed, live seed #1 inserts `5212/0`, live seed #2 inserts `0/5212` with `brands.updated_at` unchanged, `--seed 99` and `--seed-version v1.1.0` exit `2` with zero mutations and truncation cap message, pure JSON `stdout`, `stderr` logs, zero password leakage).
3. `test_concurrent_seed_execution_and_advisory_lock_serialization` — **PASSED** (verified via `pg_locks` scoped to `current_database()`, `classid`, `objid`, and `objsubid = 1` that a concurrent seed blocks on `SEED_ADVISORY_LOCK_KEY` while another transaction holds it, guaranteed release via `try/finally`, then succeeds after release; verified two simultaneous `seed_database()` calls on an empty DB serialize cleanly with `[0, 5212]` inserted and `[0, 5212]` skipped and zero errors).
4. `test_jsonb_none_storage_behavior` — **PASSED** (confirmed `audience_summary` column type is `jsonb`, SQL `NULL` count is `0`, JSON literal `'null'::jsonb` count matches generated Python `None` count exactly, and SQLAlchemy ORM reads them back as Python `None`).
5. `test_reproducibility_across_fresh_database_rebuild` — **PASSED** (type-preserving canonical SHA-256 digests across all 7 tables matched identically before and after a full schema rebuild: `alembic downgrade base` → `alembic upgrade head` → re-seed in the disposable test database).

**Combined unique backend tests verified:** **139 passed, 0 failed, 0 errors**.

## 4. Reproducibility Evidence (Seed `42`, `v1.0.0`, `2026-12-30T00:00:00Z`)

Computed using explicit type-tagged canonical JSON serialization (`null`, `bool`, `int`, `float`, `decimal`, `uuid`, `datetime`, `date`, `str`, `dict`, `list`/`tuple`).

| Table | Row Count | Canonical SHA-256 Digest |
| --- | ---: | --- |
| `brands` | `12` | `bd0b6cb891d9bbfe76a35ff52ba6a62d4155c22a0bb638f86c05c52489a368dc` |
| `creators` | `130` | `0948227a04d74aeba9f133fe7d849cb232e8ba0ee57bf248e49677f6664a6452` |
| `creator_platform_profiles` | `200` | `aa2c49aef04ca8825d71f11e16a978812bb129d6db75b484d26a6e35cbc00efb` |
| `campaigns` | `80` | `8c258a59ec83d2d6adba53f89e45c3f720d3b53e6d859306ccf10f36f608c70e` |
| `creator_metric_snapshots` | `3600` | `9b8b97922a556161c6266499cfdcc4bbcf7b78e6c68f573b970f825a6b07e147` |
| `campaign_participations` | `560` | `dd65cad7657ae56bae6182f4e66bf6e850d6faeaf4ced9536d7526242fd0dfb7` |
| `campaign_results` | `630` | `f293b1aaca1196023fcbb79667767a2324428b4bec83381f096b4d6a961914b5` |
| **Total** | **`5212`** | **Identical across full schema rebuild (`downgrade base` → `upgrade head` → re-seed) in the disposable test database** |

## 5. Known Issues & Remaining Items

1. **Domain CRUD HTTP APIs (historical M2.6 gap — superseded by M2.7):** At the time of M2.6, no `/api/v1` CRUD endpoints existed yet. Those endpoints have since been delivered across M2.7 Stages 1–3 (`PR #12`, `PR #14`, `PR #16`); see [M2_7_FINAL_REPORT.md](M2_7_FINAL_REPORT.md) for current verification and acceptance status.
2. **`JSONB` `None` storage semantics (pre-existing M2.1 behavior, documented & tested):** `AudienceSummaryType = JSON().with_variant(JSONB(), "postgresql")` uses SQLAlchemy's default `none_as_null=False`, persisting Python `None` as JSON `'null'` rather than SQL `NULL` on PostgreSQL. Changing this requires a deliberate schema/model review if SQL `IS NULL` filtering is needed.
3. **`docker-compose.yml` env forwarding:** `DATA_SOURCE_MODE`, `RANDOM_SEED`, `SEED_VERSION`, and `DATASET_AS_OF` are not forwarded in `x-backend-common.environment`, so Docker seed runs fall back to `Settings` defaults unless overridden explicitly.
4. **Local Docker image rebuild needed:** The existing `spendwise-ai-backend:local` image predates PR #9 (`ortools==9.14.6206`) and needs rebuilding before running Phase 4 endpoints inside Compose.
5. **Phase 3 artifact drift across platforms:** Fresh checkouts lack gitignored `backend/models/creator_performance_v1.joblib`. Running `python -m app.ml.creator_model` on Linux Python 3.12 produces `~1e-17` floating-point ULP differences in the tracked `creator_performance_v1.meta.json`.
6. **Synthetic data limitation:** M2.4/M2.5 data is strictly deterministic synthetic data (`is_synthetic=true`, `data_source="synthetic"`) and does not represent real-world creator or brand performance.
