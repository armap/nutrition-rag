# Observability Contract (v2)

Goal: see what happens inside every chat request without vendor lock-in, while respecting
`AGENTS.md` (no secrets, no fabricated numbers, no medical advice) and SaaS user privacy.

## Layering decision

| Layer | Role | Enabled by default? |
|---|---|---|
| Core structured request trace (`app/observability/`, `request_traces` table, JSON log) | Per-request timing, retrieval/generation stats, token usage, cost estimate, bottleneck signals | **Yes** (no external service required) |
| OpenTelemetry spans + OTLP exporter | Vendor-neutral distributed tracing (Tempo/Jaeger/Zipkin/Honeycomb/Datadog) | No (`OTEL_ENABLED=true` + OTLP endpoint) |
| LangSmith (LangChain native tracing) | Rich run-tree debugging, datasets, online evals | No (`LANGSMITH_TRACING=true`) |
| Ragas | Offline RAG quality evaluation on curated dataset (never in request path) | Manual / CI |

## Core per-request trace payload

One trace per `POST /api/chat` attempt (including 403/404/429 failures once the workspace is known):

```json
{
  "trace_id": "<uuid>",
  "otel_trace_id": "<32-hex W3C trace id or null>",
  "otel_span_id": "<16-hex W3C span id or null>",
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
  "error_type": null,
  "fallback_reason": null,
  "pubmed_error_type": null
}
```

Rules:
- `query` is **redacted by default** (omitted, `null`) unless `OBSERVABILITY_LOG_PROMPTS=true`;
  `query_sha256` is always present so support can correlate a report without storing raw user text.
- `workflow` ∈ `simple_rag` | `rag_pubmed` | `no_evidence` | `error`.
- `status` ∈ `ok` | `fallback` | `error`. `fallback` = citation-safe extractive fallback used.
- `fallback_reason` explains fallback decisions (`llm_unavailable`, `llm_error:<Exception>`,
  `no_evidence`); `pubmed_error_type` records swallowed external lookup exceptions. These are
  the primary signals for bottleneck analysis (decisions made without full evidence).
- Token counts come only from provider `usage_metadata` when available; otherwise `null`.
- `estimated_cost_usd` is `null` unless `OBSERVABILITY_PRICE_INPUT_PER_1M` /
  `OBSERVABILITY_PRICE_OUTPUT_PER_1M` are configured (no invented pricing).
- Never log `AUTH_SECRET`, `GOOGLE_API_KEY`, `GOOGLE_APPLICATION_CREDENTIALS_JSON`,
  `ADMIN_SYNC_TOKEN`, NCBI keys, or `Authorization` headers.

## Database table (`request_traces`)

Defined in `app/db/models.py` and `db/migrations/002_observability.sql` +
`003_observability_enrichment.sql`:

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
- `otel_trace_id` VARCHAR(32) nullable, indexed; `otel_span_id` VARCHAR(16) nullable
- `fallback_reason` VARCHAR(64) nullable; `pubmed_error_type` VARCHAR(128) nullable
- `created_at` TIMESTAMPTZ NOT NULL DEFAULT now()
- index `(workspace_id, created_at DESC)` and `(created_at DESC)`

## API endpoints (backend)

- `GET /api/workspaces/{workspace_id}/traces?limit=50` — Bearer workspace **admin/owner**;
  404 missing workspace, 403 non-member/non-admin; returns `{"traces": [...]}` with `query`
  omitted unless `OBSERVABILITY_LOG_PROMPTS=true`.
- `GET /api/admin/traces?limit=50` — `X-Admin-Token` (platform admin), platform-wide recent traces.

Both responses include `otel_trace_id`, `otel_span_id`, `fallback_reason`, and `pubmed_error_type`
so a DB trace can be opened directly in Jaeger/Zipkin.

## OpenTelemetry (optional)

Install `pip install '.[observability]'` (already installed by `render.yaml`), set
`OTEL_ENABLED=true` and an OTLP endpoint. `init_otel(app, service_name)` runs **after** the
FastAPI app is constructed and calls `FastAPIInstrumentor.instrument_app(app, excluded_urls="/health")`.
If enabled without an endpoint, initialization is skipped with a warning and chat continues normally.

Standard environment variables honored: `OTEL_SERVICE_NAME`, `OTEL_EXPORTER_OTLP_PROTOCOL`
(`grpc` default or `http/protobuf`), `OTEL_EXPORTER_OTLP_ENDPOINT`,
`OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS`, TLS/insecure flags,
`OTEL_RESOURCE_ATTRIBUTES`. Resource attributes include `service.name`, `service.version`, and
`deployment.environment.name`.

Span tree for `POST /api/chat` (each span starts/ends around the actual work, nested under
the active parent; `error.type` and exception events record only exception class names):

