"""Harness-level OpenTelemetry session/task/verification tracing.

Creates one session trace (``harness.session``), a span per task
(``harness.task``), and a sub-span per verification step
(``harness.verification``), annotated with standard semantic conventions
(``service.name``, ``vcs.*``, ``code.*``, ``error.type``) plus sprint contract
and evaluator rubric digests. A local JSON trace is always written so the
harness stays observable even when OTLP export is disabled.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator

from harness.artifacts import Artifact, CONTRACT, RUBRIC
from app.observability.otel import (
    force_flush,
    init_otel,
    is_active,
    set_span_attributes,
    span_context_ids,
)

HARNESS_SERVICE = "nutrition-rag-harness"
_REPO_ROOT = Path(__file__).resolve().parent.parent
_SECRET_PATTERN = re.compile(
    r"(?i)((?:authorization\s*[:=]\s*)?bearer\s+\S+"
    r"|(?:token|api[_-]?key|secret|password|credentials)\s*[:=]\s*\S+)"
)


def init_harness_otel(*, exporter: Any = None) -> bool:
    """Initialize OTel for the harness process with a harness-specific service.name."""
    # Do not write OTEL_SERVICE_NAME into os.environ: harness telemetry settings
    # would otherwise leak into verification subprocesses spawned by run_command.
    return init_otel(None, os.environ.get("OTEL_SERVICE_NAME") or HARNESS_SERVICE, exporter=exporter)


def current_service_name() -> str:
    """Return the active OTel resource service.name, or the harness default."""
    if is_active():
        try:
            from opentelemetry import trace

            resource = getattr(trace.get_tracer_provider(), "resource", None)
            name = (resource.attributes or {}).get("service.name") if resource else None
            if name:
                return str(name)
        except Exception:
            pass
    return os.environ.get("OTEL_SERVICE_NAME", HARNESS_SERVICE)


def redact(text: str, *, limit: int = 1000) -> str:
    """Trim and redact credential-like tokens from locally stored command output."""
    clean = _SECRET_PATTERN.sub("[redacted]", text)
    return clean[-limit:] if len(clean) > limit else clean


def collect_vcs(cwd: Path = _REPO_ROOT) -> dict[str, Any]:
    """Collect safe VCS metadata (branch, revision, clean flag) for span annotation."""

    def git(*args: str) -> str | None:
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        return result.stdout.strip() if result.returncode == 0 else None

    revision = git("rev-parse", "HEAD")
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    # GitHub Actions checks out a detached HEAD on pull_request events.
    if branch == "HEAD":
        branch = os.getenv("GITHUB_HEAD_REF") or os.getenv("GITHUB_REF_NAME") or branch
    status = git("status", "--porcelain")
    return {
        "revision": revision,
        "branch": branch,
        "clean": None if status is None else (status == ""),
    }


def _now() -> tuple[str, float]:
    stamp = datetime.now(timezone.utc)
    return stamp.isoformat().replace("+00:00", "Z"), stamp.timestamp()


def _duration_ms(started: float) -> int:
    return max(0, int((time.time() - started) * 1000))


class HarnessTrace:
    """Context manager for a single coding-agent session trace."""

    def __init__(
        self,
        session_id: str,
        *,
        contract: Artifact | None = None,
        rubric: Artifact | None = None,
        vcs: dict[str, Any] | None = None,
        exporter: Any = None,
    ) -> None:
        self.session_id = session_id or uuid.uuid4().hex
        self.contract = contract
        self.rubric = rubric
        self.vcs = vcs if vcs is not None else collect_vcs()
        self._exporter = exporter
        init_harness_otel(exporter=exporter)
        self.service_name = current_service_name()
        self.record: dict[str, Any] = {
            "schema_version": "1.0",
            "service_name": self.service_name,
            "session": {"id": self.session_id},
            "vcs": self.vcs,
            "artifacts": {},
            "tasks": [],
            "app_span_signals": [],
            "otel_enabled": is_active(),
        }
        self._session_cm: Any = None
        self._session_span: Any = None
        self._started = 0.0
        self._closed = False

    def __enter__(self) -> HarnessTrace:
        from app.observability.otel import phase_span

        self._started = time.time()
        started_at, _ = _now()
        self.record["session"]["started_at"] = started_at
        for key, artifact in ((CONTRACT, self.contract), (RUBRIC, self.rubric)):
            if artifact is not None:
                self.record["artifacts"][key] = artifact.to_dict()

        attrs: dict[str, Any] = {
            "service.name": self.service_name,
            "harness.session.id": self.session_id,
            "code.namespace": "harness",
        }
        if self.vcs.get("revision"):
            attrs["vcs.revision"] = self.vcs["revision"]
        if self.vcs.get("branch"):
            attrs["vcs.ref.head.name"] = self.vcs["branch"]
        if self.vcs.get("clean") is not None:
            attrs["vcs.status.clean"] = self.vcs["clean"]
        if self.contract:
            attrs.update(self.contract.span_attributes())
        if self.rubric:
            attrs.update(self.rubric.span_attributes())

        self._session_cm = phase_span("harness.session", **attrs)
        self._session_span = self._session_cm.__enter__()
        trace_id, span_id = span_context_ids()
        self.record["session"]["otel_trace_id"] = trace_id
        self.record["session"]["otel_span_id"] = span_id
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._session_cm is not None:
            self._session_cm.__exit__(exc_type, exc, tb)
        ended_at, _ = _now()
        self.record["session"].update(
            {
                "ended_at": ended_at,
                "duration_ms": _duration_ms(self._started),
                "status": "error" if exc_type else "ok",
                "error_type": exc_type.__name__ if exc_type else None,
            }
        )
        self._closed = True

    @contextmanager
    def task(self, name: str, **attrs: Any) -> Generator[dict[str, Any], None, None]:
        """Record a task span nested under this session trace."""
        from app.observability.otel import phase_span

        started_at = _now()[0]
        started = time.time()
        task_attrs: dict[str, Any] = {
            "harness.task.name": name,
            "code.namespace": "harness.task",
        }
        if self.contract:
            task_attrs.update(self.contract.span_attributes())
        if self.rubric:
            task_attrs.update(self.rubric.span_attributes())
        task_attrs.update(attrs)
        entry: dict[str, Any] = {"name": name, "started_at": started_at, "verifications": []}
        self.record["tasks"].append(entry)

        with phase_span("harness.task", **task_attrs):
            trace_id, span_id = span_context_ids()
            entry["otel_trace_id"] = trace_id
            entry["otel_span_id"] = span_id
            try:
                yield entry
            except Exception as exc:
                entry["status"] = "error"
                entry["error_type"] = type(exc).__name__
                raise
            else:
                entry["status"] = "ok"
                entry["error_type"] = None
            finally:
                entry["ended_at"] = _now()[0]
                entry["duration_ms"] = _duration_ms(started)

    @contextmanager
    def verification(
        self,
        task: dict[str, Any],
        step: str,
        command: str,
        *,
        exit_code: int | None = None,
        error_type: str | None = None,
        **attrs: Any,
    ) -> Generator[dict[str, Any], None, None]:
        """Record a verification sub-span nested under the active task span."""
        from app.observability.otel import phase_span

        started_at = _now()[0]
        started = time.time()
        step_attrs: dict[str, Any] = {
            "harness.verification.step": step,
            "harness.verification.command": command,
            "code.namespace": "harness.verification",
            "code.function": step,
        }
        if exit_code is not None:
            step_attrs["harness.verification.exit_code"] = exit_code
        if error_type is not None:
            step_attrs["error.type"] = error_type
        step_attrs.update(attrs)
        entry: dict[str, Any] = {
            "step": step,
            "command": command,
            "started_at": started_at,
            "exit_code": exit_code,
            "error_type": error_type,
        }
        task.setdefault("verifications", []).append(entry)

        with phase_span("harness.verification", **step_attrs):
            trace_id, span_id = span_context_ids()
            entry["otel_trace_id"] = trace_id
            entry["otel_span_id"] = span_id
            if error_type is not None or (exit_code is not None and exit_code != 0):
                from opentelemetry import trace
                from opentelemetry.trace import Status, StatusCode

                trace.get_current_span().set_status(
                    Status(StatusCode.ERROR, error_type or "CommandFailed")
                )
            try:
                yield entry
            except Exception as exc:
                entry["error_type"] = type(exc).__name__
                raise
            finally:
                entry["ended_at"] = _now()[0]
                entry["duration_ms"] = _duration_ms(started)

    def record_verification_result(
        self,
        entry: dict[str, Any],
        *,
        exit_code: int,
        error_type: str | None = None,
        duration_ms: int | None = None,
        stdout_tail: str = "",
        stderr_tail: str = "",
    ) -> None:
        """Annotate the active verification span and local record with command results."""
        entry.update(
            {
                "exit_code": exit_code,
                "error_type": error_type,
                "stdout_tail": stdout_tail,
                "stderr_tail": stderr_tail,
            }
        )
        if duration_ms is not None:
            entry["duration_ms"] = duration_ms
        if not is_active():
            return
        from opentelemetry import trace
        from opentelemetry.trace import Status, StatusCode

        from app.observability.otel import set_span_attributes

        span = trace.get_current_span()
        set_span_attributes(
            span,
            **{
                "harness.verification.exit_code": exit_code,
                "error.type": error_type,
            },
        )
        if error_type is not None or exit_code != 0:
            span.set_status(Status(StatusCode.ERROR, error_type or "CommandFailed"))

    def set_rubric_scores(self, task: dict[str, Any], scores: dict[str, str], **evidence: str) -> None:
        """Attach evidence-based rubric grades to the active span and local record."""
        task["rubric_scores"] = scores
        task["rubric_evidence"] = evidence
        if not is_active():
            return
        from opentelemetry import trace

        from app.observability.otel import set_span_attributes

        attrs: dict[str, str] = {
            f"harness.evaluator.grade.{dimension}": grade for dimension, grade in scores.items()
        }
        attrs.update({f"harness.evaluator.evidence.{k}": redact(v, limit=200) for k, v in evidence.items()})
        set_span_attributes(trace.get_current_span(), **attrs)

    def save(self, path: str | Path) -> Path:
        """Flush exported spans and write the local trace JSON (creating parent directories)."""
        import json

        if not self._closed:
            raise RuntimeError("HarnessTrace must be closed before saving")
        force_flush()
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(self.record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return out
