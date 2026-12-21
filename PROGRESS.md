# Project Progress

## Completed

- [x] Created GitHub repository
- [x] Initialized local Git repository
- [x] Created Python 3.14 virtual environment
- [x] Created AGENTS.md
- [x] Created PROGRESS.md
- [x] Configured pyproject.toml
- [x] Created .gitignore
- [x] Installed pytest
- [x] Created initial automated test
- [x] Added verification instructions
- [x] Declared FastAPI and Uvicorn as application dependencies
- [x] Added `GET /health` and `GET /api/message`
- [x] Allowed the Vite dev origin (`http://localhost:5173`) through CORS
- [x] Connected the React app to `/api/message`, including loading and connection errors
- [x] Added automated tests for the API endpoints
- [x] Agreed architecture direction: single FastAPI backend + Postgres/pgvector + Vercel frontend; LangChain in core code; n8n optional/local learning only
- [x] Aligned AGENTS/requirements to owner Google Doc framework (no user uploads)
- [x] Added citation-safe `/api/chat` stub and DB schema (sources/documents/chunks/ingestion_runs/conversations/messages)
- [x] Implemented Google Doc service-account ingestion + local indexing CLI (`--from-google`)
- [x] Implemented DB-backed retrieval with framework citations and conversation persistence
- [x] Added PubMed E-utilities lookup behind `PUBMED_ENABLED` flag
- [x] Added protected admin sync endpoint (`POST /api/admin/sync-framework`, `X-Admin-Token`)
- [x] Added frontend chat UI with predefined questions, citations, and follow-up conversation ID

## In progress

- [x] Real LLM synthesis (LangChain/Gemini) with evidence-grounded comparison
- [x] Real embedding provider wiring for pgvector semantic retrieval (Gemini)
- [x] Deployment config/docs prepared (Vercel frontend rewrite + backend env notes)

## Blocked

- None currently (Google Doc sync and Gemini synthesis verified locally; deployment host/DB not provisioned)

## Next session

- Provision deployed Postgres/pgvector, backend host, and Vercel project
- Run end-to-end deployment smoke test
- Add optional full-text PubMed retrieval
