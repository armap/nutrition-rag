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
- [x] Agreed SaaS architecture contract (`docs/architecture.md`): shared owner framework + workspaces, scrypt/HMAC auth, plan quotas
- [x] Added SaaS database schema (`users`, `workspaces`, `memberships`, `sessions`, `workspace_usage`, `subscriptions`; scoped `conversations`) and additive idempotent SQL migrations with ledger/runner (`db/migrations/`, `docs/schema.md`)
- [x] Implemented auth API (register/login/logout/me), workspace/usage/billing endpoints, Bearer-protected `/api/chat` with tenant isolation and monthly quota enforcement (429)
- [x] Added frontend auth flow, typed API client, workspace switcher, and quota indicator with Vitest tests
- [x] Added request-level observability (`docs/observability.md`): per-request core trace (JSON log + `request_traces` table), real phase timings, token usage, optional cost estimate, redacted query by default, admin/workspace trace endpoints, optional OpenTelemetry and LangSmith, offline Ragas eval harness (`evals/`)

## In progress

- [x] Real LLM synthesis (LangChain/Gemini) with evidence-grounded comparison
- [x] Real embedding provider wiring for pgvector semantic retrieval (Gemini)
- [x] Deployment config/docs prepared (Vercel frontend rewrite + backend env notes)

- [x] Live free deployment: Vercel Hobby frontend (`https://eubiotic-nutrition.vercel.app`),
  Render free backend (`https://nutrition-rag-api.onrender.com`), Neon Postgres/pgvector;
  migrations on start, CORS configured, owner Google Doc framework synced (94 chunks)
- [x] Shared public guest mode (`POST /api/auth/guest`, 10 queries/month cap) with
  "Continua com a convidat" UI and account upgrade CTA
- [x] Optimal Nutrition UI as full-screen landing view (`/optimal-nutrition/` iframe) with
  matching PWA icons/manifest/service worker at root and full-height mobile drawer
- [x] Floating bottom-right robot launcher toggles a minimal AI chat window
  (`/?widget=1&lang=ca|es|en`); title localized in CA/ES/EN, no login/quota/disclaimer text;
  backed by unauthenticated, unlimited plain-text `POST /api/public/chat`
  (`docs/public-chat.md`), with no markdown, links, citations, or disclaimers in answers;
  localized "Pensant…" / "Pensando…" / "Thinking…" indicator shown while awaiting a reply;
  chat window enlarged to most of the screen with 21 rotating trilingual predefined
  questions under the title (derived from all document sections); public chat retrieves
  ALL framework chunks relevance-ranked and answers comprehensively in multi-paragraph
  plain prose without refusing when related guidance exists

## Blocked

- None currently. (`nutrition-rag.vercel.app` is taken by another Vercel team; the live
  custom-named URL is `eubiotic-nutrition.vercel.app`).

## Verification (current)

- `.venv/bin/pytest -q` → 130 passed
- `cd frontend && npm test -- --run`, `npm run build`, `npm run lint` → 37 tests passed,
  build/lint clean

## Reviewer audit & follow-ups

- Read-only reviewer audit completed; critical/high findings (quota charged before conversation
  validation, atomic quota update, explicit multi-workspace chat context, login timing/password
  length) assigned back to backend/frontend agents and tracked in `docs/architecture.md`.
- Deferred hardening: HttpOnly cookie sessions / CSP, auth rate limiting & "log out all sessions",
  DB CHECK constraints for plan/role/status, concurrent quota test on live Postgres, optional
  full-text PubMed retrieval.

## Next session

- Optional: run a live authenticated chat smoke test (register → chat → usage/traces)
- Optional: reviewer audit of observability code
- Add optional full-text PubMed retrieval


## Agentic engineering and CI update — 2026-12-26

- [x] Added GitHub Actions CI workflow on `chatgpt` (push, PR to main, manual dispatch).
- [x] CI provisions PostgreSQL 16 with pgvector, installs Python 3.14 and Node.js 22,
  applies migrations, and runs the root `make check` gate.
- [x] Added the unified `make check` gate for backend/frontend tests, TypeScript
  type checking, frontend linting, and production frontend build.
- [x] Documented lead-agent orchestration, specialized sub-agent responsibilities,
  strict path ownership, isolated concurrent work, and ACID-inspired Git discipline
  in `AGENTS.md`.
- [x] Created a temporary root `ARCHITECTURE.md` system map; its unique topology,
  trust-boundary, and CI information has since been consolidated into the authoritative
  `docs/architecture.md` document, and the redundant root file removed.
- [ ] Initial CI run #3 failed in backend pytest: 4 failures, 127 passed. PostgreSQL
  service startup, dependency installation, frontend dependency installation, and
  database migrations all succeeded. Failure cause: CI globally set
  `EMBEDDING_PROVIDER=hash`, which activated vector retrieval/embedding in tests
  that expect provider-free keyword/indexing behavior.
- [x] Corrected CI test configuration to leave `EMBEDDING_PROVIDER` empty by
  default. Vector-specific tests continue to inject a deterministic fake embedder.
- [x] Project owner subsequently confirmed that GitHub Actions passed after the
  provider-free CI configuration correction.

### CI failure details

- Failed run: https://github.com/armap/nutrition-rag/actions/runs/51970349720
- Failed command: `python -m pytest -q` via `make check`.
- Failures: `tests/test_indexer.py::test_index_source_document_persists_source_document_chunks_and_run`
  and three tests in `tests/test_retrieval.py`.
- This was a test-environment configuration error, not a PostgreSQL startup or
  migration failure. The CI configuration enabled hash embeddings globally,
  contrary to the test suite's default provider-free assumptions.


## Documentation path correction — 2026-12-26

- [x] Renamed `docs/saas-architecture.md` to `docs/architecture.md` and updated repository documentation references. The architecture contract content is unchanged.


## Architecture documentation consolidation — 2026-12-26

- [x] Consolidated the system purpose, runtime topology, trust boundaries, and CI
  responsibilities into the single authoritative `docs/architecture.md`.
- [x] Preserved the existing detailed SaaS, authentication, API, frontend, database,
  and agent ownership contracts; linked to schema, observability, public-chat, and
  deployment documents instead of duplicating their detailed specifications.
- [x] Removed the redundant root `ARCHITECTURE.md`.
- [x] Updated live references in `AGENTS.md`, `docs/architecture.md`, and
  `docs/observability.md`. The earlier rename entry above is retained as historical
  change record, not as a current file reference.


## Agent documentation simplification — 2026-12-26

- [x] Kept the exact verification commands and agent-facing feedback rules in
  `AGENTS.md`, as required by the harness instructions.
- [x] Removed the duplicate verification/CI contract from `docs/architecture.md`;
  the architecture document now describes system boundaries and links to the
  instruction file for verification.
- [x] Reduced `docs/architecture.md` to a concise system map, cross-system
  invariants, ownership, and links to detailed contracts. Detailed schema,
  observability, public-chat, and deployment specifications remain in their
  dedicated documents.
