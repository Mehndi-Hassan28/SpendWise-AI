# SpendWise-AI Frontend

Next.js App Router and TypeScript frontend for the SpendWise-AI decision workbench. Workbench pages use the typed client in `src/lib/api` to call the FastAPI v1 API. The landing and authentication screens are also included. Model outputs and catalog seed data remain preliminary and synthetic; inspect the provenance labels in the UI.

## Requirements

- Node.js 22 LTS (see `.nvmrc`)
- npm
- FastAPI backend at `http://localhost:8000/api/v1`, unless overridden

Set `NEXT_PUBLIC_API_BASE_URL` in `.env.local` to use a different backend URL.

## Development

```bash
npm ci
npm run dev
```

Open `http://localhost:3000`. For the full local database/backend/frontend stack, follow [Docker setup](../docs/setup/DOCKER_SETUP.md).

## Verification and production

```bash
npm run typecheck
npm run lint
npm run build
npm start
```

The production build prepares a standalone Next.js server and copies its static assets into the standalone directory. M6 integration and remaining M7 verification status are recorded in the [Phase 6 report](../docs/reports/phase-6/FRONTEND_WORKBENCH_REPORT.md) and [M7 final report](../docs/reports/phase-7/M7_FINAL_REPORT.md).
