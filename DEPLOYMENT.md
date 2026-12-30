# Deployment

Public frontend on Vercel, FastAPI backend on Render, Postgres + pgvector on Neon.
Secrets live in host dashboards and are never committed.

## Live deployment

- Frontend: `https://eubiotic-nutrition.vercel.app` (Vercel Hobby project `nutrition-rag`; `nutrition-rag.vercel.app` is taken by another team).
- Backend: `https://nutrition-rag-api.onrender.com` (Render free Blueprint `nutrition-rag`).
- Database: Neon project `nutrition-rag` (Postgres + pgvector).
- Public UI: `frontend/public/optimal-nutrition/` is served as the full-screen landing view; the floating chat widget (`/?widget=1&lang=ca|es|en`) uses the unauthenticated plain-text `POST /api/public/chat` endpoint (`docs/public-chat.md`). Guest sessions use `POST /api/auth/guest` (shared public workspace, 10 queries/month); registered accounts get private workspaces (50 queries/month).

## Deploy triggers

- Vercel and Render auto-deploy is **enabled** (confirmed in dashboards) for the connected GitHub repo `armap/nutrition-rag`, production branch `main`.
- Treat pushes/merges to `main` as production releases: they trigger a Vercel production deploy and a Render deploy.
- Render runs `python -m db.migrations.run && uvicorn ...` on each deploy/start (`render.yaml`), so additive migrations apply automatically.
- GitHub Actions (`.github/workflows/ci.yml`) runs `make harness-trace` (the same four steps as `make check`, wrapped in harness session/task/verification spans) on pushes to `main`/`chatgpt` and PRs to `main`, uploads the trace JSON and bottleneck report as an artifact, and dispatches `.github/workflows/e2e.yml` on PRs using GitHub's built-in token and the agent's `.github/e2e-decision` (`run`/`skip`); `e2e.yml` is a required check before merging to `main`. Neither workflow deploys.
- After changing env vars or CORS, redeploy the affected service.

## 1. Neon (Postgres + pgvector)

1. Create a free Neon project.
2. In the Neon SQL editor, run `CREATE EXTENSION IF NOT EXISTS vector;` (the app also attempts this on first sync).
3. Copy the connection string as `DATABASE_URL` (pooler URL if available; keep secret).

## 2. Render (FastAPI backend)

1. Render → **New → Blueprint**, connect `https://github.com/armap/nutrition-rag.git`, select `render.yaml`.
2. Set `sync: false` env vars in the Render dashboard:
   - `DATABASE_URL` — Neon connection string.
   - `GOOGLE_APPLICATION_CREDENTIALS_JSON` — full service-account JSON key contents (not a path). Share the Google Doc with that service account as Viewer.
   - `GOOGLE_API_KEY` — Gemini API key.
   - `ADMIN_SYNC_TOKEN` — long random secret.
   - `AUTH_SECRET` — long random signing key (required in production).
   - `CORS_ORIGINS` — exact allowed origins, comma-separated, no spaces (include Vercel URL and `http://localhost:5173` for local dev), e.g. `http://localhost:5173,https://eubiotic-nutrition.vercel.app`.
   - Optional: `NCBI_API_KEY`, `NCBI_EMAIL` when enabling PubMed.
3. Deploy. Render installs deps, applies migrations, and starts Uvicorn on `$PORT`.
4. Verify: `https://<render-app>.onrender.com/health` returns `{"status":"ok"}`.

### Migrations

Migrations are additive, idempotent, and tracked in `schema_migrations` (never destructive). They run automatically on Render deploy/start; to run manually against a target `DATABASE_URL`:

```bash
python -m db.migrations.run
```

### First framework sync

Run once after the backend is live (creates tables/indexes as needed and embeds Google Doc chunks):

```bash
curl -X POST https://<render-app>.onrender.com/api/admin/sync-framework \
  -H "X-Admin-Token: $ADMIN_SYNC_TOKEN"
```

Expected: `{"ok":true,"status":"indexed","document_id":"google-doc:...","chunks":94}`.
If the embedding model or vector dimension changes, reindex with `--force` locally against the production `DATABASE_URL`.

## 3. Vercel (React frontend)

1. Vercel → **Add New → Project**, import the same repo, set **Root Directory** to `frontend` (Vite; `frontend/vercel.json` sets build/output).
2. Set build env var `VITE_API_BASE_URL=https://<render-app>.onrender.com` (no trailing slash).
3. Deploy. Confirm Render `CORS_ORIGINS` includes the exact Vercel URL.

## Observability (optional)

