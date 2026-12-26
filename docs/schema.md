# Database Schema

Source of truth: `app/db/models.py` (SQLAlchemy 2.0 declarative) and the additive SQL
in `db/migrations/`. Target database: PostgreSQL with `pgvector` and `JSONB`.
`EMBEDDING_DIM = 1536` (`vector(1536)`); keep it in sync with the embedding model.

## Design principles

- **Global, read-only corpus**: `sources`, `documents`, `chunks`, `ingestion_runs`,
  and `research_cache` have **no** `workspace_id`. The owner's framework Google Doc
  is synced by a platform admin and shared by all tenants.
- **Workspace is the tenant boundary**: `conversations`, `messages`,
  `workspace_usage`, and `subscriptions` are workspace-scoped. Workspace
  authorization is derived from `memberships`, never from client input.
- **Identifiers/timestamps**: all SaaS tables use string UUID primary keys
  (`VARCHAR(36)`, `uuid.uuid4()` default) and UTC-aware `created_at` /
  `updated_at` (`TIMESTAMPTZ`, `DEFAULT now()`, `onupdate=now()`).
- **Foreign keys**: `ON DELETE CASCADE` everywhere except `workspaces.owner_id`
  (`ON DELETE RESTRICT`, so a user who owns a workspace cannot be deleted
  leaving an ownerless tenant).
- **Lowercase email**: `User.normalize_email` strips and lowercases `email` on
  ORM assignment; `ix_users_email` enforces uniqueness. Callers writing raw SQL
  must store lowercase emails as well.

## Global corpus tables (unchanged)

| Table | Key columns / notes |
|---|---|
| `sources` | `id VARCHAR(128)` PK, `kind`, `title`, `url`, `external_id` (indexed), `metadata_json JSONB`, `created_at`. Indexes: `ix_sources_kind`, `ix_sources_external_id`. |
| `documents` | `id VARCHAR(128)` PK, `source_id` FK → `sources.id` (`CASCADE`, indexed), `title`, `content_hash` (indexed), `revision`, `status`, `fetched_at`, `metadata_json JSONB`. |
| `chunks` | `id VARCHAR(36)` UUID PK, `document_id` FK → `documents.id` (`CASCADE`, indexed), `source_id` FK → `sources.id` (`CASCADE`, indexed), `chunk_index`, `text`, `embedding vector(1536)`, `metadata_json JSONB`, `created_at`. Unique: `uq_chunk_document_index (document_id, chunk_index)`. |
| `ingestion_runs` | `id VARCHAR(36)` UUID PK, `source_id` FK → `sources.id` (`SET NULL`, indexed), `status`, `started_at`, `finished_at`, `detail JSONB`. |
| `research_cache` | `id VARCHAR(128)` PK, `kind` (indexed), `query`, `payload_json TEXT`, `created_at`, `updated_at`. |

## Conversations and messages

`messages` columns are **unchanged** (`id`, `conversation_id` FK →
`conversations.id` `ON DELETE CASCADE` with index `ix_messages_conversation_id`,
`role`, `content`, `citations_json JSONB`, `created_at`).

`conversations` keeps `id`, `created_at`, `metadata_json JSONB` and gains three
**nullable** additive columns so pre-existing rows remain valid:

| Column | Type | Constraints |
|---|---|---|
| `workspace_id` | `VARCHAR(36)` | FK → `workspaces.id` `ON DELETE CASCADE`, index `ix_conversations_workspace_id` |
| `user_id` | `VARCHAR(36)` | FK → `users.id` `ON DELETE CASCADE`, index `ix_conversations_user_id` |
| `title` | `TEXT` | nullable |

## SaaS tables

### `users`
| Column | Type | Notes |
|---|---|---|
| `id` | `VARCHAR(36)` | UUID PK |
| `email` | `VARCHAR(320)` | NOT NULL, unique index `ix_users_email`, stored lowercase |
| `password_hash` | `TEXT` | `scrypt$<salt_hex>$<hash_hex>` |
| `display_name` | `VARCHAR(255)` | NOT NULL |
| `is_active` | `BOOLEAN` | NOT NULL, default `TRUE` |
| `is_platform_admin` | `BOOLEAN` | NOT NULL, default `FALSE` |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | NOT NULL, default `now()` |

