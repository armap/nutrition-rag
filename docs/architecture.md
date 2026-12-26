# System Architecture and Engineering Contracts

This is the authoritative architecture document for the Nutrition Research Assistant.
It describes the system topology, product/data boundaries, and the interfaces shared
by the backend, database, and frontend agents. All agents must implement against
these contracts and respect the ownership boundaries below.

## Purpose and architectural principles

The application is an evidence-grounded conversational nutrition research assistant.
The owner's Google Doc is the source of truth for the nutrition framework; external
scientific research (including optional PubMed retrieval) supplements it, while expert
and social commentary remains a separately identified evidence class. Responses must
use retrieved sources, preserve citations, disclose uncertainty and conflicting evidence,
and avoid presenting research as individual medical advice.

Core principles:

- Keep the owner-maintained framework as one global, read-only corpus; end users do
  not upload or manage framework documents.
- Enforce workspace tenancy for user accounts, conversations, usage, and subscriptions.
- Keep authorization decisions on the backend; never trust client-supplied tenant IDs
  without membership validation.
- Preserve source provenance and distinguish framework, scientific, and expert evidence.
- Prefer additive, idempotent database changes and deterministic automated verification.
- Keep provider-specific integrations optional where practical; ordinary tests must not
  depend on live third-party services or production credentials.

## System topology

- **Web client:** React + TypeScript + Vite. It owns presentation and calls the API;
  it does not make authorization or quota decisions.
- **Application API:** FastAPI. It owns authentication, workspace authorization,
  quota enforcement, chat orchestration, ingestion administration, and API contracts.
- **Persistence:** PostgreSQL with pgvector. Relational records store users, workspaces,
  conversations, source metadata, ingestion state, usage, and traces; pgvector supports
  semantic retrieval.
- **Framework ingestion:** a privileged backend sync reads the configured owner Google
  Doc, creates source/document/chunk records, and indexes the corpus. End users cannot
  modify this corpus.
- **Retrieval and synthesis:** the backend retrieves framework evidence and, when enabled,
  external scientific evidence, then passes grounded context to the configured LLM.
  Citation metadata and conversation state are returned/persisted by the API.
- **External services:** Google Docs and configured LLM/embedding providers support
  ingestion and synthesis; PubMed E-utilities is optional and feature-flagged.
- **Operations:** deployment topology is documented in `DEPLOYMENT.md`; request tracing
  and offline RAG evaluation are specified in `docs/observability.md` and `evals/`.
- **Continuous integration:** GitHub Actions provisions an isolated PostgreSQL/pgvector
  service, applies migrations, and runs the repository's `make check` gate via
  `.github/workflows/ci.yml`.

## Data and trust boundaries

The owner framework corpus is global and read-only to end users. Workspace membership
is the tenant boundary for accounts and user activity. Conversations are private to
their creating user even when other users belong to the same workspace. The backend
derives and validates workspace access; a client-provided workspace identifier is
never sufficient authorization.

The detailed relational schema, constraints, and migration guarantees live in
`docs/schema.md`. This document defines the cross-service architecture and contracts;
it does not duplicate the schema reference or deployment runbook.

## Product model

- The owner's nutrition framework Google Doc remains a **single global, read-only corpus** synced
  by a platform admin (`POST /api/admin/sync-framework`, `X-Admin-Token`). No user document uploads
  (per `AGENTS.md`). Existing tables `sources`, `documents`, `chunks`, `ingestion_runs`,
  `research_cache` stay global (no `workspace_id`).
- **Workspaces** are the tenant boundary. Users belong to one or more workspaces via memberships.
- Conversations, messages, query usage, and subscriptions are **workspace-scoped**.
- Plans: `free` (default, 50 queries/month) and `pro` (default, 1000 queries/month). No live
  payment provider yet; billing endpoints expose plan, usage, and limits.

## File ownership (strict — do not edit files outside your lane)

| Agent | Owned paths |
|---|---|
| database | `app/db/models.py`, `app/db/init_db.py`, `db/migrations/**`, `docs/schema.md`, `tests/test_db_models.py`, `tests/test_migrations.py` |
| backend | `app/main.py`, `app/core/config.py`, `app/api/**`, `app/auth/**`, `app/billing/**`, `app/db/chat_store.py`, `app/retrieval/service.py`, `pyproject.toml`, `tests/test_*.py` except DB-owned tests |
| frontend | `frontend/**` |
| reviewer | read-only |
| lead (orchestrator) | `docs/architecture.md`, `docs/observability.md`, `PROGRESS.md`, `DEPLOYMENT.md`, `render.yaml`, `.env.example`, integration & final verification |

