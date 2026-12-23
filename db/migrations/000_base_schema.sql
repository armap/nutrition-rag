-- 000_base_schema.sql
-- Baseline DDL matching app/db/models.py for the existing global corpus tables.
-- Additive and idempotent: on an existing database this is a no-op
-- (CREATE TABLE / CREATE INDEX IF NOT EXISTS); nothing is dropped or rewritten.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS sources (
    id VARCHAR(128) PRIMARY KEY,
    kind VARCHAR(32) NOT NULL,
    title VARCHAR(512) NOT NULL,
    url TEXT,
    external_id VARCHAR(256),
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_sources_kind ON sources (kind);
CREATE INDEX IF NOT EXISTS ix_sources_external_id ON sources (external_id);

CREATE TABLE IF NOT EXISTS documents (
    id VARCHAR(128) PRIMARY KEY,
    source_id VARCHAR(128) NOT NULL REFERENCES sources (id) ON DELETE CASCADE,
    title VARCHAR(512) NOT NULL,
    content_hash VARCHAR(128),
    revision VARCHAR(256),
    status VARCHAR(32) NOT NULL DEFAULT 'active',
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS ix_documents_source_id ON documents (source_id);
CREATE INDEX IF NOT EXISTS ix_documents_content_hash ON documents (content_hash);

CREATE TABLE IF NOT EXISTS chunks (
    id VARCHAR(36) PRIMARY KEY,
    document_id VARCHAR(128) NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    source_id VARCHAR(128) NOT NULL REFERENCES sources (id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding vector(1536),
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_chunk_document_index UNIQUE (document_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS ix_chunks_document_id ON chunks (document_id);
CREATE INDEX IF NOT EXISTS ix_chunks_source_id ON chunks (source_id);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    id VARCHAR(36) PRIMARY KEY,
    source_id VARCHAR(128) REFERENCES sources (id) ON DELETE SET NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'running',
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    detail JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS ix_ingestion_runs_source_id ON ingestion_runs (source_id);

CREATE TABLE IF NOT EXISTS conversations (
    id VARCHAR(36) PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS messages (
    id VARCHAR(36) PRIMARY KEY,
    conversation_id VARCHAR(36) NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    role VARCHAR(16) NOT NULL,
    content TEXT NOT NULL,
    citations_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_messages_conversation_id ON messages (conversation_id);

CREATE TABLE IF NOT EXISTS research_cache (
    id VARCHAR(128) PRIMARY KEY,
    kind VARCHAR(32) NOT NULL,
    query TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_research_cache_kind ON research_cache (kind);
