# Durable Design Decisions

This is a concise record of decisions that materially constrain future product or
engineering work. It is intentionally not a changelog: routine implementation choices,
temporary fixes, and decisions already obvious from local code do not belong here.

The entries below capture the current architectural baseline retrospectively. They do
not imply that every decision was made on the date this file was introduced.

## D1 — Keep the web client, API, and data layer separate

**Decision:** Use React + TypeScript for the web client, FastAPI for the application
and RAG orchestration layer, and PostgreSQL + pgvector for persistent relational and
vector data.

**Why:** This separation keeps presentation independent from application policy and
allows the backend to coordinate authentication, retrieval, ingestion, and response
generation.

## D2 — The owner's Google Doc is the canonical nutrition framework

**Decision:** Maintain one owner-controlled Google Doc as the source of truth for the
shared nutrition framework. End users do not upload or edit this corpus.

**Why:** A single governed source avoids competing tenant-specific copies and keeps
framework maintenance under the owner's control.

## D3 — Preserve evidence provenance and distinguish evidence classes

**Decision:** Keep owner-framework guidance, peer-reviewed scientific literature, and
expert/social commentary distinguishable throughout retrieval and answer generation.

**Why:** These sources have different authority and evidentiary status. Combining them
without provenance would misrepresent the strength or origin of a claim.

## D4 — Isolate tenant activity while sharing the framework corpus

**Decision:** Workspaces scope user activity and SaaS records, while the owner framework
corpus remains global. Conversations remain private to their creating user.

**Why:** Sharing one canonical framework avoids corpus duplication while workspace
scoping preserves separation of tenant activity and user conversations.

## D5 — Evolve the database additively and keep ordinary tests deterministic

**Decision:** Use PostgreSQL/pgvector with additive, idempotent, non-destructive
migrations. Keep ordinary tests independent of live third-party services and
production credentials.

**Why:** Safe deployments must preserve existing data, and CI must provide repeatable
feedback without depending on external provider availability.

## D6 — Agent-decided, token-free end-to-end verification gate

**Decision:** The required `API + Postgres end-to-end flow` status check is dispatched
from `ci.yml` using GitHub's built-in `GITHUB_TOKEN` (`actions: write`). The coding agent
decides whether a change is cross-component by setting `.github/e2e-decision` to `run` or
`skip` (default `run`) in the final PR commit.

**Why:** End-to-end verification is required only for cross-component changes, a skipped
GitHub Actions job cannot satisfy a required status check, and using the built-in token
avoids personal access tokens or local credentials.

## D7 — Observability lives in both the app and the harness

**Decision:** Keep app-level tracing (`app/observability/`, DB/log/OTel/LangSmith correlation)
and harness-level tracing (`harness/`, one session trace → task spans → verification sub-spans)
as complementary layers sharing the same OTLP collector. Always emit a local JSON harness
trace even when OTLP export is disabled, and commit sprint contracts plus evaluator rubrics
as inspectable artifacts whose SHA-256 hashes are attached to spans.

**Why:** Runtime traces explain what the app and verification gate actually did, while
contracts and rubrics explain why a change should be accepted; neither layer substitutes for
the other, and observability must not depend on an external backend or on an agent's ad-hoc logs.

## D8 — Managed OTLP with SSO for production, and automatic harness-trace collection in CI

**Decision:** Production exports app spans to a managed OTLP backend (Grafana Cloud Tempo)
authenticated by a secret header and viewed through SSO-protected Grafana Explore, while
`request_traces` in Postgres stays the durable operational record and the local Jaeger/Zipkin
stack remains dev-only. CI runs `make harness-trace` in place of bare `make check`, uploads
the local trace JSON and bottleneck report as an artifact on every run (including failures),
and exports harness spans to the same OTLP backend when the repository OTLP variable (endpoint) and secret (auth header) are configured.

**Why:** Local Jaeger/Zipkin are not reachable from Render and have no built-in user
authentication, so they cannot serve production traces "with my user"; a managed backend with
SSO provides authenticated access without operating a collector. Running the verification gate
inside the harness in CI makes coding-agent observability automatic rather than opt-in, and
uploading artifacts guarantees failed runs are still inspectable.
