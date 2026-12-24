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
- `conversation_id` is optional and stateless: the supplied value is echoed back,
  or a fresh UUID is generated when omitted. No conversation or message rows are
  created, so no authorization or tenant scoping is required.
- Only `answer` should be rendered by the widget. It is plain human-readable prose:
  no markdown, links/URLs, bracket citations, headings, reference lists, disclaimers,
  or "Based on the provided evidence" preambles.

## Evidence and safety

The endpoint reuses `retrieve_framework_chunks` (Postgres/pgvector with keyword
fallback), optional cached PubMed lookup (`PUBMED_ENABLED`), and
`synthesize_answer(..., plain=True)` in `app/retrieval/llm.py`. The plain prompt
forbids formatting, links, citations, and disclaimers, and
`sanitize_plain_text` strips any residual markdown, URLs, bracket markers,
reference sections, and disclaimer sentences as a defensive second layer.

When no evidence is retrieved or the LLM fails, the endpoint returns a short honest
plain-text message and never fabricates references or evidence.

For a widget hosted outside the configured frontend origin, add its origin to
`CORS_ORIGINS` in the backend environment.
