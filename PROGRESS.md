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

- [ ] Real LLM synthesis (LangChain) with evidence-grounded comparison
- [ ] Real embedding provider wiring for pgvector semantic retrieval
- [ ] Deployment (Vercel frontend + FastAPI host + managed Postgres/pgvector)

## Blocked

- None currently (Google Doc sync verified locally; LLM provider/key/budget not selected)

## Next session

- Add real LLM synthesis and response grounding
- Add PubMed/full-source caching and better follow-up retrieval
- Prepare deployment config and smoke test
