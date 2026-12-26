# Deployment: Vercel + Render + Neon

This setup gives you a public frontend URL on Vercel, a FastAPI backend on Render,
and Postgres/pgvector on Neon. Secrets are set in each host's dashboard and are
never committed.

### Live deployment (free tier)

- Frontend: `https://eubiotic-nutrition.vercel.app` (Vercel Hobby, project `nutrition-rag`;
  `nutrition-rag.vercel.app` is already assigned to another team)
- Backend: `https://nutrition-rag-api.onrender.com` (Render free Blueprint `nutrition-rag`)
- Database: Neon project `nutrition-rag` (Postgres + pgvector)
- Additive migrations (`python -m db.migrations.run`) run automatically on backend start via
  `render.yaml` `startCommand`.
- Initial owner framework sync completed: 94 chunks indexed from the configured Google Doc.
- Guest mode enabled: `POST /api/auth/guest` issues a browser session for a shared public
  workspace capped at 10 queries/month (`GUEST_QUERY_LIMIT`); registered accounts get private
  workspaces with 50 queries/month.
- Optimal Nutrition UI (`optimal-nutrition/` repo) served statically from `frontend/public/optimal-nutrition/`
  as the full-screen landing view. A floating robot button at bottom right opens a minimal AI chat
  widget (`/?widget=1&lang=ca|es|en`) backed by the unauthenticated, unlimited plain-text
  `POST /api/public/chat` endpoint (`docs/public-chat.md`).

## 1. Neon (Postgres + pgvector)

1. Create a free Neon project.
2. In the Neon SQL editor, run `CREATE EXTENSION IF NOT EXISTS vector;`
   (the app also attempts this on first sync).
3. Copy the connection string (`DATABASE_URL`) for the backend. Use the pooler
   URL if available; keep it secret.

## 2. Render (FastAPI backend)

1. Sign in to Render and choose **New → Blueprint**.
2. Connect `https://github.com/armap/nutrition-rag.git` and select `render.yaml`
   from the repo root.
3. Fill the `sync: false` environment variables in Render's dashboard:
   - `DATABASE_URL` — from Neon
   - `GOOGLE_APPLICATION_CREDENTIALS_JSON` — the **entire contents** of the
     service-account JSON key (not a path). The doc must still be shared with
     that service account as Viewer.
   - `GOOGLE_API_KEY` — free Gemini API key from Google AI Studio
   - `ADMIN_SYNC_TOKEN` — a long random secret of your choice
   - `AUTH_SECRET` — a long random signing key for user session tokens (required in production)
   - `CORS_ORIGINS` — your exact Vercel URL, e.g.
     `http://localhost:5173,https://eubiotic-nutrition.vercel.app`
     (comma-separated, no spaces)
   - Optional: `NCBI_API_KEY`, `NCBI_EMAIL` if enabling PubMed.
4. Deploy. Render will run `pip install .`, apply additive migrations, and start Uvicorn on `$PORT`.
5. Check `https://<your-render-app>.onrender.com/health` returns `{"status":"ok"}`.

### Database migrations (SaaS tables)

Apply the additive, idempotent migrations against production `DATABASE_URL`
(never destructive; tracked in `schema_migrations`):

```bash
python -m db.migrations.run
```

### First framework sync

The sync creates tables and embeds the Google Doc chunks. Run it once after the
backend is live:

```bash
curl -X POST https://<your-render-app>.onrender.com/api/admin/sync-framework \
  -H "X-Admin-Token: $ADMIN_SYNC_TOKEN"
```

Expected: `{"ok":true,"status":"indexed","document_id":"google-doc:...","chunks":94}`.
If you use a different embedding model or vector dimension later, reindex with
`--force` locally against the production `DATABASE_URL`.

## 3. Vercel (React frontend)

1. Choose **Add New → Project** and import the same GitHub repo.
2. Set **Root Directory** to `frontend`. Framework preset: Vite.
3. Build command `npm run build`, output directory `dist` (also in `frontend/vercel.json`).
4. Add build-time environment variable:
   `VITE_API_BASE_URL=https://<your-render-app>.onrender.com`
   (no trailing slash).
5. Deploy. Your public URL will be `https://<project>.vercel.app`.
6. Make sure Render's `CORS_ORIGINS` includes that exact URL, then redeploy the
   backend if you changed it.

## Observability (optional)

Every `/api/chat` request emits a structured JSON trace (`docs/observability.md`) with timing,
retrieval counts, model/token usage, latency, and (when prices are configured) an estimated cost.
Raw questions are **redacted by default** (only `query_sha256` is stored); enable
`OBSERVABILITY_LOG_PROMPTS=true` only if your privacy policy allows storing user text.
Workspace admins can inspect traces via `GET /api/workspaces/{id}/traces`, and platform admins
via `GET /api/admin/traces` (`X-Admin-Token`).

- **OpenTelemetry (vendor-neutral):** install the `[observability]` extra, set `OTEL_ENABLED=true`
  and `OTEL_EXPORTER_OTLP_ENDPOINT` to any OTLP collector (Grafana Tempo, Jaeger, Honeycomb,
  Datadog). Traces carry workspace/workflow/token attributes, never raw prompts.
- **LangSmith (optional):** LangChain-native run debugging. Off by default; set
  `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`. Cloud retention is 14 days
  (base) / 180 days (extended), traces are billed with retention upgrades, free Developer tier
  caps at 5,000 traces/month without a payment method, and prompts/answers leave your host —
  use self-hosted/BYOC or keep disabled for sensitive data.
- **Ragas (offline only):** `evals/evaluate_rag.py` evaluates `faithfulness`, `context_precision`,
  `context_recall`, `response_relevancy` on a curated dataset; never run it in the request path.

## Notes

- Render's free web service can sleep when idle; the first request after a pause
  may take longer. The UI shows a loading state.
- Gemini embeddings use `gemini-embedding-001` with 1536 dimensions to match the
  database schema. Changing the dimension requires a schema change/reindex.
- PubMed is disabled by default (`PUBMED_ENABLED=false`). Set it to `true` in
  Render (optionally with `NCBI_EMAIL` / `NCBI_API_KEY`) if you want external citations.
- Never commit `.env`, API keys, or the service-account JSON.
