# Public plain-text chat endpoint

`POST /api/public/chat` serves the embedded chat widget without authentication,
workspace selection, quota enforcement, usage accounting, or persisted conversations.

## Contract

Request:

```json
{ "question": "How much protein do I need?", "conversation_id": null }
```

Response:

```json
{ "answer": "Plain prose answer.", "conversation_id": "..." }
```

- `question` is required (non-empty string).
- Telemetry: no conversations, messages, usage records, or `request_traces` rows are created.
  When `OTEL_ENABLED=true`, privacy-safe OTel spans (`public.request` and phase subspans) and
  one JSON log line are emitted with timings/counts/error types only — never the raw question
  or answer (see `docs/observability.md`).
- `conversation_id` is optional and stateless: the supplied value is echoed back,
  or a fresh UUID is generated when omitted. No conversation or message rows are
  created, so no authorization or tenant scoping is required.
- Only `answer` should be rendered by the widget. It is plain human-readable prose:
  no markdown, links/URLs, bracket citations, headings, reference lists, disclaimers,
  or "Based on the provided evidence" preambles.

## Evidence and safety

The endpoint uses `retrieve_all_framework_chunks` (Postgres/pgvector similarity
with keyword ranking fallback, preserving every indexed framework chunk in
relevance order without a top-3 cutoff), optional cached PubMed lookup
(`PUBMED_ENABLED`), and `synthesize_answer(..., plain=True)` in
`app/retrieval/llm.py`. Unlike `/api/chat`, which retrieves a small top-k set,
the public chat sends the full owner framework to the model so broad questions
about diet, weight, and health are answered comprehensively from the whole
document. The comprehensive plain prompt asks for complete, multi-paragraph
plain prose covering all directly relevant framework guidance, never refuses
when related guidance exists in the framework, and treats PubMed metadata as
supplementary only. It forbids formatting, links, citations, and disclaimers;
`sanitize_plain_text` strips any residual markdown, URLs, bracket markers,
reference sections, and disclaimer sentences while preserving paragraph breaks
as a defensive second layer.

When no evidence is retrieved or the LLM fails, the endpoint returns a short honest
plain-text message and never fabricates references or evidence.

For a widget hosted outside the configured frontend origin, add its origin to
`CORS_ORIGINS` in the backend environment.
