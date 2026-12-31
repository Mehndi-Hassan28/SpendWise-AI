# SpendWise-AI five-minute demo

This walkthrough uses the local Docker Compose stack and reproducible synthetic data. It needs Docker Compose v2 and a browser. First-run image builds can take longer than five minutes; the five-minute walkthrough starts after the services are healthy.

## Prepare the demo (before the five-minute walkthrough)

1. Copy `.env.example` to `.env`. Set a unique local `APP_SECRET_KEY` (at least 32 characters) and a local `POSTGRES_PASSWORD`; set the same password in `DATABASE_URL`. Do not use production credentials.
2. Start the stack and wait for readiness:

   ```bash
   docker compose up --build -d
   curl --retry 30 --retry-connrefused --retry-delay 2 -fsS http://127.0.0.1:8000/api/v1/ready
   ```

3. Load the deterministic synthetic catalog:

   ```bash
   docker compose exec backend python -m app.db.seed
   ```

4. Open `http://localhost:3000/register` and create a local demo account. Use the password rules shown by the form. The account and all sample data stay in the local Compose database.

## Walkthrough (five minutes)

### 0:00–0:45 — Sign in and inspect the dashboard

Sign in at `http://localhost:3000/login`. Point out the dashboard summary and provenance labels. Explain that baseline metrics and outcomes are generated from the committed synthetic seed and are not evidence of live campaign performance.

### 0:45–1:40 — Explore creators

Open **Creators**. Search or filter the catalog and open a creator. Review platform profile, audience metrics, and the risk summary. Call out that risk and performance outputs are preliminary model estimates.

### 1:40–2:40 — Create a campaign

Open **Campaigns → New campaign**. Enter a short demo name, choose an objective and category, set a modest USD budget and date range, and submit. Confirm the saved campaign appears in the performance view.

### 2:40–4:10 — Review allocation and risk

Open **Budget Optimization** and run the balanced scenario with the created campaign’s budget and the available creators. Review the allocation totals and any constraint warnings. Open **Risk Analysis** and compare the risk flags. The optimizer is deterministic for the same inputs; show the source/provenance labels when discussing the estimates.

### 4:10–5:00 — Inspect the grounded explanation

Open **AI Recommendations** at `http://localhost:3000/ai-recommendations`. Select the campaign and creator pool, then choose **Run LangGraph Analysis**. After the workflow returns, run the separate explanation action to show cited campaign, creator, risk, and allocation evidence. The app uses a deterministic local adapter and requires no paid LLM service; the optimizer computes the allocation.

## If a step fails

- Check `docker compose ps` and `docker compose logs backend frontend migrate`.
- Check API readiness with `curl -i http://127.0.0.1:8000/api/v1/ready`.
- If the catalog is empty, rerun `docker compose exec backend python -m app.db.seed` and reload the page.
- For a disposable demo reset, use a separate Compose project name and a fresh database volume. Do not remove or reset the regular `postgres_data` volume to prepare a demo.

## Stop after the demo

```bash
docker compose down
```

This stops the stack and preserves the local database volume. For the final tested status and limitations, see [the M7 final report](../reports/phase-7/M7_FINAL_REPORT.md).
