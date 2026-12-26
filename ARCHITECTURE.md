# System Architecture

## Purpose

Nutrition Research Assistant is an evidence-grounded conversational RAG
application. Its primary knowledge source is the owner's Google Doc nutrition
framework. External research (including PubMed) supplements that framework;
expert/social content is a separately labeled evidence class.

## Runtime topology

- **Web client:** React + TypeScript + Vite, deployed independently on Vercel.
- **API:** FastAPI application, deployed on Render.
- **Relational/vector store:** PostgreSQL + pgvector, hosted on Neon in production.
- **Framework ingestion:** privileged backend sync reads the configured owner
  Google Doc and indexes source documents/chunks. Users do not upload framework
  documents.
- **Retrieval and answer generation:** backend retrieves framework chunks and
  optional scientific sources, passes grounded context to the configured LLM,
  persists conversation state, and returns citations/evidence metadata.
- **Scientific retrieval:** PubMed E-utilities is feature-flagged and must
  remain distinct from owner-framework evidence.
- **Observability/evaluation:** request traces and offline RAG evaluation are
  documented in `docs/observability.md` and `evals/`.

## Tenant and data boundaries

The owner framework corpus is global and read-only to end users. Workspaces
scope users, conversations, usage and subscriptions. Authorization and quota
semantics are defined in `docs/saas-architecture.md`. Database structure and
migration rules are defined in `docs/schema.md`.

## Contracts and ownership

- `docs/saas-architecture.md` is the authoritative backend/database/frontend
  interface and agent file-ownership contract.
- `docs/schema.md` is the detailed database schema reference.
- `DEPLOYMENT.md` is the authoritative deployment and environment-variable
  guide.
- `AGENTS.md` defines lead-agent orchestration, delegation, isolation,
  durability, and verification rules.
- Specialized agent scopes are defined in `.opencode/agents/`.

When implementation changes affect an interface, schema, service boundary,
deployment assumption, or agent ownership, update the relevant contract in
the same logical change.

## Verification architecture

GitHub Actions is the reproducible CI execution environment. It provisions
PostgreSQL with pgvector, installs Python and frontend dependencies, applies
database migrations, and runs `make check`. The workflow is
`.github/workflows/ci.yml`.

CI uses no global embedding provider by default: unit tests that exercise
vector retrieval inject deterministic fake embedders explicitly. This keeps
keyword/indexing tests isolated from vector-mode behavior while preserving
specific vector-path tests.

A green CI run validates the checks executed in the GitHub runner. It does
not by itself verify production credentials, live Google Docs/Gemini/PubMed
connectivity, deployed service configuration, or real user journeys against
production.
