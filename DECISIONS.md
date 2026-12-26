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

**Why:** The backend remains the authority for authentication, workspace authorization,
quotas, ingestion, retrieval, and response generation. The frontend is a presentation
client, not a security boundary.

**Constraint:** Do not move authorization or quota enforcement into the browser.

## D2 — The owner's Google Doc is the canonical nutrition framework

**Decision:** Maintain one owner-controlled Google Doc as the source of truth for the
shared nutrition framework. End users do not upload or edit this corpus.

**Why:** There must be one governed framework rather than tenant-specific copies or
user-managed competing versions.

**Constraint:** Framework ingestion is a privileged backend operation; the indexed
framework corpus is global and read-only to end users.

## D3 — Preserve evidence provenance and distinguish evidence classes

**Decision:** Keep owner-framework guidance, peer-reviewed scientific literature, and
expert/social commentary distinguishable throughout retrieval and answer generation.

**Why:** These sources have different authority and evidentiary status. Combining them
without provenance would misrepresent the strength or origin of a claim.

**Constraint:** Cite retrieved sources, preserve provenance, and disclose uncertainty
or conflicting evidence. Do not present research output as individual medical advice.

## D4 — Isolate tenant activity while sharing the framework corpus

**Decision:** Workspaces scope user activity and SaaS records, while the owner framework
corpus remains global. Membership validation is server-side; conversations remain
private to their creating user.

**Why:** This avoids duplicating the canonical corpus for every tenant while preserving
authorization and conversation privacy.

**Constraint:** Never trust a client-supplied workspace ID as authorization. Quota
updates must be atomic, and invalid or unauthorized requests must not consume quota.

## D5 — Evolve the database additively and keep ordinary tests deterministic

**Decision:** Use PostgreSQL/pgvector with additive, idempotent, non-destructive
migrations. Keep ordinary tests independent of live third-party services and
production credentials.

**Why:** Safe deployments must preserve existing data, and CI must provide repeatable
feedback without depending on external provider availability.

**Constraint:** Do not drop or rewrite production data without explicit approval.
Provider-specific tests should inject deterministic fakes; live integrations belong
in explicitly configured integration or smoke tests.
