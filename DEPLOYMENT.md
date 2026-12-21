# Deployment notes

## Frontend (Vercel)

- Root directory: `frontend`
- Framework preset: Vite
- Build command: `npm run build`
- Output directory: `dist`

Set either:
- `BACKEND_URL` (Vercel rewrite target, e.g. `https://your-api.example.com`), or
- `VITE_API_BASE_URL` in the Vite build env and call the API directly.

## Backend (FastAPI)

- Install with `.venv/bin/pip install -e .` (or `pip install .` in a container).
- Start with `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- Provision Postgres with `pgvector` installed.
- Set environment variables (never commit real values):
  - `DATABASE_URL`
  - `GOOGLE_APPLICATION_CREDENTIALS` + `GOOGLE_DOC_ID`
  - `LLM_PROVIDER=gemini`, `LLM_MODEL=gemini-3.5-flash-lite`, `GOOGLE_API_KEY`
  - `ADMIN_SYNC_TOKEN`
  - Optional: `PUBMED_ENABLED`, `NCBI_API_KEY`, `NCBI_EMAIL`

Run the initial framework sync via:
`POST /api/admin/sync-framework` with header `X-Admin-Token: $ADMIN_SYNC_TOKEN`.

## CORS

Set `CORS_ORIGINS` to your deployed frontend origin, comma-separated if multiple.
