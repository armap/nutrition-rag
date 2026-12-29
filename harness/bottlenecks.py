"""Information-bottleneck analysis for harness and app traces.

A bottleneck is a decision point whose recorded signals are insufficient to
explain or reproduce the decision (for example a fallback with no reason, a
failed verification with no error type, or a public chat request with no phase
spans). Every finding states the concrete fix, per AGENTS.md.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

DEFAULT_SLOW_MS = 60_000


@dataclass(frozen=True)
class Finding:
    severity: str
    code: str
    span: str
    reason: str
    fix: str


def _span_attrs(span: dict[str, Any]) -> dict[str, Any]:
    return span.get("attributes") or {}


def _span_events(span: dict[str, Any]) -> list[dict[str, Any]]:
    return span.get("events") or []


def analyze_app_spans(spans: list[dict[str, Any]]) -> list[Finding]:
    """Check step-(a) app spans for decisions made without sufficient signal."""
    findings: list[Finding] = []
    names = {str(span.get("name")) for span in spans}
    for span in spans:
        name = str(span.get("name"))
        attrs = _span_attrs(span)
        events = _span_events(span)
        event_names = [str(event.get("name")) for event in events]
        event_attrs = {k: v for event in events for k, v in (event.get("attributes") or {}).items()}

        if "fallback" in name.lower() or "nutrition.fallback" in event_names:
            if not (attrs.get("nutrition.fallback.reason") or event_attrs.get("nutrition.fallback.reason")):
                findings.append(
                    Finding(
                        "high",
                        "fallback_without_reason",
                        name,
                        "A citation-safe fallback happened without a recorded reason.",
                        "Set nutrition.fallback.reason (e.g. llm_unavailable, llm_error:<Type>, no_evidence) "
                        "on chat.generation and add a fallback event.",
                    )
                )

        if name.startswith("chat.pubmed") or "pubmed.failed" in event_names:
            if "pubmed.failed" in event_names and not (
                attrs.get("nutrition.pubmed.error_type") or event_attrs.get("error.type")
            ):
                findings.append(
                    Finding(
                        "medium",
                        "silent_external_failure",
                        name,
                        "A PubMed lookup failure was swallowed without an error type.",
                        "Record nutrition.pubmed.error_type and a pubmed.failed event with error.type "
                        "in the PubMed exception handler.",
                    )
                )

        if name == "public.request":
            has_phase_child = any(
                child.startswith("public.") and child != "public.request" for child in names
            )
            if not has_phase_child:
                findings.append(
                    Finding(
                        "medium",
                        "untraced_public_chat",
                        name,
                        "Public chat emitted a request span but no phase sub-spans.",
                        "Wrap public retrieval, PubMed, and generation in phase_span() children "
                        "of public.request (docs/public-chat.md).",
                    )
                )

        if attrs.get("gen_ai.operation.name") and not attrs.get("gen_ai.request.model"):
            findings.append(
                Finding(
                    "low",
                    "llm_missing_model",
                    name,
                    "A generation span does not identify the model used.",
                    "Set gen_ai.request.model from the configured settings on chat.generation.llm.",
                )
            )

        status = span.get("status") or {}
        if status.get("status_code") in {"ERROR", "STATUS_CODE_ERROR", 2} and not attrs.get("error.type"):
            findings.append(
                Finding(
                    "medium",
                    "span_error_without_type",
                    name,
                    "An error span has no error.type attribute.",
                    "Record error.type with the exception class name only (never the message).",
                )
            )
    return findings


def analyze_trace(trace: dict[str, Any], *, slow_threshold_ms: int = DEFAULT_SLOW_MS) -> dict[str, Any]:
    """Walk a local harness trace (and optional app span signals) for bottlenecks."""
    findings: list[Finding] = []
    artifacts = trace.get("artifacts") or {}
    session = trace.get("session") or {}
    session_name = f"harness.session:{session.get('id', 'unknown')}"

    for kind in ("contract", "rubric"):
        artifact = artifacts.get(kind)
        if not artifact or not artifact.get("sha256") or not artifact.get("id"):
            findings.append(
                Finding(
                    "high",
                    f"missing_{kind}",
                    session_name,
                    f"No hashed sprint {kind} artifact attached to the session trace.",
                    f"Pass --{kind} <path> to 'python -m harness run' so the {kind} is "
                    "inspectable and its hash is recorded on the span.",
                )
            )

    if session.get("status") == "error" and not session.get("error_type"):
        findings.append(
            Finding(
                "high",
                "session_error_without_type",
                session_name,
                "Session failed without an error.type.",
                "Let exceptions propagate through HarnessTrace so phase_span records error.type.",
            )
        )

    if int(session.get("duration_ms") or 0) > slow_threshold_ms:
        findings.append(
            Finding(
                "low",
                "slow_session",
                session_name,
                f"Session exceeded {slow_threshold_ms} ms.",
                "Inspect the slowest verification sub-spans below and split or parallelize work.",
            )
        )

    tasks = trace.get("tasks") or []
    if not tasks:
        findings.append(
            Finding(
                "high",
                "no_task_spans",
                session_name,
                "Session recorded no task spans.",
                "Wrap each task in 'with session.task(name):' inside the harness runner.",
            )
        )

    for task in tasks:
        task_name = str(task.get("name", "unknown"))
        verifications = task.get("verifications") or []
        if not verifications:
            findings.append(
                Finding(
                    "high",
                    "unverified_task",
                    f"harness.task:{task_name}",
                    "Task completed with no verification sub-spans.",
                    "Run the contract's verification standards via 'with task.verification(...)'.",
                )
            )
        if task.get("status") == "error" and not task.get("error_type"):
            findings.append(
                Finding(
                    "high",
                    "task_error_without_type",
                    f"harness.task:{task_name}",
                    "Task failed without an error.type.",
                    "Re-raise task exceptions inside the task context manager.",
                )
            )
        rubric = artifacts.get("rubric") or {}
        scores = task.get("rubric_scores") or {}
        expected_dimensions = {
            str(dim.get("dimension"))
            for dim in (rubric.get("dimensions") or [])
            if isinstance(dim, dict) and dim.get("dimension")
        }
        if expected_dimensions:
            missing = sorted(expected_dimensions - set(scores))
            if missing:
                findings.append(
                    Finding(
                        "medium",
                        "missing_rubric_grades",
                        f"harness.task:{task_name}",
                        f"No evidence-based grade for rubric dimensions: {', '.join(missing)}.",
                        "Evaluate each dimension against the rubric and call "
                        "trace.set_rubric_scores(task, {...}, evidence=...) with concrete evidence.",
                    )
                )
        for verification in verifications:
            span = f"harness.verification:{verification.get('step', 'unknown')}"
            exit_code = verification.get("exit_code")
            failed = verification.get("status") == "error" or (
                exit_code is not None and exit_code != 0
            )
            if failed and not verification.get("error_type"):
                findings.append(
                    Finding(
                        "high",
                        "verification_error_without_type",
                        span,
                        "Verification failed without an error.type signal.",
                        "Record error.type (exception class or command exit reason) on the verification span.",
                    )
                )
            if exit_code is None:
                findings.append(
                    Finding(
                        "low",
                        "verification_missing_exit_code",
                        span,
                        "Verification has no recorded exit code.",
                        "Run verification commands through harness.verify.run_command and store exit_code.",
                    )
                )
            if int(verification.get("duration_ms") or 0) > slow_threshold_ms:
                findings.append(
                    Finding(
                        "low",
                        "slow_verification",
                        span,
                        f"Verification exceeded {slow_threshold_ms} ms.",
                        "Inspect the command output tail in the local trace JSON and isolate the slow step.",
                    )
                )

    findings.extend(analyze_app_spans(trace.get("app_span_signals") or []))
    findings.sort(key=lambda f: ({"high": 0, "medium": 1, "low": 2}.get(f.severity, 3), f.code, f.span))
    return {
        "schema_version": "1.0",
        "session_id": session.get("id"),
        "slow_threshold_ms": slow_threshold_ms,
        "finding_count": len(findings),
        "summary": {
            severity: sum(1 for f in findings if f.severity == severity)
            for severity in ("high", "medium", "low")
        },
        "findings": [asdict(f) for f in findings],
    }


def format_report(report: dict[str, Any]) -> str:
    """Render a bottleneck analysis report as inspectable Markdown."""
    summary = report["summary"]
    lines = [
        "# Harness Trace Bottleneck Report",
        "",
        f"Session: `{report.get('session_id')}`",
        "",
        f"Findings: {report['finding_count']} "
        f"(high: {summary['high']}, medium: {summary['medium']}, low: {summary['low']})",
        "",
    ]
    if not report["findings"]:
        lines.append("No information bottlenecks detected in this trace.")
        return "\n".join(lines) + "\n"

    lines.extend(
        [
            "| Severity | Code | Span | Reason | Fix |",
            "|---|---|---|---|---|",
        ]
    )
    for finding in report["findings"]:
        cells = [
            finding["severity"],
            finding["code"],
            f"`{finding['span']}`",
            finding["reason"],
            finding["fix"],
        ]
        lines.append("| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |")
    return "\n".join(lines) + "\n"
