# Nutrition Research Assistant — Agent Operating Contract

## Mission and product context

Build and maintain a nutrition research assistant that answers from the owner's
nutrition framework (a Google Doc) and relevant external scientific evidence.
The owner-maintained Google Doc is the source of truth for the framework. Do not
replace it with user uploads, Markdown content stores, or an alternate CMS.

The assistant must distinguish owner-framework statements, peer-reviewed
scientific evidence, and expert/social commentary. Cite only sources actually
retrieved, never fabricate references, disclose uncertainty and conflicting
evidence, and do not present research as individual medical advice.

## Technology and architecture

- Backend: Python 3.14, FastAPI, SQLAlchemy 2, psycopg.
- Frontend: React, TypeScript, Vite.
- Data: PostgreSQL with pgvector.
- Retrieval and synthesis: framework RAG, optional scientific retrieval
  (including PubMed E-utilities), and configured LLM/embedding providers.
- System topology and cross-service contracts: see `docs/architecture.md`;
  deployment configuration and operations: see `DEPLOYMENT.md`.

## Read-before-work protocol

Before changing anything:

1. Read this file and `PROGRESS.md`.
2. Read `docs/architecture.md` and the relevant detailed contract in
   `docs/schema.md`, `docs/observability.md`, or other applicable docs.
3. Inspect the current branch, working scope, recent commits, and relevant
   implementation/tests. Treat repository state as authoritative; do not rely
   on stale chat summaries.
4. Identify file ownership and dependencies before delegating or editing.
5. State a concise plan for substantial changes, including files, tests,
   risks, and documentation/state updates.

## Main-agent orchestration and sub-agent delegation

The lead agent is the orchestrator and integrator. Use the specialized
sub-agents defined in `.opencode/agents/` when work benefits from parallel
expertise:

- `backend`: API, business logic, retrieval and backend tests.
- `database`: schema, SQLAlchemy models, migrations and schema documentation.
- `frontend`: React, TypeScript, UI and frontend tests.
- `reviewer`: read-only security, correctness, architecture and test review.

Delegation rules:

1. Give each sub-agent a bounded task, explicit owned paths, acceptance criteria,
   relevant architecture contracts, and required verification commands.
2. Do not delegate overlapping write scopes concurrently. If tasks depend on
   one another, sequence them and pass the resulting contract/commit context.
3. The reviewer is read-only and must not edit files.
4. The lead owns cross-cutting integration, CI, `AGENTS.md`,
   `docs/architecture.md`, `PROGRESS.md`, deployment coordination, and final
   verification.
5. Sub-agent results are proposals until the lead reviews the diff, reconciles
   interfaces, runs integration checks, and updates project state.
6. Do not claim a sub-agent was invoked unless the execution environment
   actually provided and ran that delegation.

## File ownership and isolation

Follow the detailed ownership table in `docs/architecture.md`. In
particular, database, backend, and frontend agents must stay within their
assigned paths. Coordinate shared interfaces through the architecture
contract; do not solve cross-agent conflicts by silently editing another
agent's files.

Only one writer should modify a given file/path at a time. Parallel work is
allowed only across disjoint scopes. The lead serializes integration changes
and resolves conflicts explicitly.

## ACID-inspired change and Git discipline

Apply these principles to every logical change:

- **Atomicity:** keep a logical feature/fix and its required tests, docs, and
  configuration together. Prefer one coherent commit for a cross-file
  change; do not leave half-applied architecture or verification changes.
- **Consistency:** preserve API, schema, retrieval, security, and agent
  ownership contracts. Update tests and all affected documentation/state in
  the same logical change.
- **Isolation:** use separate branches/worktrees or strictly disjoint agent
  scopes for concurrent work. Never let agents write the same paths
  concurrently. Integrate only after review.
- **Durability:** persist decisions and completed work in the appropriate
  repository files, not only in chat. Update `PROGRESS.md` for meaningful
  changes, `docs/architecture.md` / detailed contracts for architectural changes,
  and this file when operating rules change.

A Git commit is the durable unit of an integrated logical change. Do not
rewrite shared branch history or merge to `main` unless explicitly asked.
Never claim a local working-tree change when only the remote GitHub branch was
modified.

## Engineering constraints

- Prefer small, reversible, testable changes over broad rewrites.
- Keep secrets, credentials, tokens and personal data out of Git.
- Do not weaken, skip, xfail, or delete tests merely to obtain a green CI run.
- Fix the underlying cause when a check exposes a regression or invalid test
  environment.
- Preserve additive, idempotent and non-destructive database migration
  practices. Never drop production data or rewrite vector data without
  explicit approval.
- Avoid introducing dependencies/frameworks without a concrete need.

## Verification and feedback loop

Verification is executable feedback, not an assertion. Use focused tests
while iterating, then run the complete repository gate after the final change.

From the repository root:

- `make test`: backend pytest and frontend Vitest suites.
- `make typecheck`: TypeScript project check (`tsc -b`). No Python static
  type checker is currently configured.
- `make lint`: frontend ESLint. No Python linter is currently configured.
- `make build`: frontend production build.
- `make check`: tests, type checking, linting and production build.

CI must use isolated, deterministic test configuration and services. Do not
require production API keys, Google service-account credentials, or live
third-party services for ordinary unit/integration tests. Tests that need a
specific embedding/LLM implementation should inject a deterministic fake or
explicitly opt into a dedicated integration-test configuration; do not enable
a provider globally if it changes unrelated unit-test behavior.

Before reporting completion:

1. Inspect the exact commands, logs and exit statuses.
2. Fix failures caused by the change; rerun affected checks and then the full
   gate.
3. Report passed, failed, and not-run checks separately, including any
   environment blockers.
4. Never say a test, type check, lint, migration, build, or workflow passed
   unless its successful execution was observed.
5. Distinguish CI verification from production smoke tests and live external
   integration verification.

## Project state

Read and update `PROGRESS.md` as part of every meaningful integrated change.
