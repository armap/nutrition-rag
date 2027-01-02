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
- [x] Added deterministic GitHub Actions end-to-end verification (`.github/workflows/e2e.yml`, `scripts/e2e_smoke.py`) gating merges to `main`; `ci.yml` dispatches it on PRs with GitHub's built-in token and the agent's `.github/e2e-decision` (`run`/`skip`, default `run`), with matching `AGENTS.md`, `DEPLOYMENT.md`, and `DECISIONS.md` updates. No PAT or local GitHub credentials required.
- [x] Completed app-level Observability (a) on branch `observability-otel-langsmith`: fixed OTel initialization/instrumentation order, replaced upfront overlapping spans with nested phase spans (`phase_span`) that never swallow application exceptions, annotated with OTel semantic conventions (`gen_ai.*`, `db.system`, `error.type`), added OTLP protocol/headers/TLS support and `[observability]` extra (including explicit `langsmith>=0.18`), added LangSmith validation/correlation metadata with `LANGSMITH_HIDE_INPUTS/OUTPUTS` defaults, added additive `003_observability_enrichment.sql` (`otel_trace_id`, `otel_span_id`, `fallback_reason`, `pubmed_error_type`) for DB/log/OTel/LangSmith correlation and bottleneck signals, instrumented `/api/public/chat` with privacy-safe OTel spans + JSON log (no DB rows), and added local OTel Collector → Jaeger/Zipkin compose profile.
- [x] Completed harness-level Observability (b) on branch `observability-otel-langsmith`: added `harness/` with session trace → task span → verification sub-span hierarchy (local JSON always written, OTel spans exported to the same collector as `nutrition-rag-harness` with `service.name`, `vcs.*`, `code.*`, `error.type`, durations), committed sprint contract `docs/harness/sprint-contract.md` (ID `925ade05bdcf`, sha256 `925ade05bdcfca55eaf019f68c2123622a1f07979af0751e2edd20033c9227fc`) and evaluator rubric `docs/harness/evaluator-rubric.md` (ID `343952a7886e`, sha256 `343952a7886eb7272f3f3759116357553b3552c97bda9c2e7fb43cc5752e2bfe`) hashed into spans, added `python -m harness run|analyze` and `make harness-trace` with evidence-based rubric grades and actionable bottleneck reports covering both harness and step-(a) app spans. PR #7 merged into `main` (`4c95f13`).
- [x] Wired production OTLP with SSO and automatic CI harness-trace collection on branch `prod-otel-ci-harness`: `render.yaml` enables `OTEL_ENABLED=true` (`http/protobuf`) with `OTEL_EXPORTER_OTLP_ENDPOINT`/`OTEL_EXPORTER_OTLP_HEADERS` as Render secrets for managed Grafana Cloud Tempo + Google/GitHub SSO; `DEPLOYMENT.md` documents one-time Grafana Cloud/Render/GitHub secret setup and dashboard correlation; `.github/workflows/ci.yml` now runs `make harness-trace` instead of bare `make check`, exports harness spans when the GitHub `vars.OTEL_EXPORTER_OTLP_ENDPOINT` Variable and `secrets.OTEL_EXPORTER_OTLP_HEADERS` Secret are set, and uploads `.harness/traces/latest.json` + `.harness/reports/latest-bottlenecks.md` with `if: always()`; added `force_flush()` for short-lived CLI/CI span export, GitHub ref fallback in `collect_vcs`, `HARNESS_SESSION_ID`/`HARNESS_TASK` Make variables, config-contract tests, and D8. PR #8 merged into `main` (`4320ca4`).

