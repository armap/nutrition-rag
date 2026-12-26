-- 002_observability.sql
-- Additive, idempotent observability schema (see docs/observability.md).
-- Never drops tables/columns or rewrites existing data.

CREATE TABLE IF NOT EXISTS request_traces (
    id VARCHAR(36) PRIMARY KEY,
    workspace_id VARCHAR(36) NOT NULL REFERENCES workspaces (id) ON DELETE CASCADE,
    user_id VARCHAR(36) NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    conversation_id VARCHAR(36),
    workflow VARCHAR(32) NOT NULL,
    status VARCHAR(16) NOT NULL,
    query_sha256 VARCHAR(64) NOT NULL,
    query TEXT,
    retrieval_duration_ms INTEGER,
    documents_retrieved INTEGER,
    pubmed_duration_ms INTEGER,
    pubmed_articles INTEGER,
    generation_model VARCHAR(128),
    generation_duration_ms INTEGER,
    input_tokens INTEGER,
    output_tokens INTEGER,
    total_latency_ms INTEGER NOT NULL,
    estimated_cost_usd NUMERIC(12, 6),
    error_type VARCHAR(128),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_request_traces_workspace_created_desc
    ON request_traces (workspace_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_request_traces_created_desc
    ON request_traces (created_at DESC);
CREATE INDEX IF NOT EXISTS ix_request_traces_workspace_id
    ON request_traces (workspace_id);
CREATE INDEX IF NOT EXISTS ix_request_traces_user_id
    ON request_traces (user_id);