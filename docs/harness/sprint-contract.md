# Sprint Contract: Harness-Level Observability (Lecture 11)

## Scope
- Add `harness/` runtime tracing: one session trace (`harness.session`), a span per task (`harness.task`), and verification sub-spans (`harness.verification`) for `make test`, `make typecheck`, `make lint`, `make build`, and optional e2e smoke.
- Annotate spans with standard OpenTelemetry attributes (`service.name`, `vcs.revision`, `vcs.ref.head.name`, `code.namespace`, `code.function`, `error.type`) and durations; emit to the same OTLP collector as app spans when `OTEL_ENABLED=true`, and always write a local JSON trace.
- Commit inspectable process artifacts (`docs/harness/sprint-contract.md`, `docs/harness/evaluator-rubric.md`) and attach their IDs and SHA-256 hashes to session and task spans.
- Add `harness analyze` to walk harness and app traces for information bottlenecks, with an explicit fix for every finding.
- Add `make harness-trace`, deterministic tests, and updates to `docs/observability.md` and `PROGRESS.md`.

## Verification Standards
- `make check` passes: backend pytest, frontend Vitest, `tsc -b`, ESLint, and Vite build; no test weakened or skipped.
- `python -m harness run` produces a nested session → task → verification trace JSON, a Markdown bottleneck report, and hashed contract/rubric attributes on OTel spans (verified with an in-memory exporter).
- `python -m harness analyze` flags missing artifacts, unverified tasks, failed verifications without `error.type`, partial rubric grades, slow steps, and step-(a) app bottlenecks (fallback without reason, silent PubMed failure, untraced public chat).
- No secrets, raw prompts, answers, or user/workspace IDs appear in spans or local trace files.
- `git status` contains no unrelated, secret, or generated trace files after the final commit.

## Exclusions
- No changes to the app's chat/API behavior, database schema, or production deployment topology.
- No live third-party tracing backend, LangSmith cloud, or Docker stack exercised locally (daemon unavailable); verification uses deterministic in-memory exporters.
- No automatic merge to `main` or merge of the observability branch; the user creates pull requests manually.
