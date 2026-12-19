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

## In progress

- [ ] Add config/env contract and core API schemas
- [ ] Implement Google Doc ingestion (read-only)
- [ ] Implement RAG retrieval + cited chat responses
- [ ] Add PubMed evidence integration

## Blocked

- Google Doc access method/credentials not configured (doc is not publicly readable)

## Next session

- Add .env.example/config and chat API schema stub
- Define Google Doc ingestion + change detection
- Define DB schema (sources/chunks/conversations/messages)