`/api/chat` emits a structured JSON trace (`docs/observability.md`) with timing, retrieval counts, token usage, latency, and optional estimated cost. Raw questions are redacted by default (`query_sha256` only); set `OBSERVABILITY_LOG_PROMPTS=true` only if policy allows storing user text. Traces: `GET /api/workspaces/{id}/traces` (workspace admin) or `GET /api/admin/traces` (`X-Admin-Token`).

### Production traces: managed OTLP + SSO (Grafana Cloud Tempo)

`render.yaml` installs the `[observability]` extra and sets `OTEL_ENABLED=true`,
`OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf`, and `OTEL_SERVICE_NAME=nutrition-rag-api`.
`OTEL_EXPORTER_OTLP_ENDPOINT` and `OTEL_EXPORTER_OTLP_HEADERS` are `sync: false`, so you
supply them as secrets in the Render dashboard. Until they are set, `init_otel` logs a
warning and leaves export disabled — the API keeps working normally.

One-time setup:

1. **Grafana Cloud** → create/free instance → **Connections → Data sources → Tempo →
   Generate token** (or **Security → Access Policies → Create access policy** with the
   `traces:write` scope). Copy:
   - the **OTLP Gateway endpoint**, e.g. `https://otlp-gateway-prod-<region>.grafana.net/otlp`
     (found under **Connect to → OpenTelemetry → OTLP Gateway**);
   - the **access policy token**.
2. **Enable your user login:** Grafana Cloud → **Organization → Authentication**, configure
   Google or GitHub OAuth, and add your own account as an Org Admin/Editor. This is how you
   access the dashboard "with your user" — Jaeger/Zipkin have no built-in user auth.
3. **Render dashboard** (`nutrition-rag-api` → Environment), set:
   - `OTEL_EXPORTER_OTLP_ENDPOINT` = the OTLP Gateway URL above;
   - `OTEL_EXPORTER_OTLP_HEADERS` = `Authorization=Bearer <access-policy-token>`
     (comma-separated `key=value` pairs; no commas inside the token).
   Then **Manual Deploy → Deploy latest commit** (env changes require a redeploy).
4. **Open the dashboard:** `https://<your-instance>.grafana.net` → log in with your Google/
   GitHub user → **Explore** → Tempo data source → search service `nutrition-rag-api`, or
   paste an `otel_trace_id` from `request_traces` / Render logs to open that exact request's
   span waterfall. Spans include nested `chat.*` / `public.*` phases with `gen_ai.*`,
   `db.system`, `error.type`, and `nutrition.*` attributes; **no** raw prompts, answers,
   `user.id`, or `workspace.id`.
5. **GitHub Actions (optional, same backend):** under **Settings → Secrets and variables →
   Actions**, add `OTEL_EXPORTER_OTLP_ENDPOINT` as a **Variable** (it's a URL, not a secret)
   and `OTEL_EXPORTER_OTLP_HEADERS` (`Authorization=Basic <encoded>`) as a **Secret**.
   `.github/workflows/ci.yml` then exports `harness.session` → `harness.task` →
   `harness.verification` spans as service `nutrition-rag-harness` on every CI run, so you
   can see both the app and the coding-agent traces side by side in Tempo. Every CI run also
   uploads `.harness/traces/latest.json` and `.harness/reports/latest-bottlenecks.md` as a
   workflow artifact even if verification fails.

Notes: enabling OTel exports only **new** requests after redeploy (it does not backfill
`request_traces`); `request_traces` in Neon remains the durable record with tenant/cost/status
fields, joined to Tempo by `otel_trace_id`. The local `docker compose --profile observability`
stack (Jaeger `:16686`, Zipkin `:9411`) is unchanged for dev.

- **LangSmith:** off by default; set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`. Cloud retains traces (base 14d / extended 180d tiers, billed; free tier capped) and prompts/answers leave your host — Render sets `LANGSMITH_HIDE_INPUTS=true` and `LANGSMITH_HIDE_OUTPUTS=true` by default; keep disabled for sensitive data or use self-hosted/BYOC (`LANGSMITH_ENDPOINT`).
- **Ragas:** `evals/evaluate_rag.py` runs offline only (`faithfulness`, `context_precision`, `context_recall`, `response_relevancy`); never in the request path.

## Notes

- Render free web service sleeps when idle; first request after a pause may be slow.
- Gemini embeddings use `gemini-embedding-001` (1536 dims) to match the schema. Changing dimension requires schema change/reindex.
- PubMed is disabled by default (`PUBMED_ENABLED=false`); enable in Render with optional `NCBI_EMAIL`/`NCBI_API_KEY` for external citations.
- Never commit `.env`, API keys, or service-account JSON.
