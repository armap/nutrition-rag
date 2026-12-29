-- 003_observability_enrichment.sql
-- Additive, idempotent trace correlation and bottleneck signals.
-- Never drops tables/columns or rewrites existing data.

ALTER TABLE request_traces ADD COLUMN IF NOT EXISTS otel_trace_id VARCHAR(32);
ALTER TABLE request_traces ADD COLUMN IF NOT EXISTS otel_span_id VARCHAR(16);
ALTER TABLE request_traces ADD COLUMN IF NOT EXISTS fallback_reason VARCHAR(64);
ALTER TABLE request_traces ADD COLUMN IF NOT EXISTS pubmed_error_type VARCHAR(128);

CREATE INDEX IF NOT EXISTS ix_request_traces_otel_trace_id
    ON request_traces (otel_trace_id);
