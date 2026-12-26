# System Architecture

This document is the concise, authoritative map of system boundaries and shared
invariants. Detailed implementation contracts live in the linked documents and code.

## Product and evidence model

The product is a conversational nutrition research assistant. The owner's Google Doc
is the single global, read-only nutrition-framework corpus. Retrieved scientific
literature (including optional PubMed results) supplements it; expert/social commentary
is a separate evidence class. Preserve provenance and citations, distinguish these
classes, and disclose uncertainty or conflicting evidence.

## Runtime topology

- **Web:** React + TypeScript + Vite. Presents the UI and calls the API; it does not
  make authorization or quota decisions.
- **API:** FastAPI. Owns authentication, workspace authorization, quotas, chat
  orchestration, framework ingestion, and API responses.
- **Storage:** PostgreSQL stores users, workspaces, conversations, source metadata,
  ingestion state, usage, and traces; pgvector supports semantic retrieval.
- **Framework sync:** privileged backend process reads the owner's Google Doc and
  indexes it. End users cannot modify this corpus.
- **Retrieval/generation:** backend retrieves framework evidence and, when enabled,
  external scientific evidence; the configured LLM generates a grounded response.
- **External services:** Google Docs and configured LLM/embedding providers; PubMed
  E-utilities is optional and feature-flagged.

## Cross-system invariants

- The framework corpus is global and read-only to end users; it is not workspace-scoped.
- Workspaces scope user accounts and activity. Membership is validated by the backend;
  client-supplied workspace IDs are never authorization.
- Conversations are private to their creating user, including within a shared workspace.
- Quota updates must be atomic; invalid or unauthorized requests must not consume quota.
- Preserve source provenance and evidence class through retrieval, synthesis, and response.
- Database changes are additive, idempotent, and non-destructive.
- Ordinary tests are deterministic and do not require live third-party services or
  production credentials.

## Ownership

| Role | Owned paths |
|---|---|
| database | `app/db/models.py`, `app/db/init_db.py`, `db/migrations/**`, `docs/schema.md`, DB tests |
| backend | `app/api/**`, `app/auth/**`, `app/billing/**`, `app/core/**`, `app/retrieval/**`, backend tests, `pyproject.toml` |
| frontend | `frontend/**` |
| reviewer | read-only |
| lead | `AGENTS.md`, `DECISIONS.md`, `docs/architecture.md`, `docs/observability.md`, `PROGRESS.md`, deployment/configuration, integration and final verification |

Do not edit outside an assigned scope without coordinating with the lead. Only one
writer may modify a path at a time. The lead owns cross-agent integration and resolves
interface conflicts.

## Detailed contracts

- `DECISIONS.md`: durable product and engineering decisions, with rationale.
- `docs/schema.md`: relational schema, constraints, and migration guarantees.
- `docs/observability.md`: traces, privacy, OpenTelemetry, LangSmith, and Ragas.
- `docs/public-chat.md`: guest/public chat behavior and API contract.
- `DEPLOYMENT.md`: deployment topology, environment variables, and operations.
- `AGENTS.md`: agent workflow, session routines, and exact verification commands.
- `PROGRESS.md`: current status, verification state, handoff, and next actions.

GitHub Actions runs the repository's `make check` gate in an isolated CI environment.