- [x] Dual Summary / Extended Explanation UI on branch `new-ui-summary` (`frontend/public/optimal-nutrition/`):
  Summary view (default on page entry, sourced from new `content/summary.json` with CA/ES/EN translations, 8 sections from owner's summary markdown, icons, and section 8 copied from Explanation section 6) switchable with Extended Explanation (`content/content.json`, reduced to 5 sections after removing section 6 `Dieta variada…`) via drawer button matching the Install-as-app button styling; subheader `Resum`/`Explicació ampliada` in its own `.view-sub` div under the header separator line; Summary left Index limited to top-level sections only; trailing `→ Perquè?`/`→ ¿Por qué?`/`→ Why?` labels rendered as non-bold blue underlined `<button class="why-btn">` in Summary view only (no click behavior yet, olive oil bullet given the missing arrow+Why suffix); custom `:separate:` SVG icon for Summary section 7; service workers updated to network-first for `/content/*.json` and navigations so updated content is not served stale from Cache Storage.

- [x] Summary Why links wired to the Nutritional AI assistant on branch `why-links-ask-ai` (cross-component flow): clicking any `.why-btn` (`→ Perquè?` / `→ ¿Por qué?` / `→ Why?`) in Summary extracts the statement immediately to its left, opens the floating chat window (`ui-toggle.js`), and sends a localized why-is-this-true question (`Per què és cert que «…»?` / `¿Por qué es cierto que «…»?` / `Why is it true that "…"?`) to `ChatWidget` via same-origin `postMessage` (`nutrition-ask`, with `nutrition-widget-ready` handshake and pre-ready queueing). `ChatWidget` displays the question as a user message first, automatically POSTs it to `/api/public/chat` (RAG over the Google Doc framework in Postgres/pgvector) in the matching language, and renders the plain answer (or a localized error bubble on failure); handles concurrent asks via an in-flight counter and auto-scrolls to the latest message.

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
- PR #4 merged (`c85c712`); bootstrap `pull_request` trigger removed from `e2e.yml` so it now runs only via `workflow_dispatch` from `ci.yml`.
- Baseline on `main` before observability work: `make check` → passed (131 backend, 37 frontend, typecheck, lint, build).
- On branch `observability-otel-langsmith` (step a): `make check` → passed (139 backend, 37 frontend, typecheck, lint, build); OTel startup + FastAPI instrumentation smoke check with `OTEL_ENABLED=true` and `http/protobuf` exporter passed (export failures expected without a local collector); Docker daemon unavailable locally so `docker compose --profile observability` was not exercised.
- On branch `observability-otel-langsmith` (step b): `make check` → passed (147 backend, 37 frontend, typecheck, lint, build). `make harness-trace` → passed all four verification steps and reported 1 honest medium finding (`missing_rubric_grades`, fixed by evaluator grading). Final evidence-backed trace `observability-step-b-final` (`.harness/traces/final.json`, gitignored) → 4/4 rubric dimensions graded A with cited evidence, 0 bottleneck findings, step durations `test=7620ms`, `typecheck=1466ms`, `lint=1792ms`, `build=1838ms`. Deterministic in-memory OTel exporter tests verified nested `harness.session` → `harness.task` → `harness.verification` spans, semconv attributes, artifact hashes, error propagation, and app-span bottleneck checks; Docker stack still not exercised locally (daemon unavailable).
- PR #7 CI (`Tests, typecheck, lint, build, and PostgreSQL migrations`) initially failed 4 harness tests with `FileNotFoundError` / exit 127 because `tests/test_harness_observability.py` hardcoded `.venv/bin/python`; fixed by using `shlex.quote(sys.executable)` so tests run with the CI interpreter as well as the local venv. `make check` passed after the fix; all 4 checks passed on `85dc2c1`, PR #7 merged (`4c95f13`).
- On branch `prod-otel-ci-harness`: `make check` → passed (152 backend, 37 frontend, typecheck, lint, build). `make harness-trace HARNESS_SESSION_ID=ci-local-check HARNESS_TASK="CI verification gate"` → passed all four steps, wrote `.harness/traces/latest.json` + `.harness/reports/latest-bottlenecks.md` with the expected single honest `missing_rubric_grades` finding (automated CI has no evaluator grades). OTLP-enabled CLI smoke check with `OTEL_ENABLED=true` and an unreachable local endpoint → `otel_enabled=true`, `service.name=nutrition-rag-harness`, W3C `otel_trace_id` recorded, `force_flush()` attempted export without hanging or failing the command. Production Grafana Cloud Tempo and CI OTLP secret export were not exercised against live credentials (user must supply secrets).
- Ragas offline eval enabled: installed `.[eval]` (ragas 0.4.4), updated `evals/evaluate_rag.py` to load `.env`, configure the judge LLM/embeddings, use `answer_relevancy` with `strictness=1` for Gemini, and write numeric score summaries; expanded `evals/dataset.json` from 2 to 8 Catalan cases; added `make eval` and gitignored `evals/results.json`. First smoke run (`LANGSMITH_TRACING=false`) → `faithfulness=1.0`, `context_precision=1.0`, `context_recall=1.0`, `answer_relevancy=0.7693`. `make check` → passed (153 backend, 37 frontend, typecheck, lint, build). Also fixed an inline comment on `LANGSMITH_ENDPOINT` in local `.env` that had broken LangSmith ingestion.
- PR #11 CI (`Tests, typecheck, lint, build, and PostgreSQL migrations`) failed in `make harness-trace` with 3 backend test failures because harness `OTEL_*` env (`OTEL_ENABLED=true`, `OTEL_SERVICE_NAME=nutrition-rag-harness` set by `init_harness_otel`, OTLP endpoint) leaked into `make test`. Fixed `harness/verify.py` to strip `OTEL_*` from verification subprocess env and `harness/trace.py` to stop mutating `os.environ`; added 2 regression tests. Local CI-env reproduction (`OTEL_ENABLED=true ... make harness-trace`) and `make check` → passed (155 backend, 37 frontend, typecheck, lint, build). PR #12 merged (`d5be462`).
- Ragas eval redesigned to measure the real pipeline: `evals/dataset.json` now holds only `question` + `ground_truth` (pre-defined `contexts`/`answer` rejected), and `evals/evaluate_rag.py` runs `retrieve_all_framework_chunks` + `synthesize_answer` (matching `/api/public/chat`) to capture actual `contexts`/`answer` before scoring; added `--db-url`, `--language`, `--limit`, non-finite score handling, diagnostics, and deterministic tests. `make check` → passed (157 backend, 37 frontend, typecheck, lint, build). Live `make eval` NOT run locally: local `.env` points to localhost Postgres, which is unavailable (no local Postgres binary/Docker daemon); requires a populated framework DB + judge credentials. Ground truth in the 8 Catalan cases is still paraphrased from app predefined questions, not verified verbatim against the owner Google Doc.
- **LangSmith ↔ Ragas integration + failure classification:** `evals/evaluate_rag.py` now creates a `ragas_evaluation` parent run with `ragas_question_N` children (per-question inputs/outputs/scores/failure stage/metadata), gated by `--langsmith-content` / `LANGSMITH_EVAL_INCLUDE_CONTENT=true` so `LANGSMITH_HIDE_INPUTS/OUTPUTS=true` stays respected; added deterministic `classify_failure_stage` + `ground_truth_context_overlap` (`retrieval`, `incomplete_evidence`, `answer_generation`, `ok`, with `1e-6` float-noise tolerance), `TopKContextPrecision` (default top-10 of relevance-ranked chunks), `RunConfig(max_workers=1, timeout=240)`, and corrected Q2 kefir ground truth to match the framework chunk (24-48h at 20-45 °C, not 18-24h + refrigeration). Final live `LANGSMITH_EVAL_INCLUDE_CONTENT=true make eval` against Neon `ragas_eval_ro`: parent run `01a2d293-705e-71f2-a7e9-e6f399723ce1`, 8 child runs with full content visible in LangSmith UI/API; `faithfulness=0.995`, `context_precision=0.845`, `context_recall=1.0`, `answer_relevancy=0.820`; stages `ok×7`, `incomplete_evidence×1` (Q4, `context_precision=0.62`), no retrieval or answer-generation failures. Inspected Q2 (was a stale dataset ground truth, not a retrieval bug), Q4, and Q6 in LangSmith UI. Updated `docs/observability.md` and `tests/test_evals.py`. `make check` → passed (160 backend, 37 frontend, typecheck, lint, build).

- On branch `new-ui-summary`: `make check` → passed (160 backend, 37 frontend, `tsc -b`, ESLint, Vite build). Also verified Summary/Explanation switching, CA/ES/EN Summary translations, default Summary view, TOC filtering, section 6 removal in Explanation, icons, and `.why-btn` computed styles in jsdom and headless Chrome. Pure static frontend UI/content change (`.github/e2e-decision` left at `skip`).

- On branch `why-links-ask-ai`: `make check` → passed (160 backend, 45 frontend Vitest incl. new `whyLinks.test.tsx` bridge tests, `tsc -b`, ESLint, Vite build). Real end-to-end browser verification via headless Chrome (CDP) against Vite `http://127.0.0.1:5173/` + local FastAPI `:8000` (`uvicorn --env-file .env`) + Neon pgvector + Gemini `/api/public/chat`: clicked olive-oil Why link in EN, section 5 Why link in CA after minimizing chat, and section 3 Why link in ES — each opened/reopened the chat window, inserted the localized question bubble before the answer, and rendered a non-empty grounded plain-prose RAG answer in the selected language without leaving Summary view. Cross-component change: `.github/e2e-decision` set to `run`. Local backend left running on `127.0.0.1:8000` (persistent shell) with `.env` (`ragas_eval_ro` read-only Neon role works for `/api/public/chat` since it writes no DB rows).

## Reviewer audit & follow-ups

- Read-only reviewer audit completed; critical/high findings (quota charged before conversation
  validation, atomic quota update, explicit multi-workspace chat context, login timing/password
  length) assigned back to backend/frontend agents and tracked in `docs/architecture.md`.
- Deferred hardening: HttpOnly cookie sessions / CSP, auth rate limiting & "log out all sessions",
  DB CHECK constraints for plan/role/status, concurrent quota test on live Postgres, optional
  full-text PubMed retrieval.

## Next session

- Summary view `.why-btn` buttons (`→ Perquè?` / `→ ¿Por qué?` / `→ Why?`) open the floating AI assistant and automatically ask why the preceding statement is true via `/api/public/chat` (see `docs/public-chat.md`). Summary content is maintained in `frontend/public/optimal-nutrition/content/summary.json` (independent copy from `content.json`, including section 8). Local live preview needs both Vite (`:5173`) and FastAPI (`:8000`) running (`make dev-backend` loads `.env` when `DATABASE_URL` is set).

- Live production verification: Render `OTEL_EXPORTER_OTLP_HEADERS` was corrected to Grafana's Basic header (`Authorization=Basic <base64(1984321:token)>`), the GitHub repository Secret was updated to the same value, and Render redeployed (`dep-dcqm47rrjlhs738p8nq0`). Grafana "Test connection" now reports "Traces are being ingested properly" and Tempo's `/api/search` returns `POST /api/public/chat` spans; Render logs show no 401 on the new deploy.
- **Live Ragas evaluation against real framework DB (Neon) completed**: Ran `make eval` (8 Catalan questions × 4 Ragas metrics) against Neon project `nutrition-rag` using the real app pipeline (`retrieve_all_framework_chunks` + `synthesize_answer`, matching `POST /api/public/chat`). Each question retrieved all 94 framework chunks and answers were synthesized by the app. Initial results were `faithfulness=1.0`, `context_recall=0.875`, `answer_relevancy≈0.82` with `context_precision` timing out on 94-chunk judging. **Correction to earlier note:** the first Neon role `ragas_eval_readonly` was *not* read-only — Neon console roles inherit `neon_superuser` membership (which `neondb_owner` cannot revoke or drop), so SELECT/INSERT/UPDATE/DELETE were all allowed and `pg_read_all_data` revocations had no effect. Created a genuinely read-only SQL role `ragas_eval_ro` (`CREATE ROLE ... LOGIN`, `GRANT pg_read_all_data`, `default_transaction_read_only=on`), verified `default_transaction_read_only=on`, `neon_superuser=false`, `SELECT=true`, `INSERT/UPDATE/DELETE=false`, and write probes blocked; `.env` `DATABASE_URL` now points to `ragas_eval_ro`. The unused `ragas_eval_readonly` role cannot be dropped by `neondb_owner` and remains in Neon; ignore its stale downloaded credentials file.
- Branch `otel-service-name-precedence`: `_resource_attributes` now prefers `OTEL_SERVICE_NAME` over the `APP_NAME` display name passed by `main.py`, so production spans use the documented `service.name=nutrition-rag-api` after the next Render deploy. `make check` passed (153 backend, 37 frontend, typecheck, lint, build). PR pending merge.
- Verify `service.name=nutrition-rag-api` in Grafana Explore after merging/deploying, and CI harness traces (`service.name=nutrition-rag-harness`) once GitHub Actions assigns a runner to the queued runs.
- Configure Google/GitHub SSO for the Grafana stack if not already enabled.
- Optional: verify `make db-up` + `make db-migrate`, `docker compose --profile observability up -d`, and `python -m harness run --e2e --app-trace <app-spans.json>` against local Docker + Postgres (daemon unavailable locally).
- Optional: reviewer audit of step (a) + step (b) observability code.
- Fix the `httpx2` entry in `pyproject.toml`'s `dev` extra so `pip install -e '.[dev]'` works without explicit `pytest httpx`; `make setup` currently installs them explicitly.
- Optional: run a live authenticated chat smoke test (register → chat → usage/traces)
- Optional: reviewer audit of observability code
- Add optional full-text PubMed retrieval
