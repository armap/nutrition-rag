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

### Production (managed OTLP + SSO)

Production uses Grafana Cloud Tempo as the managed OTLP backend with Google/GitHub SSO for
dashboard access (step-by-step in `DEPLOYMENT.md`). `render.yaml` enables
`OTEL_ENABLED=true` with `OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf`; supply
`OTEL_EXPORTER_OTLP_ENDPOINT` and `OTEL_EXPORTER_OTLP_HEADERS` (Grafana Cloud generates
`Authorization=Basic <base64(instanceID:token)>`, or `Authorization=Bearer <token>` works with
access-policy tokens) as Render dashboard values, then open Grafana → Explore → Tempo and
search `nutrition-rag-api` or paste `otel_trace_id` from a `request_traces` row. Harness spans
exported from CI appear under `nutrition-rag-harness` when the endpoint is set as a GitHub
repository **Variable** and the header as a GitHub **Secret**.

`force_flush()` in `app/observability/otel.py` is called by `HarnessTrace.save()` before a
short-lived CLI/CI process exits, so `BatchSpanProcessor` spans are not lost on exit.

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

- `evals/` directory: `dataset.json` holds only curated Catalan `question` + `ground_truth`
  (verified against the owner Google Doc). `evaluate_rag.py` executes the real application
  pipeline per question (`retrieve_all_framework_chunks` + `synthesize_answer`, matching
  `POST /api/public/chat`) to capture the actual retrieved `contexts` and generated `answer`,
  then scores them with Ragas metrics `faithfulness`, `context_precision`, `context_recall`,
  and `answer_relevancy`. Pre-defined `contexts`/`answer` fields are rejected.
- Runs offline only (LLM-as-a-judge adds latency/cost; never in the request path); optional
  `[eval]` dependency group (`pip install -e '.[eval]'`) and `make eval` target. Requires a
  populated framework database (`DATABASE_URL`, overridable via `--db-url`) and the app's LLM
  credentials (`.env` is loaded automatically); optional `--limit`, `--language`, `--db-url`.
  Writes `evals/results.json` (gitignored) with scores and per-question retrieval/generation
  diagnostics (`documents_retrieved`, `generation_status`, `failure`).
- `faithfulness` is the primary guard for the no-fabricated-citations requirement. Ragas
  metrics do not verify framework-vs-research source boundaries; keep `ground_truth` aligned
  with the owner Google Doc and add no-evidence cases to test the "don't fabricate" invariant.
- `TopKContextPrecision.build()` limits `context_precision` to the first
  `EVAL_CONTEXT_PRECISION_TOP_K` (default 10) relevance-ranked chunks. Public chat retrieves
  *all* framework chunks (94 today), and Ragas judges every context separately, which caused
  repeated 120s job timeouts. All retrieved contexts still go to synthesis, `faithfulness`,
  `context_recall`, and LangSmith traces; `RunConfig(max_workers=1, timeout=240)` serializes
  judging to avoid provider rate limits.

### LangSmith ↔ Ragas failure diagnosis

When `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` are set, `evals/evaluate_rag.py` creates
one parent `ragas_evaluation` run with one `ragas_question_N` child per question, so individual
failures can be inspected in the LangSmith UI alongside the real application inputs and outputs:

- Child `inputs`: `question` and `contexts` (or `question_hidden` + `contexts_count` by default).
- Child `outputs`: `scores` (`faithfulness`, `context_precision`, `context_recall`,
  `answer_relevancy`), `failure` (`stage`, `reasons`, `ground_truth_context_overlap`), plus
  `answer` and `ground_truth` when content is included.
- Child `metadata`: `language`, `documents_retrieved`, `generation_status`, `answer_chars`,
  `evaluation_index`, `failure_stage`, `failure_reasons`, `ground_truth_context_overlap`.
- Parent `outputs`: `summary`, `num_questions`, `failure_counts` by stage.

**Privacy:** `LANGSMITH_HIDE_INPUTS=true` / `LANGSMITH_HIDE_OUTPUTS=true` remain the defaults.
Raw questions, retrieved chunks, answers, and ground truth are uploaded **only** with
`--langsmith-content` or `LANGSMITH_EVAL_INCLUDE_CONTENT=true`; otherwise safe counts/scores
and failure classification are uploaded with the raw content omitted. The LangSmith 0.18
client scrubs `inputs`/`outputs` under the hide flags, so the evaluator uses `RunTree` with
`extra={"metadata": ...}` and `patch(exclude_inputs=False)` to honor the opt-in explicitly.

Failure stages (`FAILURE_THRESHOLDS` in `evals/evaluate_rag.py`, deterministic, with a `1e-6`
tolerance for judge float noise), in priority order:

| Stage | Meaning | Signals |
|---|---|---|
| `retrieval` | No relevant evidence was returned | 0 documents, `generation_status="no_evidence"`, `context_recall < 0.50`, or (if the judge metric timed out) `ground_truth_context_overlap < 0.30` |
| `incomplete_evidence` | Some evidence retrieved, but missing or noisy | `context_recall < 0.90`, `context_precision < 0.70`, or (fallback) `ground_truth_context_overlap < 0.80` |
| `answer_generation` | Evidence sufficient, answer failed | `faithfulness < 0.90`, `answer_relevancy < 0.70`, `generation_status` in `{fallback, empty_answer}` |
| `ok` | No threshold breached | — |

`ground_truth_context_overlap` is a deterministic fraction of ground-truth content words found
in retrieved contexts; it is recorded on every question and acts as a fallback when a judge
metric is unavailable. If `context_recall` is low while overlap is high, suspect a stale or
incorrect `ground_truth` in `evals/dataset.json` before treating it as a retrieval bug.

