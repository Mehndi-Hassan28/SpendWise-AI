# SpendWise-AI five-minute demo

This walkthrough uses the local Docker Compose stack and reproducible synthetic data. It needs Docker Compose v2 and a browser. First-run image builds can take longer than five minutes; the five-minute walkthrough starts after the services are healthy.

## Prepare the demo (before the five-minute walkthrough)

1. Create `.env` only if it is absent with `test -f .env || cp .env.example .env`. Keep any existing `.env` intact. Set a unique local `APP_SECRET_KEY` (at least 32 characters) and a local `POSTGRES_PASSWORD`; set the same password in `DATABASE_URL`. Do not use production credentials.
2. Start the stack and wait for readiness:

   ```bash
   docker compose up --build -d
   curl --retry 30 --retry-connrefused --retry-delay 2 -fsS http://127.0.0.1:8000/api/v1/ready
   ```

3. Load the deterministic synthetic catalog:

   ```bash
   docker compose exec backend python -m app.db.seed
   ```

4. Open `http://localhost:3000/register` and create a local demo account. Use the password rules shown by the form. The account and all sample data stay in the local Compose database. If local authentication is disabled, use the app’s configured local access mode instead.

## Walkthrough (five minutes)

### 0:00–0:30 — Frame the decision

Sign in at `http://localhost:3000/login`. State the question: which creators fit this campaign’s budget and risk limit? Point out the synthetic-data and preliminary-estimate labels before showing any scores. The demo uses reproducible sample records, not live social-platform measurements.

### 0:30–1:20 — Set campaign context

Open **Campaigns → New campaign**. Create a short demo campaign with an objective, category, modest USD budget, and date range. Confirm it appears in the performance view. This campaign becomes the shared context for the next four steps.

### 1:20–2:15 — Build a creator shortlist

Open **AI Studio → Influencer Intel**. Filter by category or platform, select a few creators, and run **Predict selected**. Point out that the shortlist carries into the later steps and that predictions are preliminary estimates.

### 2:15–3:05 — Explain the strategy

Open **AI Studio → Trend Scout**. Show observed database benchmarks with their synthetic/observed labels, then run the recommendation. Open the evidence details to show which campaign and creator facts support the recommendation. The local adapter is deterministic and does not require a paid LLM key.

### 3:05–4:00 — Audit the campaign

Open **AI Studio → Campaign Auditor**. Run the forecast and risk audit, then compare recorded results with predictions when the selected campaign has results. Explain any missing observed data instead of presenting a forecast as an outcome.

### 4:00–5:00 — Optimize with constraints

Open **AI Studio → Budget Optimization**. Run the balanced allocation for the shared campaign and shortlist. Show the spend total, selected creators, and constraint warnings. The OR-Tools optimizer computes the allocation; identical inputs produce a reproducible result. Close by restating that every score and benchmark is synthetic or preliminary unless explicitly labeled otherwise.

## If a step fails

- Check `docker compose ps` and `docker compose logs backend frontend migrate`.
- Check API readiness with `curl -i http://127.0.0.1:8000/api/v1/ready`.
- If the catalog is empty, rerun `docker compose exec backend python -m app.db.seed` and reload the page.
- For a disposable demo reset, use a separate Compose project name and a fresh database volume. Do not remove or reset the regular `postgres_data` volume to prepare a demo.

## Stop after the demo

```bash
docker compose down
```

This stops the stack and preserves the local database volume. For final verification status and limitations, see the [final project checklist](../FINAL_VERIFICATION_CHECKLIST.md).
