# Nutrition Research Assistant — Agent Instructions

## Mission

Build an evidence-grounded conversational nutrition research assistant. The owner's
Google Doc is the source of truth for the nutrition framework. Distinguish that
framework from peer-reviewed research and expert/social commentary. Cite only
retrieved sources, disclose uncertainty and conflicting evidence, and do not present
research as individual medical advice. End users do not upload or manage the framework.

## Project map

- Backend: Python 3.14, FastAPI, SQLAlchemy 2, psycopg.
- Frontend: React, TypeScript, Vite.
- Data: PostgreSQL + pgvector.
- Architecture and cross-service invariants: `docs/architecture.md`.
- Durable design decisions: `DECISIONS.md`.
- Database contract: `docs/schema.md`.
- Observability and evaluation: `docs/observability.md`, `evals/`.
- Public guest/chat contract: `docs/public-chat.md`.
- Deployment and operations: `DEPLOYMENT.md`.
- Durable task state and handoff: `PROGRESS.md`.

## Startup readiness checklist

A fresh session can operate this repository from the files here alone.

### Start commands
- Bootstrap from scratch: `make setup` (creates `.venv` if absent, installs backend and frontend dependencies, copies `.env.example` to `.env` only if missing, runs `make check`).
- Local Postgres + pgvector (optional, requires Docker): `make db-up`, then `make db-migrate`.
- Development servers: `make dev` (API on `http://localhost:8000`, Vite on `http://localhost:5173` with `/api` proxied to the API); split into `make dev-backend` and `make dev-frontend` if needed.
- Full verification: `make check` (backend pytest, frontend Vitest, TypeScript typecheck, ESLint, Vite build).
- Traced verification (optional): `make harness-trace` runs `make check`'s steps inside a harness session trace and writes a local bottleneck report under `.harness/` (gitignored); with `OTEL_ENABLED=true` it also exports session → task → verification spans to the collector.

### Current state
- Runtime pinned by `.python-version` (3.14.11) and `frontend/package-lock.json`.
- `.env` holds local secrets and is never committed; `make dev-backend` loads it when present.
- CI (`.github/workflows/ci.yml`) uses Python 3.14, Node 22, PostgreSQL 16 + pgvector, applies migrations, then runs `make harness-trace` (the `make check` steps wrapped in a harness trace, with the trace JSON and bottleneck report uploaded as artifacts).

### Project structure
- `app/` — FastAPI backend (API, auth, billing, ingestion, retrieval, research, observability).
- `frontend/src/` — React/TypeScript client (`ChatWidget.tsx` is the floating chat).
- `frontend/public/optimal-nutrition/` — static Optimal Nutrition UI.
- `db/migrations/` — additive, idempotent SQL migrations and runner.
- `tests/`, `frontend/src/*.test.tsx` — backend and frontend tests.
- `docs/`, `DEPLOYMENT.md`, `DECISIONS.md`, `PROGRESS.md` — contracts, operations, decisions, handoff.

## Session routines

### Clock in — before starting work

1. Read `AGENTS.md`, `PROGRESS.md`, and `DECISIONS.md`.
2. Read `docs/architecture.md` and the detailed contracts relevant to the task.
3. Inspect the current branch, recent commits, working-tree state, and relevant implementation/tests.
   Run `git fetch --prune` and clean up local branches whose remote counterpart was deleted
   (`git branch -vv` shows `[origin/...: gone]`): switch off them, confirm their commits are merged
   into the upstream, and delete with `git branch -d` (ask before `-D` on unmerged work).
4. Run `make check` to establish the starting verification state. If it fails, record the baseline failures and distinguish them from regressions caused by the task.
5. Resume from `PROGRESS.md`'s **Next session** section; reconcile it with the actual Git and code state before acting.
6. For substantial work, define a short plan: scope, owned files, dependencies, checks, and documentation/state updates.

### Clock out — before ending a work session

1. Update `PROGRESS.md` using its existing sections. Record completed work, work still in progress, blockers, verification results, and concrete next actions. Do not add new top-level sections without a clear need.
2. Update `DECISIONS.md` only when the work creates or changes a durable architectural, product, security, data, or operational decision. Record the decision and why; do not log routine implementation choices.
3. Run `make check` after the final changes. If it cannot be run or fails, record that accurately; never imply the repository is fully verified.
4. Review `git diff` and `git status`; ensure no unrelated changes, secrets, or unfinished generated files are included.
5. Commit each coherent, verified unit of work with a message that explains the change. If work is incomplete or verification fails, leave a clear handoff in `PROGRESS.md` rather than claiming completion.

## Orchestration and ownership

The lead agent plans, delegates, integrates, reviews, and performs final verification.
Use the specialized agents in `.opencode/agents/` when available:

- `backend`: API, business logic, retrieval, backend tests.
- `database`: models, migrations, schema.
- `frontend`: React, TypeScript, UI, frontend tests.
- `reviewer`: read-only security, correctness, architecture, and test review.

Give each agent a bounded task, explicit paths, contracts, acceptance criteria, and
verification commands. Never assign overlapping concurrent write scopes. The reviewer
does not edit. Treat delegated work as a proposal until the lead reviews and integrates it.
Do not claim delegation unless an agent was actually run.

Follow the ownership table in `docs/architecture.md`. Only one writer may modify a
path at a time; coordinate shared interfaces through the architecture contract.

## Change discipline

Apply ACID-inspired Git discipline:

- **Atomicity:** commit a coherent logical change with its required tests and docs.
- **Consistency:** preserve schema, API, security, retrieval, and ownership invariants.
- **Isolation:** use separate branches/worktrees or disjoint write scopes; serialize integration.
- **Durability:** record meaningful decisions and completed work in repository files.

Update `PROGRESS.md` for meaningful work. Update architecture or detailed contracts
when their invariants/interfaces change; update these instructions when agent workflow
changes. Do not rewrite shared history or merge to `main` unless explicitly authorized.

## Engineering constraints

- Prefer small, reversible, testable changes.
- Keep secrets, credentials, and personal data out of Git.
- Never weaken, skip, xfail, or delete tests just to obtain a green run.
- Fix root causes rather than masking failures.
- Migrations must be additive, idempotent, and non-destructive. Never drop production
  data or rewrite vector data without explicit approval.
- Avoid dependencies without a concrete need.

## Verification and feedback

Run focused checks while iterating. Before completion, run the full gate:

- **Tests:** `make test` — backend pytest and frontend Vitest.
- **Type check:** `make typecheck` — TypeScript `tsc -b`. No Python type checker is configured.
- **Lint:** `make lint` — frontend ESLint. No Python linter is configured.
- **Build:** `make build` — frontend production build.
- **Full verification:** `make check` — tests, type check, lint, and build.

Inspect command output and exit status. Fix failures caused by the change, then rerun
affected checks and the full gate. Report passed, failed, and not-run checks separately.
Never claim a check passed unless its successful execution was observed. CI success does
not establish that production credentials, live integrations, deployment configuration,
or production user journeys work.

CI tests must use isolated, deterministic configuration. Ordinary tests must not require
production secrets or live third-party services. Inject deterministic fakes for provider-
specific behavior or run it under an explicit integration-test configuration.

GitHub's required **API + Postgres end-to-end flow** check (`.github/workflows/e2e.yml`) is
dispatched from `ci.yml` with GitHub's built-in token. After the final commit on a PR, decide
whether the change involves cross-component behavior and set `.github/e2e-decision` to `run` or
`skip` (default `run`) so the check reports on that commit. Inspect failed logs, fix the cause,
commit the fix, and rerun. Error messages written for agents must state the fix, not just the
failure.