Examples:

```bash
# Safe metadata/scores only (respects LANGSMITH_HIDE_INPUTS/OUTPUTS)
make eval

# Full per-question content in LangSmith for failure inspection
LANGSMITH_EVAL_INCLUDE_CONTENT=true make eval
# or: .venv/bin/python -m evals.evaluate_rag --limit 1 --langsmith-content
```

For a genuinely read-only framework DB connection, use a Postgres role created via SQL
(`CREATE ROLE ... LOGIN PASSWORD ...`, granted `pg_read_all_data` and
`default_transaction_read_only=on`). Neon-created console roles are members of
`neon_superuser` and cannot be restricted to read-only by revoking table privileges, because
`neon_superuser` membership cannot be revoked by `neondb_owner`.

## Harness-level observability (runtime + process)

App tracing answers "what did the system do"; the harness layer also answers "why should this
change be accepted" (Lecture 11). Both layers are implemented here and share the same OTLP
collector when `OTEL_ENABLED=true`.

**Runtime layer (`harness/`):** one session trace, one span per task, and a sub-span per
verification step:

```
harness.session                     (service.name=nutrition-rag-harness, vcs.revision,
│                                    vcs.ref.head.name, vcs.status.clean,
│                                    harness.artifact.*.id/.sha256)
└── harness.task                    (harness.task.name, code.namespace, artifact hashes,
    │                                harness.evaluator.grade.*, evidence)
    ├── harness.verification        (code.function, harness.verification.step/command/
    │                                exit_code, error.type, duration)
    ├── harness.verification
    └── ...
```

- Enabled by `make harness-trace` (runs `make test`, `make typecheck`, `make lint`, `make build`
  inside the trace) or `python -m harness run [--step NAME=COMMAND] [--e2e] [--grade DIM=GRADE]`.
  `--e2e` appends `scripts/e2e_smoke.py` (requires `DATABASE_URL` + running API/Postgres).
- A local JSON trace (`.harness/traces/latest.json`, gitignored) is **always** written, so the
  harness remains observable without an OTLP endpoint. With `OTEL_ENABLED=true`, the same
  hierarchy is exported to the configured OTLP backend (local Jaeger/Zipkin via
  `docker/otel-collector.yaml`, or production Grafana Cloud Tempo) with a distinct
  `service.name` (`nutrition-rag-harness`) so it can be filtered separately from `nutrition-rag-api`.
- **CI collection:** `.github/workflows/ci.yml` runs `make harness-trace` (the same four steps
  as `make check`) instead of bare `make check`, labels the session
  `ci-<run_id>-<run_attempt>`, and uploads `.harness/traces/latest.json` +
  `.harness/reports/latest-bottlenecks.md` as a workflow artifact with `if: always()` so
  failed runs remain inspectable. Spans are exported when
  `vars.OTEL_EXPORTER_OTLP_ENDPOINT` (GitHub Variable) and
  `secrets.OTEL_EXPORTER_OTLP_HEADERS` (GitHub Secret) are set.
  `HARNESS_SESSION_ID` and `HARNESS_TASK` are overridable Make variables for correlating runs.
- `error.type` carries exception/command class names only; command output tails are capped and
  credential-like tokens are redacted. No raw prompts, answers, user IDs, or workspace IDs.
- `otlp_endpoint` + `OTEL_SERVICE_NAME` are shared with the app layer, so harness and app traces
  can be compared side by side in Jaeger/Zipkin.

**Process layer (`docs/harness/`):** committed, inspectable decision artifacts:

- `docs/harness/sprint-contract.md` — Scope, Verification Standards, Exclusions (negotiated
  before coding begins).
- `docs/harness/evaluator-rubric.md` — dimension-by-dimension A/B/C/D grading criteria with
  explicit evidence requirements (no subjective "it doesn't feel right" rejections).
- `harness/artifacts.py` parses both, computes stable SHA-256 digests and 12-hex IDs, and
  attaches `harness.artifact.{contract,rubric}.{id,sha256,path}` to session and task spans.
  The runner auto-grades `Code correctness` from verification exit codes and records evidence;
  remaining dimensions are graded by the evaluator with `--grade` / `--evidence` (or
  `set_rubric_scores`) and cited trace signals.
- `PROGRESS.md` records the artifact IDs and rubric evidence in the handoff.

## Bottleneck analysis workflow

`python -m harness analyze <trace.json> --out <report.md>` (also run by `make harness-trace`)
walks the session → task → verification tree and emits a Markdown table where **every finding
states a concrete fix**:

- Process gaps: missing contract/rubric hash, no task spans, unverified tasks, missing
  evidence-based grades for rubric dimensions, slow sessions/steps.
- Runtime gaps: failed verification or task without `error.type`, missing exit code.
- App-layer signals (pass exported step-(a) spans with `--app-trace <spans.json>`): fallback
  without `nutrition.fallback.reason`, swallowed PubMed failure without `error.type`,
  `public.request` without phase sub-spans, `gen_ai` span without `gen_ai.request.model`, and
  ERROR status without `error.type`.

Manual spot checks when inspecting a live chat trace:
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
| lead | `harness/**`, `docs/harness/**`, `docs/observability.md`, `docs/public-chat.md`, `.env.example`, `docker-compose.yml`, `docker/otel-collector.yaml`, `render.yaml`, `DEPLOYMENT.md`, `PROGRESS.md`, `Makefile`, `.github/workflows/ci.yml` |
