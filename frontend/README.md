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

The production build prepares a standalone Next.js server and copies its static assets into the standalone directory. The AI Studio and workbench screens use typed API response models and show loading, retry, empty, and error states where data is unavailable. Prediction intervals are residual-based estimates; provenance labels distinguish synthetic inputs and preliminary model outputs from recorded campaign results.

For the documented end-to-end flow, start the full stack using [Docker setup](../docs/setup/DOCKER_SETUP.md), then follow the [five-minute demo](../docs/demo/DEMO_SCRIPT.md). Current typecheck, lint, backend test, and live browser verification evidence is in the [final verification checklist](../docs/FINAL_VERIFICATION_CHECKLIST.md). Earlier milestone evidence is available in the [Phase 6 report](../docs/reports/phase-6/FRONTEND_WORKBENCH_REPORT.md) and [M7 final report](../docs/reports/phase-7/M7_FINAL_REPORT.md).
