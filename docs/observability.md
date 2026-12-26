# Observability Contract (v1)

Goal: see what happens inside every `/api/chat` request without vendor lock-in, while respecting
`AGENTS.md` (no secrets, no fabricated numbers, no medical advice) and SaaS user privacy.

## Layering decision

| Layer | Role | Enabled by default? |
|---|---|---|
| Core structured request trace (`app/observability/`, `request_traces` table, JSON log) | Per-request timing, retrieval/generation stats, token usage, cost estimate | **Yes** (no external service required) |
| OpenTelemetry spans + OTLP exporter | Vendor-neutral distributed tracing (Tempo/Jaeger/Honeycomb/Datadog) | No (`OTEL_ENABLED=true`) |
| LangSmith (LangChain native tracing) | Rich run-tree debugging, datasets, online evals | No (`LANGSMITH_TRACING=true`) |
| Ragas | Offline RAG quality evaluation on curated dataset (never in request path) | Manual / CI |

## Core per-request trace payload

One trace per `POST /api/chat` attempt (including 429/403/404 failures where identifiable):

```json
{
  "trace_id": "<uuid>",
  "timestamp": "2026-12-22T00:00:00Z",
  "workspace_id": "<uuid>",
  "user_id": "<uuid>",
  "query": "How much protein is in chicken?",
  "query_sha256": "<hex>",
  "workflow": "simple_rag",
  "retrieval": {"duration_ms": 240, "documents_retrieved": 5},
  "pubmed": {"duration_ms": 120, "articles_found": 3},
  "generation": {
    "model": "gemini-3.5-flash-lite",
    "duration_ms": 850,
    "input_tokens": 1200,
    "output_tokens": 180
  },
  "total_latency_ms": 1150,
  "estimated_cost_usd": 0.002,
  "status": "ok",
  "error_type": null
}
```

Rules:
- `query` is **redacted by default** (omitted, `null`) unless `OBSERVABILITY_LOG_PROMPTS=true`;
  `query_sha256` is always present so support can correlate a report without storing raw user text.
- `workflow` ∈ `simple_rag` | `rag_pubmed` | `no_evidence` | `error`.
- `status` ∈ `ok` | `fallback` | `error`. `fallback` = citation-safe extractive fallback used.
- Token counts come only from provider `usage_metadata` when available; otherwise `null`.
- `estimated_cost_usd` is `null` unless `OBSERVABILITY_PRICE_INPUT_PER_1M` /
  `OBSERVABILITY_PRICE_OUTPUT_PER_1M` are configured (no invented pricing).
- Never log `AUTH_SECRET`, `GOOGLE_API_KEY`, `GOOGLE_APPLICATION_CREDENTIALS_JSON`,
  `ADMIN_SYNC_TOKEN`, NCBI keys, or `Authorization` headers.

## Database table (`request_traces`)

Owned by the `database` agent in `app/db/models.py` + `db/migrations/002_observability.sql`:

- `id` VARCHAR(36) PK (also used as `trace_id`)
- `workspace_id` VARCHAR(36) NOT NULL REFERENCES `workspaces(id)` ON DELETE CASCADE, indexed
- `user_id` VARCHAR(36) NOT NULL REFERENCES `users(id)` ON DELETE CASCADE, indexed
- `conversation_id` VARCHAR(36) nullable (no FK, so traces survive conversation deletion)
- `workflow` VARCHAR(32) NOT NULL, `status` VARCHAR(16) NOT NULL
- `query_sha256` VARCHAR(64) NOT NULL, `query` TEXT nullable
- `retrieval_duration_ms` INTEGER, `documents_retrieved` INTEGER
- `pubmed_duration_ms` INTEGER, `pubmed_articles` INTEGER
- `generation_model` VARCHAR(128), `generation_duration_ms` INTEGER
- `input_tokens` INTEGER, `output_tokens` INTEGER
- `total_latency_ms` INTEGER NOT NULL, `estimated_cost_usd` NUMERIC(12, 6) nullable
- `error_type` VARCHAR(128) nullable
- `created_at` TIMESTAMPTZ NOT NULL DEFAULT now()
- index `(workspace_id, created_at DESC)` and `(created_at DESC)`

## API endpoints (backend)

- `GET /api/workspaces/{workspace_id}/traces?limit=50` — Bearer workspace **admin/owner**;
  404 missing workspace, 403 non-member/non-admin; returns `{"traces": [...]}` with `query`
  omitted unless `OBSERVABILITY_LOG_PROMPTS=true`.
- `GET /api/admin/traces?limit=50` — `X-Admin-Token` (platform admin), platform-wide recent traces.

## OpenTelemetry (optional)

- `OTEL_ENABLED=false` default; when true, initialize `TracerProvider` + `BatchSpanProcessor`
  (OTLP exporter using standard `OTEL_EXPORTER_OTLP_ENDPOINT` / `OTEL_SERVICE_NAME`) and
  FastAPI instrumentation.
- Parent span `chat.request` with child spans: `chat.retrieval`, `chat.pubmed`,
  `chat.generation`, `chat.persistence`. Attributes: `workspace.id`, `workflow`,
  `retrieval.documents_retrieved`, `generation.model`, token counts, latency; **no raw query**.
- Optional dependency group `[observability]` in `pyproject.toml`: `opentelemetry-api`,
  `opentelemetry-sdk`, `opentelemetry-exporter-otlp`, `opentelemetry-instrumentation-fastapi`.

## LangSmith (optional)

- `LANGSMITH_TRACING=false` default. When enabled, LangChain's native tracing uses
  `LANGSMITH_API_KEY` and `LANGSMITH_PROJECT`; document cloud retention (base 14d / extended 180d),
  per-trace billing, plan limits, and self-hosted/BYOC option in `DEPLOYMENT.md`.
- Never enable by default for SaaS user data without consent/privacy review.

## Ragas (offline evaluation)

- `evals/` directory: curated Catalan question dataset + ground-truth framework context/answer,
  `evaluate_rag.py` runner using Ragas metrics `faithfulness`, `context_precision`,
  `context_recall`, `response_relevancy`.
- Runs offline/CI only (LLM-as-a-judge adds latency/cost); optional `[eval]` dependency group.
- `faithfulness` is the primary guard for the no-fabricated-citations requirement.

## File ownership (extends the ownership contract in `docs/architecture.md`)

| Agent | Owned paths |
|---|---|
| database | `app/db/models.py`, `app/db/init_db.py`, `db/migrations/**`, `docs/schema.md`, `tests/test_db_models.py`, `tests/test_migrations.py` |
| backend | `app/observability/**`, `app/api/**`, `app/core/config.py`, `app/main.py`, `app/retrieval/llm.py`, `app/retrieval/service.py`, `pyproject.toml`, backend `tests/**`, `evals/**` |
| lead | `docs/observability.md`, `.env.example`, `render.yaml`, `DEPLOYMENT.md`, `PROGRESS.md` |