```
chat.request
├── chat.conversation.validate
├── chat.quota.consume
├── chat.retrieval                 (db.system=postgresql, nutrition.documents_retrieved)
│   └── chat.retrieval.db
├── chat.pubmed                    (nutrition.pubmed.enabled, nutrition.pubmed.articles_found)
│   ├── chat.pubmed.cache          (db.system=postgresql)
│   └── chat.pubmed.api
├── chat.generation                (nutrition.fallback.reason on fallback)
│   └── chat.generation.llm        (gen_ai.operation.name, gen_ai.request.model,
│                                   gen_ai.usage.input_tokens/output_tokens)
└── chat.persistence.save          (db.system=postgresql, nutrition.persistence.saved)
```

`POST /api/public/chat` emits `public.request` → `public.retrieval`, `public.pubmed`
(with `public.pubmed.cache` / `public.pubmed.api`), `public.generation` →
`public.generation.llm`, plus a privacy-safe JSON log line. It creates **no** DB rows
(conversations, messages, usage, or `request_traces`) and never records the raw question.

Correlation: `span_context_ids()` writes the W3C `otel_trace_id`/`otel_span_id` into the core
trace and JSON log; `nutrition.trace_id` carries the core UUID into OTel and LangSmith
metadata. No raw query, prompt, answer, `user.id`, or `workspace.id` is put on OTel spans.

Local visualization with Jaeger (`:16686`) and Zipkin (`:9411`) via an OTel Collector:

```bash
docker compose --profile observability up -d
OTEL_ENABLED=true OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf \
  OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318 make dev-backend
```

`docker/otel-collector.yaml` receives OTLP on `:4317`/`:4318` and exports to both backends.
Hosted collectors (Tempo, Honeycomb, Datadog, Jaeger) work by pointing
`OTEL_EXPORTER_OTLP_ENDPOINT` at them; Zipkin requires an OTLP→Zipkin collector or
`opentelemetry-exporter-zipkin`.

## LangSmith (optional)

- `LANGSMITH_TRACING=false` default. `app/observability/langsmith.py` validates
  `LANGSMITH_API_KEY` at startup and warns when missing; LangChain's native tracing
  (`langsmith>=0.18`, declared in `[observability]`) activates via environment variables.
- `model.invoke` receives `config={"run_name": ..., "metadata": {...}}` with only safe
  correlation fields (`trace_id`, `otel_trace_id`, `workflow`, `model`, `endpoint`), never
  raw prompts or answers.
- **Privacy:** when enabled against the hosted cloud, full prompts (question + retrieved
  framework chunks + history) and answers leave this host and are billed per trace. Keep
  `LANGSMITH_HIDE_INPUTS=true` and `LANGSMITH_HIDE_OUTPUTS=true` for shared/user data, or
  use a self-hosted/BYOC `LANGSMITH_ENDPOINT`. Document retention (base 14d / extended 180d)
  and plan limits in `DEPLOYMENT.md`; never enable by default for SaaS user data.

## Ragas (offline evaluation)

- `evals/` directory: curated Catalan question dataset + ground-truth framework context/answer,
  `evaluate_rag.py` runner using Ragas metrics `faithfulness`, `context_precision`,
  `context_recall`, `response_relevancy`.
- Runs offline/CI only (LLM-as-a-judge adds latency/cost); optional `[eval]` dependency group.
- `faithfulness` is the primary guard for the no-fabricated-citations requirement.

## Bottleneck analysis workflow

To find decisions made without sufficient signal, walk a chat trace and check:
1. Every `status="fallback"` has a `fallback_reason` and a `chat.generation` fallback event.
2. Every PubMed skip/failure has `pubmed_error_type` or `nutrition.pubmed.enabled=false`.
3. Retrieval returned enough evidence for the generation decision (`nutrition.documents_retrieved`,
   `nutrition.pubmed.articles_found`); zero evidence with `status="ok"` indicates a signal gap.
4. OTel and DB traces join on `otel_trace_id`, and LangSmith runs join on `metadata.trace_id`.
5. Public chat spans/log show `status`, `documents_retrieved`, and any swallowed error types.

## File ownership (extends the ownership contract in `docs/architecture.md`)

| Agent | Owned paths |
|---|---|
| database | `app/db/models.py`, `app/db/init_db.py`, `db/migrations/**`, `docs/schema.md`, `tests/test_db_models.py`, `tests/test_migrations.py` |
| backend | `app/observability/**`, `app/api/**`, `app/core/config.py`, `app/main.py`, `app/retrieval/llm.py`, `app/retrieval/service.py`, `pyproject.toml`, backend `tests/**`, `evals/**` |
| lead | `docs/observability.md`, `docs/public-chat.md`, `.env.example`, `docker-compose.yml`, `docker/otel-collector.yaml`, `render.yaml`, `DEPLOYMENT.md`, `PROGRESS.md`, `.github/workflows/ci.yml` |
