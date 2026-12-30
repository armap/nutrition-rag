# Scoring Rubric: Harness Observability Sprint

Evaluate each dimension against recorded evidence (trace JSON, OTel spans, and
verification exit codes), not subjective impression. A dimension below A fails
the sprint and returns specific, fixable feedback to the generator.

| Dimension | A | B | C | D |
|---|---|---|---|---|
| Code correctness | All verification steps exit 0; no test weakened, skipped, or deleted | Main flow passes; one non-critical check fails with a recorded error type | Partial pass; core verification fails or signals are missing | Build or test suite fails to run |
| Architecture compliance | Session → task → verification span hierarchy uses standard `service.name`, `vcs.*`, `code.*`, `error.type`; app behavior and schema unchanged | Hierarchy present but minor conventional attributes missing | Custom-only attributes; no OTel integration | Changes app behavior or violates ownership/privacy invariants |
| Test coverage | Deterministic tests cover OTel spans, local trace JSON, artifact hashes, analyzer findings, and CLI failure paths | Main flow covered; one analyzer branch untested | Skeleton tests only | No tests |
| Process observability | Contract and rubric are committed, parsed, hashed into spans, and their hashes appear in the handoff; rubric grades carry evidence | Artifacts present but hashes or evidence incomplete | Artifacts missing or unparseable | No inspectable decision artifacts |

Evidence to record per dimension: `trace.set_rubric_scores(task, {...}, evidence=...)`
with command exit codes, durations, span names, and artifact IDs. The runner
auto-grades `Code correctness` from verification exit codes; the remaining
dimensions are graded by the evaluator with cited trace evidence.
