# Docker Setup

The root Compose file starts PostgreSQL 16, applies Alembic migrations, then starts the FastAPI backend and Next.js frontend. The database is internal to the Compose network; the app ports bind to localhost.

## Start the full stack

Requirements: Docker Engine and Docker Compose v2, plus the repository checkout.

```bash
test -f .env || cp .env.example .env
```

This creates `.env` only when one is absent, preserving existing local configuration. Replace `APP_SECRET_KEY`, `POSTGRES_PASSWORD`, and the matching password in `DATABASE_URL` with local values when needed. Keep `.env` private. Then run:

```bash
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

Open `http://localhost:3000` for the frontend. The API liveness and readiness endpoints are `http://localhost:8000/api/v1/health` and `http://localhost:8000/api/v1/ready`. The one-shot `migrate` service runs before the backend becomes healthy. Synthetic data is not automatically inserted into the database; use the seed command below when a populated catalog is needed. After the frontend loads, follow the [demo script](../demo/DEMO_SCRIPT.md) to verify browser-to-backend workflows.

## Seed reproducible synthetic data

```bash
docker compose exec backend python -m app.db.seed
```

The seed generator uses the configured `RANDOM_SEED`, `SEED_VERSION`, and `DATASET_AS_OF` values. It is idempotent for the same seed identity.

## Useful commands

```bash
docker compose logs -f backend
docker compose logs migrate
docker compose ps
docker compose down
```

`docker compose down` preserves the named PostgreSQL data volume. Do not add `-v` when you need to preserve local data. This project’s automated PostgreSQL tests use a separate disposable database and never require the Compose volume.

## Frontend by itself

```bash
cd frontend
npm ci
npm run dev
```

Set `NEXT_PUBLIC_API_BASE_URL` in `frontend/.env.local` when the backend uses a non-default address. The production frontend image and the Compose stack use the standalone Next.js output. Run `npm run typecheck` and `npm run lint` for the focused frontend checks; see the [final verification checklist](../FINAL_VERIFICATION_CHECKLIST.md) for the current checkout's results and blockers.

## Backend checks

The backend tests use Python 3.12. Install `backend/requirements-dev.txt`, then run `python -m pytest -q` from `backend/`. Tests generate the deterministic creator model artifact automatically if it is absent. PostgreSQL integration tests require `TEST_POSTGRES_URL` to point to a disposable database named `test`, prefixed with `test_`, or suffixed with `_test`; see the demo and CI instructions for examples.
