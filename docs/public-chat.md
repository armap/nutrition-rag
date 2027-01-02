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

## Embedded widget message bridge and Summary Why links

The static Optimal Nutrition page (`public/optimal-nutrition/index.html`) embeds the
React `ChatWidget` in a floating iframe (`/?widget=1&lang=<lang>`, managed by
`public/optimal-nutrition/ui-toggle.js`). All cross-window messages use `postMessage`
targeting `window.location.origin`, and receivers accept only messages whose
`event.origin === window.location.origin` (the parent also requires
`event.source === frame.contentWindow`):

- Parent → widget `{ type: 'nutrition-lang', lang }`: updates the widget language
  (`ca` | `es` | `en`) without reloading the iframe.
- Widget → parent `{ type: 'nutrition-widget-ready' }`: sent once on widget mount so
  the parent knows the message listener is active. The parent queues outgoing
  questions until this signal arrives, so questions clicked before the iframe
  finishes loading are never dropped.
- Parent → widget `{ type: 'nutrition-ask', question, lang? }`: appends `question`
  as a new user bubble, sets the widget language to `lang` when provided, and
  immediately calls `POST /api/public/chat` (with `language` and the widget's
  `conversation_id`). The plain-text RAG answer is appended as an assistant bubble;
  on request failure a localized error bubble is shown. Multiple questions can be
  in flight concurrently (in-flight counter drives the thinking indicator, and
  manual composer submits are paused while thinking).

In **Summary view**, clicking a trailing blue `→ Perquè?` / `→ ¿Por qué?` / `→ Why?`
link (`.why-btn`) opens (or reopens) the floating AI assistant window and asks why
the statement immediately to the left of that label is true:

- Statement extraction clones the enclosing `<p>`, removes `.why-btn` and `.chip`
  elements, normalizes whitespace, and strips the trailing `→` / punctuation.
- Question format by active view language:
  - CA: `Per què és cert que «<statement>»?`
  - ES: `¿Por qué es cierto que «<statement>»?`
  - EN: `Why is it true that "<statement>"?`
- The question is sent via the bridge above to `/api/public/chat`, which retrieves
  from the indexed Google Doc framework in Postgres/pgvector
  (`retrieve_all_framework_chunks`) and synthesizes a plain-prose answer in the
  requested language. Clicking a Why link does not switch away from Summary view or
  toggle sections.