## Database schema contract (SQLAlchemy 2.0, `app/db/models.py`)

All new tables use string UUID primary keys (`uuid.uuid4()` default) and `created_at` /
`updated_at` UTC timestamps (`DateTime(timezone=True)`). All foreign keys use `ondelete="CASCADE"`
unless noted.

1. `users`: `id` (PK), `email` (unique, indexed, stored lowercase), `password_hash` (text),
   `display_name` (text), `is_active` (bool, default True), `is_platform_admin` (bool, default False).
2. `workspaces`: `id` (PK), `name` (text), `slug` (unique, indexed), `plan` (text: `free` | `pro`,
   default `free`), `monthly_query_limit` (int, default 50), `owner_id` (FK `users.id`, no cascade).
3. `memberships`: `id` (PK), `user_id` (FK `users.id`), `workspace_id` (FK `workspaces.id`),
   `role` (text: `owner` | `admin` | `member`), unique constraint `(user_id, workspace_id)`.
4. `sessions`: `id` (PK), `user_id` (FK `users.id`), `token_hash` (unique, indexed),
   `expires_at` (tz-aware datetime), `revoked_at` (nullable tz-aware datetime).
5. `conversations` (extend existing): add `workspace_id` (FK `workspaces.id`, nullable for legacy),
   `user_id` (FK `users.id`, nullable for legacy), `title` (nullable text). Existing columns unchanged.
6. `messages` (existing): unchanged columns; ensure FK cascade to `conversations`.
7. `workspace_usage`: `id` (PK), `workspace_id` (FK `workspaces.id`), `period` (text `YYYY-MM`),
   `query_count` (int, default 0), unique constraint `(workspace_id, period)`.
8. `subscriptions`: `id` (PK), `workspace_id` (FK `workspaces.id`, unique), `plan` (text),
   `status` (text: `active` | `trialing` | `inactive`), `provider` (nullable text),
   `provider_customer_id` (nullable text), `current_period_end` (nullable tz-aware datetime).

Migrations live in `db/migrations/` as **additive, idempotent SQL** (`CREATE TABLE IF NOT EXISTS`,
`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`), ordered by numeric prefix, executed by
`db/migrations/run.py` (stdlib `psycopg`/SQLAlchemy connection; `python -m db.migrations.run`).
Never drop tables/columns or rewrite existing vector data. `app/db/init_db.py` remains the bootstrap
(`CREATE EXTENSION IF NOT EXISTS vector` + `Base.metadata.create_all`) and must stay non-destructive.

## Auth contract (backend)

- Passwords: `hashlib.scrypt` with 16-byte random salt, `n=2**14, r=8, p=1`, stored as
  `scrypt$<salt_hex>$<hash_hex>`; verify with `hmac.compare_digest`.
- Bearer token: `base64url(json({"sub": user_id, "exp": unix_ts, "iat": unix_ts})) + "." +
  base64url(HMAC_SHA256(AUTH_SECRET, payload))`; verified in constant time; reject expired/malformed.
  `AUTH_SECRET` required when `APP_ENV=production`; dev fallback documented in `.env.example`.
- `sessions.token_hash` stores SHA-256 of the issued token for logout/revocation.
- All authenticated endpoints: `Authorization: Bearer <token>` → 401 on missing/invalid/expired.
- Workspace authorization derives `workspace_id` from the user's `memberships`, **never** from
  client-supplied body/query params. Cross-workspace access → 403. Missing resource → 404.

## HTTP API contract (backend ↔ frontend)

Existing endpoints `GET /health`, `GET /api/message`, `POST /api/admin/sync-framework` unchanged.

