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
- Database contract: `docs/schema.md`.
- Observability and evaluation: `docs/observability.md`, `evals/`.
- Public guest/chat contract: `docs/public-chat.md`.
- Deployment and operations: `DEPLOYMENT.md`.
- Durable task state: `PROGRESS.md`.

## Start-of-task protocol

1. Read `AGENTS.md` and `PROGRESS.md`.
2. Read `docs/architecture.md` and the detailed contracts relevant to the task.
3. Inspect the current branch, recent commits, implementation, tests, and working state.
4. Identify file ownership, dependencies, and integration risks before editing or delegating.
5. For substantial work, state a short plan: scope, owned files, checks, and documentation/state updates.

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
