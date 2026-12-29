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
- GitHub Actions (`.github/workflows/ci.yml`) runs `make check` on pushes to `main`/`chatgpt` and PRs to `main`, and dispatches `.github/workflows/e2e.yml` on PRs using GitHub's built-in token and the agent's `.github/e2e-decision` (`run`/`skip`); `e2e.yml` is a required check before merging to `main`. Neither workflow deploys.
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

- **OpenTelemetry:** `render.yaml` installs the `[observability]` extra. Set `OTEL_ENABLED=true`, `OTEL_EXPORTER_OTLP_ENDPOINT`, and (if needed) `OTEL_EXPORTER_OTLP_HEADERS` / `OTEL_EXPORTER_OTLP_PROTOCOL` (default `http/protobuf` on Render). Traces have nested phase spans with standard `gen_ai.*`, `db.system`, and `error.type` attributes, plus `otel_trace_id` in `request_traces`/JSON logs for Jaeger/Zipkin correlation; never raw prompts or user/workspace IDs. For a local collector + Jaeger + Zipkin stack: `docker compose --profile observability up -d` (UI on `:16686` and `:9411`).
- **LangSmith:** off by default; set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`. Cloud retains traces (base 14d / extended 180d tiers, billed; free tier capped) and prompts/answers leave your host — Render sets `LANGSMITH_HIDE_INPUTS=true` and `LANGSMITH_HIDE_OUTPUTS=true` by default; keep disabled for sensitive data or use self-hosted/BYOC (`LANGSMITH_ENDPOINT`).
- **Ragas:** `evals/evaluate_rag.py` runs offline only (`faithfulness`, `context_precision`, `context_recall`, `response_relevancy`); never in the request path.

## Notes

- Render free web service sleeps when idle; first request after a pause may be slow.
- Gemini embeddings use `gemini-embedding-001` (1536 dims) to match the schema. Changing dimension requires schema change/reindex.
- PubMed is disabled by default (`PUBMED_ENABLED=false`); enable in Render with optional `NCBI_EMAIL`/`NCBI_API_KEY` for external citations.
- Never commit `.env`, API keys, or service-account JSON.
