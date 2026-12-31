"""Run verification steps inside a traced harness session."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from harness.artifacts import Artifact, CONTRACT, RUBRIC, load_artifact
from harness.bottlenecks import DEFAULT_SLOW_MS, analyze_trace, format_report
from harness.trace import HarnessTrace, redact

DEFAULT_CONTRACT = "docs/harness/sprint-contract.md"
DEFAULT_RUBRIC = "docs/harness/evaluator-rubric.md"
DEFAULT_STEPS: list[tuple[str, str]] = [
    ("test", "make test"),
    ("typecheck", "make typecheck"),
    ("lint", "make lint"),
    ("build", "make build"),
]


@dataclass(frozen=True)
class VerificationResult:
    step: str
    command: str
    exit_code: int
    duration_ms: int
    error_type: str | None
    stdout_tail: str
    stderr_tail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "command": self.command,
            "exit_code": self.exit_code,
            "duration_ms": self.duration_ms,
            "error_type": self.error_type,
            "stdout_tail": self.stdout_tail,
            "stderr_tail": self.stderr_tail,
        }


def _verification_env() -> dict[str, str]:
    """Build an isolated child environment without harness OTel configuration.

    CI exports OTEL_* variables so the harness emits session/task/verification
    spans. Verification commands (e.g. ``make test``) must not inherit them:
    they would attach app/test spans to the harness service/collector and make
    deterministic tests depend on the caller's telemetry configuration.
    """
    return {key: value for key, value in os.environ.items() if not key.startswith("OTEL_")}


def run_command(
    step: str,
    command: str,
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: int = 900,
) -> VerificationResult:
    """Execute a verification command, capturing deterministic signal only."""
    import time

    child_env = _verification_env() if env is None else env
    started = time.time()
    try:
        proc = subprocess.run(
            shlex.split(command),
            cwd=cwd,
            env=child_env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return VerificationResult(
            step=step,
            command=command,
            exit_code=proc.returncode,
            duration_ms=max(0, int((time.time() - started) * 1000)),
            error_type=None if proc.returncode == 0 else "CommandFailed",
            stdout_tail=redact(proc.stdout),
            stderr_tail=redact(proc.stderr),
        )
    except subprocess.TimeoutExpired as exc:
        return VerificationResult(
            step=step,
            command=command,
            exit_code=124,
            duration_ms=max(0, int((time.time() - started) * 1000)),
            error_type="TimeoutExpired",
            stdout_tail=redact(exc.stdout or ""),
            stderr_tail=redact(exc.stderr or ""),
        )
    except OSError as exc:
        return VerificationResult(
            step=step,
            command=command,
            exit_code=127,
            duration_ms=max(0, int((time.time() - started) * 1000)),
            error_type=type(exc).__name__,
            stdout_tail="",
            stderr_tail=redact(str(exc)),
        )


def _load_app_signals(path: str | Path | None) -> list[dict[str, Any]]:
    if not path:
        return []
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("app_span_signals") or data.get("spans") or []
    raise ValueError("App trace must be a list of spans or an object with 'spans'")


def run_session(
    *,
    session_id: str,
    task_name: str,
    contract_path: str | Path | None = DEFAULT_CONTRACT,
    rubric_path: str | Path | None = DEFAULT_RUBRIC,
    steps: list[tuple[str, str]] | None = None,
    out: str | Path,
    report_out: str | Path | None = None,
    app_trace: str | Path | None = None,
    grades: dict[str, str] | None = None,
    rubric_evidence: dict[str, str] | None = None,
    slow_threshold_ms: int = DEFAULT_SLOW_MS,
    exporter: Any = None,
    runner: Callable[..., VerificationResult] = run_command,
    cwd: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any], int]:
    """Run steps under a session trace, persist JSON + bottleneck report, return exit code."""
    contract: Artifact | None = (
        load_artifact(contract_path, CONTRACT) if contract_path and Path(contract_path).exists() else None
    )
    rubric: Artifact | None = (
        load_artifact(rubric_path, RUBRIC) if rubric_path and Path(rubric_path).exists() else None
    )
    trace = HarnessTrace(session_id, contract=contract, rubric=rubric, exporter=exporter)
    exit_code = 0
    with trace as harness_trace:
        harness_trace.record["app_span_signals"] = _load_app_signals(app_trace)
        try:
            with harness_trace.task(task_name) as task:
                evidence: list[str] = []
                for step, command in steps if steps is not None else DEFAULT_STEPS:
                    with harness_trace.verification(task, step, command) as entry:
                        result = runner(step, command, cwd=cwd)
                        evidence.append(f"{step}={result.exit_code} ({result.duration_ms}ms)")
                        harness_trace.record_verification_result(
                            entry,
                            exit_code=result.exit_code,
                            error_type=result.error_type,
                            duration_ms=result.duration_ms,
                            stdout_tail=result.stdout_tail,
                            stderr_tail=result.stderr_tail,
                        )
                    if result.exit_code != 0:
                        exit_code = result.exit_code
                        raise RuntimeError(f"verification '{step}' failed with exit code {result.exit_code}")

                scores = dict(grades or {})
                scores.setdefault("Code correctness", "A" if exit_code == 0 else "D")
                evaluator_evidence = dict(rubric_evidence or {})
                evaluator_evidence.setdefault("verification_evidence", "; ".join(evidence))
                harness_trace.set_rubric_scores(task, scores, **evaluator_evidence)
        except RuntimeError as exc:
            if "failed with exit code" not in str(exc):
                raise

    trace.save(out)
    report = analyze_trace(trace.record, slow_threshold_ms=slow_threshold_ms)
    report_md = format_report(report)
    if report_out is not None:
        report_path = Path(report_out)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report_md, encoding="utf-8")
    return trace.record, report, exit_code


def e2e_steps() -> list[tuple[str, str]]:
    return [("e2e", f"{sys.executable} scripts/e2e_smoke.py")]
