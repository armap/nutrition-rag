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
- [x] Added GitHub Actions CI with PostgreSQL 16/pgvector, Python 3.14 and Node.js 22; the workflow applies migrations and runs `make check`.
- [x] Added the unified `make check` gate for backend/frontend tests, TypeScript type checking, frontend linting, and production frontend build.
- [x] Documented lead-agent orchestration, sub-agent responsibilities, file ownership, isolated concurrent work, and ACID-inspired Git discipline in `AGENTS.md`.
- [x] Consolidated the system map in `docs/architecture.md`, renamed the architecture document, removed the redundant root `ARCHITECTURE.md`, and updated references.
- [x] Added `DECISIONS.md` with the small set of durable product, evidence, tenancy, architecture, and data/testing decisions.
- [x] Added explicit clock-in and clock-out routines to `AGENTS.md`, including state recovery, baseline/final verification, handoff updates, and commit hygiene.
- [x] Reduced repeated invariant statements in `DECISIONS.md`; it now records decisions and rationale while `docs/architecture.md` remains the current system/invariant reference.
- [x] Added `make setup`, `make dev` (with `dev-backend`/`dev-frontend`), `make db-up`, and `make db-migrate` to `Makefile`; `PYTHON` now auto-detects `.venv/bin/python` so `make check` works without activating a virtual environment.
- [x] Added a **Startup readiness checklist** section to `AGENTS.md` with start commands, current state, and project structure.
- [x] Refactored `DEPLOYMENT.md` to be minimal but complete and documented confirmed auto-deploy (Vercel + Render, GitHub `main`) with the migration/deploy/CI implications.
- [x] Added deterministic GitHub Actions end-to-end verification (`.github/workflows/e2e.yml`, `scripts/e2e_smoke.py`) gating merges to `main`; switched it to `workflow_dispatch` with `make e2e` (`scripts/trigger_e2e.py`) so the coding agent decides whether to run the smoke flow or report an intentional skip per PR, plus matching `AGENTS.md`, `DEPLOYMENT.md`, and `DECISIONS.md` updates.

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
- GitHub Actions `make check` passed after correcting the CI environment to leave
  `EMBEDDING_PROVIDER` unset by default; vector-specific tests inject a deterministic fake embedder.
- On branch `OpenCode`, `make check` → passed (131 backend tests, 37 frontend tests, `tsc -b`, ESLint, Vite build); `make setup` → passed; `make dev` smoke check → API `/health` 200, Vite `:5173` 200, `/api/message` proxied correctly.
- Baseline before this branch's `Makefile` change: `make check` failed with `make: python: No such file or directory` because the default `PYTHON` was not the project's `.venv`.
- Clean-clone acceptance check on `OpenCode` (no `.venv`, `.env`, or `node_modules`): `make setup` → passed (created `.venv`, installed backend deps and 281 npm packages, copied `.env.example` to `.env`, then `make check` passed: 131 backend + 37 frontend tests, typecheck, lint, build; `git status` clean). `make dev` from that clone → API `/health` 200, Vite `:5173` 200, `/api/message` proxied correctly.
- On branch `end-to-end-verification-github-action`: `make check` → passed (131 backend, 37 frontend, typecheck, lint, build); GitHub Actions `End-to-end verification / API + Postgres end-to-end flow` passed on PR #4 (44s, "E2E smoke passed"), and `CI` passed (4/4 checks). Local Docker daemon unavailable, so the workflow was not run locally.
- GitHub ruleset `main protection` is active on `main`: requires a pull request before merging and requires both `API + Postgres end-to-end flow` (`.github/workflows/e2e.yml`) and `Tests, typecheck, lint, build, and PostgreSQL migrations` (`.github/workflows/ci.yml`) status checks. PR #4 shows all requirements met; not merged (authorization required).
- Agent dispatch of e2e requires `GITHUB_TOKEN` (fine-grained PAT with Actions read/write for `armap/nutrition-rag`) in `.env` or environment; not configured locally yet, so dispatch was not exercised against GitHub. `e2e.yml` YAML and `scripts/trigger_e2e.py` compilation checked locally.

## Reviewer audit & follow-ups

- Read-only reviewer audit completed; critical/high findings (quota charged before conversation
  validation, atomic quota update, explicit multi-workspace chat context, login timing/password
  length) assigned back to backend/frontend agents and tracked in `docs/architecture.md`.
- Deferred hardening: HttpOnly cookie sessions / CSP, auth rate limiting & "log out all sessions",
  DB CHECK constraints for plan/role/status, concurrent quota test on live Postgres, optional
  full-text PubMed retrieval.

## Next session

- Optional: verify `make db-up` + `make db-migrate` against local Postgres with Docker (not exercised in the clean-clone check).
- Fix the `httpx2` entry in `pyproject.toml`'s `dev` extra so `pip install -e '.[dev]'` works without explicit `pytest httpx`; `make setup` currently installs them explicitly.
- Optional: run a live authenticated chat smoke test (register → chat → usage/traces)
- Optional: reviewer audit of observability code
- Add optional full-text PubMed retrieval