### `workspaces`
| Column | Type | Notes |
|---|---|---|
| `id` | `VARCHAR(36)` | UUID PK |
| `name` | `VARCHAR(255)` | NOT NULL |
| `slug` | `VARCHAR(255)` | NOT NULL, unique index `ix_workspaces_slug` |
| `plan` | `VARCHAR(32)` | NOT NULL, default `'free'` (`free` \| `pro`) |
| `monthly_query_limit` | `INTEGER` | NOT NULL, default `50` (`pro` default `1000`) |
| `owner_id` | `VARCHAR(36)` | FK → `users.id` `ON DELETE RESTRICT`, index `ix_workspaces_owner_id` |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | NOT NULL, default `now()` |

### `memberships`
| Column | Type | Notes |
|---|---|---|
| `id` | `VARCHAR(36)` | UUID PK |
| `user_id` | `VARCHAR(36)` | FK → `users.id` `ON DELETE CASCADE`, index `ix_memberships_user_id` |
| `workspace_id` | `VARCHAR(36)` | FK → `workspaces.id` `ON DELETE CASCADE`, index `ix_memberships_workspace_id` |
| `role` | `VARCHAR(32)` | NOT NULL, default `'member'` (`owner` \| `admin` \| `member`) |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | NOT NULL, default `now()` |

Unique constraint: `uq_memberships_user_workspace (user_id, workspace_id)`.

### `sessions`
| Column | Type | Notes |
|---|---|---|
| `id` | `VARCHAR(36)` | UUID PK |
| `user_id` | `VARCHAR(36)` | FK → `users.id` `ON DELETE CASCADE`, index `ix_sessions_user_id` |
| `token_hash` | `VARCHAR(64)` | NOT NULL, SHA-256 hex, unique index `ix_sessions_token_hash` |
| `expires_at` | `TIMESTAMPTZ` | NOT NULL |
| `revoked_at` | `TIMESTAMPTZ` | nullable (logout/revocation) |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | NOT NULL, default `now()` |

### `workspace_usage`
| Column | Type | Notes |
|---|---|---|
| `id` | `VARCHAR(36)` | UUID PK |
| `workspace_id` | `VARCHAR(36)` | FK → `workspaces.id` `ON DELETE CASCADE`, index `ix_workspace_usage_workspace_id` |
| `period` | `VARCHAR(7)` | UTC `YYYY-MM` |
| `query_count` | `INTEGER` | NOT NULL, default `0` |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | NOT NULL, default `now()` |

Unique constraint: `uq_workspace_usage_workspace_period (workspace_id, period)`.

### `subscriptions`
| Column | Type | Notes |
|---|---|---|
| `id` | `VARCHAR(36)` | UUID PK |
| `workspace_id` | `VARCHAR(36)` | FK → `workspaces.id` `ON DELETE CASCADE`, **unique** index `ix_subscriptions_workspace_id` |
| `plan` | `VARCHAR(32)` | NOT NULL, default `'free'` |
| `status` | `VARCHAR(32)` | NOT NULL, default `'active'` (`active` \| `trialing` \| `inactive`) |
| `provider` | `VARCHAR(64)` | nullable (no live payment provider yet) |
| `provider_customer_id` | `VARCHAR(256)` | nullable |
| `current_period_end` | `TIMESTAMPTZ` | nullable |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | NOT NULL, default `now()` |

## Migrations and bootstrap

- `db/migrations/000_base_schema.sql` creates the baseline global corpus tables
  with `CREATE TABLE IF NOT EXISTS` (so a clean database can be provisioned by
  migrations alone).
- `db/migrations/001_saas_tables.sql` creates the six SaaS tables and adds the
  three nullable `conversations` columns with `ADD COLUMN IF NOT EXISTS`.
- `db/migrations/run.py` (`python -m db.migrations.run`) applies `NNN_*.sql` in
  filename order inside a transaction, records each version in the
  `schema_migrations (version, applied_at)` ledger, and skips already-applied
  versions. On PostgreSQL it takes a transaction-scoped advisory lock to
  serialize concurrent deploys. Running it repeatedly is a no-op.
- `app/db/init_db.py` remains the non-destructive local bootstrap:
  `CREATE EXTENSION IF NOT EXISTS vector` + `Base.metadata.create_all`.
- **Never** drop tables/columns, rewrite `chunks.embedding` vector data, or
  backfill existing `conversations` rows with fabricated tenant identifiers.
  All migrations are additive and idempotent.

### PostgreSQL-specific notes

- `vector(1536)` requires the `pgvector` extension; `metadata_json`, `detail`,
  and `citations_json` use PostgreSQL `JSONB`. `TIMESTAMPTZ` stores UTC-aware
  timestamps. SQLite cannot execute these DDL types directly, so DB tests use
  SQLAlchemy metadata/mock-engine compilation plus SQLite-compatible checks
  where appropriate.