| Method & path | Auth | Request | Response |
|---|---|---|---|
| `POST /api/auth/register` | none | `{email, password (min 8), display_name, workspace_name}` | 201 `{token, user: {id,email,display_name}, workspace: {id,name,slug,plan,monthly_query_limit}}` |
| `POST /api/auth/login` | none | `{email, password}` | 200 `{token, user, workspaces: [{id,name,slug,role,plan,monthly_query_limit}]}` |
| `POST /api/auth/logout` | Bearer | — | 200 `{ok: true}` |
| `GET /api/auth/me` | Bearer | — | 200 `{user, workspaces}` |
| `GET /api/workspaces` | Bearer | — | 200 `{workspaces: [...]}` |
| `POST /api/workspaces` | Bearer | `{name}` | 201 `{workspace, role: "owner"}` (creator becomes owner) |
| `GET /api/workspaces/{workspace_id}/usage` | Bearer (member) | — | 200 `{workspace_id, plan, period, query_count, monthly_query_limit, remaining}` |
| `GET /api/workspaces/{workspace_id}/billing` | Bearer (admin/owner) | — | 200 `{plan, status, query_count, monthly_query_limit, current_period_end}` |
| `POST /api/chat` | **Bearer** | `{question: str (min 1), conversation_id?: str \| null, workspace_id?: str \| null}` | `ChatResponse` (existing shape) + `conversation_id`; 403 if supplied workspace not in user's memberships, 429 on quota exceeded |
| `GET /api/conversations/{conversation_id}` | Bearer (creator of the conversation, within their workspace) | — | `ConversationHistoryResponse` (existing shape); 403 for other users/workspaces, 404 missing |

### Workspace context & quota semantics (reviewer-driven clarifications)

- When `workspace_id` is supplied to `/api/chat`, the backend must verify membership via
  `get_workspace_member` (404 missing workspace, 403 non-member) and use **that** workspace for
  conversation scoping and quota; when omitted, the primary membership is used. Client-supplied
  `workspace_id` is never trusted without membership validation.
- Conversations are **personal**: only the creating user can read/follow up on them (even within
  the same workspace). This is a deliberate privacy decision; workspace admins do not get access
  to other members' conversation contents.
- Quota is charged once per **valid attempted** `/api/chat` request (401/403/404/429 do **not**
  consume quota). Conversation ownership/existence must be validated **before** quota consumption.
  Quota increments must be atomic (conditional `UPDATE ... WHERE query_count < limit`) to prevent
  concurrent lost updates.
- Password inputs must be capped (max 128 chars) before scrypt hashing; login must equalize work
  for unknown/inactive users (dummy scrypt verification) to mitigate timing enumeration.

`ChatResponse`, `Citation`, `EvidenceKind`, `ConversationMessage`,
`ConversationHistoryResponse` shapes are unchanged from `app/api/schemas.py`.
`DISCLAIMER` ("not medical advice") and citation-safe no-fabrication behavior are unchanged.
Quota check increments `workspace_usage` once per successful (or attempted, if quota allows)
`/api/chat` call in the current UTC `YYYY-MM` period; `429` detail explains the limit.

## Frontend contract

- New `frontend/src/api.ts`: typed client (mirrors backend schemas), `VITE_API_BASE_URL`,
  Bearer token from `localStorage`, 401 clears session and shows login, 429 displays quota message.
- Auth flow: register (creates first workspace), login, logout, `GET /api/auth/me` hydration on load.
- Workspace switcher in header when user has >1 workspace; usage/quota indicator
  (`GET /api/workspaces/{id}/usage`).
- Existing chat UI behavior (predefined Catalan questions, citations, evidence badges, disclaimer,
  loading/error states, follow-up `conversation_id`) preserved.

## Verification and CI contract

The root `Makefile` is the canonical local verification interface:

- `make test`: backend pytest and frontend Vitest suites.
- `make typecheck`: TypeScript project check (`tsc -b`). No Python static type
  checker is currently configured.
- `make lint`: frontend ESLint. No Python linter is currently configured.
- `make build`: frontend production build.
- `make check`: complete gate—tests, type checking, linting, and production build.

GitHub Actions runs this same `make check` gate after provisioning PostgreSQL with
pgvector and applying database migrations. CI uses deterministic, provider-free
defaults; tests that exercise vector or LLM behavior inject fakes or opt into
explicit integration configuration. Ordinary CI must not require production secrets,
Google service-account credentials, or live Google Docs/Gemini/PubMed services.

A green CI run validates only the checks actually executed in its runner. It does not
prove that production credentials, live third-party integrations, deployed environment
variables, or end-to-end production user journeys are correct. Report those separately.

## Related authoritative documents

- `AGENTS.md`: agent orchestration, delegation, file isolation, ACID-inspired Git
  discipline, and the required engineering workflow.
- `docs/schema.md`: detailed database schema, constraints, and migration behavior.
- `docs/observability.md`: request traces, OpenTelemetry, LangSmith, and Ragas contracts.
- `docs/public-chat.md`: public guest/chat behavior and its API contract.
- `DEPLOYMENT.md`: deployment topology, environment variables, and operational steps.
- `PROGRESS.md`: project history, current status, and next steps.
