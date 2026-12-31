import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from harness.artifacts import CONTRACT, RUBRIC, load_artifact
from harness.bottlenecks import analyze_app_spans, analyze_trace, format_report
from harness.trace import HARNESS_SERVICE, HarnessTrace, redact
from harness.verify import run_command, run_session

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CMD = shlex.quote(sys.executable)
PASS = f"{PYTHON_CMD} -c \"print('ok')\""
FAIL = f"{PYTHON_CMD} -c \"import sys; sys.exit(3)\""


@pytest.fixture
def otel_exporter(monkeypatch):
    """Deterministic in-memory OTel exporter with global provider restored on teardown."""
    from opentelemetry import trace
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from opentelemetry.util._once import Once

    import app.observability.otel as otel_module

    original_provider = trace._TRACER_PROVIDER
    original_once = trace._TRACER_PROVIDER_SET_ONCE
    exporter = InMemorySpanExporter()
    monkeypatch.setenv("OTEL_ENABLED", "true")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")
    monkeypatch.setattr(trace, "_TRACER_PROVIDER", None, raising=False)
    monkeypatch.setattr(trace, "_TRACER_PROVIDER_SET_ONCE", Once(), raising=False)
    monkeypatch.setattr(otel_module, "_otel_initialized", False)
    monkeypatch.setattr(otel_module, "_otel_instrumentor", None)
    assert otel_module.init_otel(None, "test-harness", exporter=exporter) is True
    try:
        yield exporter
    finally:
        monkeypatch.setattr(trace, "_TRACER_PROVIDER", original_provider, raising=False)
        monkeypatch.setattr(trace, "_TRACER_PROVIDER_SET_ONCE", original_once, raising=False)
        monkeypatch.setattr(otel_module, "_otel_initialized", False)
        monkeypatch.setattr(otel_module, "_otel_instrumentor", None)


def test_contract_and_rubric_artifacts_parse_and_hash():
    contract = load_artifact(REPO_ROOT / "docs/harness/sprint-contract.md", CONTRACT)
    rubric = load_artifact(REPO_ROOT / "docs/harness/evaluator-rubric.md", RUBRIC)

    assert contract.id == contract.sha256[:12]
    assert len(contract.sha256) == 64
    assert contract.data["scope"]
    assert contract.data["verification_standards"]
    assert contract.data["exclusions"]
    assert contract.span_attributes()["harness.artifact.contract.sha256"] == contract.sha256

    assert rubric.data["grades"] == ["A", "B", "C", "D"]
    assert len(rubric.data["dimensions"]) == 4
    assert rubric.data["dimensions"][0]["dimension"] == "Code correctness"
    assert rubric.data["dimensions"][0]["grades"]["A"]
    assert rubric.span_attributes()["harness.artifact.rubric.id"] == rubric.id


def test_harness_emits_nested_otel_spans_correlated_with_local_json(otel_exporter, tmp_path):
    from opentelemetry.trace import StatusCode, format_trace_id

    out = tmp_path / "trace.json"
    report_out = tmp_path / "report.md"
    grades = {
        "Architecture compliance": "A",
        "Test coverage": "A",
        "Process observability": "A",
    }
    record, report, exit_code = run_session(
        session_id="session-1",
        task_name="Implement observability",
        contract_path=REPO_ROOT / "docs/harness/sprint-contract.md",
        rubric_path=REPO_ROOT / "docs/harness/evaluator-rubric.md",
        steps=[("test", PASS), ("build", PASS)],
        out=out,
        report_out=report_out,
        grades=grades,
        cwd=REPO_ROOT,
        exporter=otel_exporter,
    )

    assert exit_code == 0
    assert report["finding_count"] == 0
    assert json.loads(out.read_text()) == record
    assert "No information bottlenecks" in report_out.read_text()

    spans = {span.name: span for span in otel_exporter.get_finished_spans()}
    assert set(spans) == {"harness.session", "harness.task", "harness.verification"}
    verifications = [s for s in otel_exporter.get_finished_spans() if s.name == "harness.verification"]
    assert len(verifications) == 2
    assert {s.attributes["harness.verification.step"] for s in verifications} == {"test", "build"}
    assert all(s.parent.span_id == spans["harness.task"].context.span_id for s in verifications)
    assert spans["harness.task"].parent.span_id == spans["harness.session"].context.span_id
    assert spans["harness.session"].parent is None
    assert spans["harness.session"].attributes["service.name"] == "test-harness"
    assert spans["harness.session"].attributes["vcs.revision"]
    assert spans["harness.session"].attributes["vcs.ref.head.name"]
    assert spans["harness.session"].attributes["harness.artifact.contract.id"] == record["artifacts"]["contract"]["id"]
    assert spans["harness.session"].attributes["harness.artifact.rubric.sha256"] == record["artifacts"]["rubric"]["sha256"]
    assert spans["harness.verification"].attributes["code.function"] in {"test", "build"}
    assert spans["harness.task"].attributes["harness.evaluator.grade.Code correctness"] == "A"
    assert spans["harness.task"].status.status_code != StatusCode.ERROR
    assert format_trace_id(spans["harness.session"].context.trace_id) == record["session"]["otel_trace_id"]
    assert record["session"]["otel_span_id"]
    assert all(v["exit_code"] == 0 and v["duration_ms"] > 0 for v in record["tasks"][0]["verifications"])
    assert all(
        s.attributes["harness.verification.exit_code"] == 0 for s in verifications
    )


def test_failed_verification_records_error_type_and_does_not_swallow(otel_exporter, tmp_path):
    from opentelemetry.trace import StatusCode

    out = tmp_path / "failed.json"
    record, report, exit_code = run_session(
        session_id="session-fail",
        task_name="Failing task",
        contract_path=None,
        rubric_path=None,
        steps=[("test", PASS), ("build", FAIL)],
        out=out,
        report_out=tmp_path / "failed-report.md",
        cwd=REPO_ROOT,
        exporter=otel_exporter,
    )

    assert exit_code == 3
    assert record["tasks"][0]["status"] == "error"
    assert record["tasks"][0]["error_type"] == "RuntimeError"
    verifications = record["tasks"][0]["verifications"]
    assert [v["step"] for v in verifications] == ["test", "build"]
    assert verifications[1]["exit_code"] == 3
    assert verifications[1]["error_type"] == "CommandFailed"
    assert "verification_error_without_type" not in {f["code"] for f in report["findings"]}
    assert "missing_contract" in {f["code"] for f in report["findings"]}
    assert "missing_rubric" in {f["code"] for f in report["findings"]}

    spans = {
        s.attributes["harness.verification.step"]: s
        for s in otel_exporter.get_finished_spans()
        if s.name == "harness.verification"
    }
    assert spans["test"].status.status_code != StatusCode.ERROR
    assert spans["build"].status.status_code == StatusCode.ERROR
    assert spans["build"].attributes["error.type"] == "CommandFailed"
    assert spans["build"].attributes["harness.verification.exit_code"] == 3
    task_span = next(s for s in otel_exporter.get_finished_spans() if s.name == "harness.task")
    assert task_span.status.status_code == StatusCode.ERROR
    assert task_span.attributes["error.type"] == "RuntimeError"


def test_verification_subprocess_ignores_harness_otel_env(monkeypatch):
    """CI's harness OTEL_* env must not leak into verification commands."""
    for key, value in {
        "OTEL_ENABLED": "true",
        "OTEL_SERVICE_NAME": HARNESS_SERVICE,
        "OTEL_EXPORTER_OTLP_PROTOCOL": "http/protobuf",
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://localhost:4318",
        "OTEL_EXPORTER_OTLP_HEADERS": "Authorization=Bearer ci-secret",
        "NUTRITION_RAG_TEST_ENV": "preserved",
    }.items():
        monkeypatch.setenv(key, value)

    script = (
        "import os; "
        "assert not any(k.startswith('OTEL_') for k in os.environ), 'OTEL leaked into verification'; "
        "assert os.environ.get('NUTRITION_RAG_TEST_ENV') == 'preserved'"
    )
    result = run_command("env", f"{PYTHON_CMD} -c {shlex.quote(script)}", cwd=REPO_ROOT)
    assert result.exit_code == 0, result.stdout_tail + result.stderr_tail


def test_init_harness_otel_does_not_mutate_environment(monkeypatch):
    import harness.trace as trace_module

    monkeypatch.delenv("OTEL_SERVICE_NAME", raising=False)
    calls: list[tuple[str | None, str | None]] = []
    monkeypatch.setattr(
        trace_module,
        "init_otel",
        lambda app, service_name, *, exporter=None: calls.append((app, service_name)) or True,
    )
    assert trace_module.init_harness_otel() is True
    assert calls == [(None, HARNESS_SERVICE)]
    assert "OTEL_SERVICE_NAME" not in os.environ


def test_run_command_redacts_output_and_handles_timeout(monkeypatch):
    result = run_command(
        "secret",
        f"{PYTHON_CMD} -c \"print('AUTH_SECRET=supersecret')\"",
        cwd=REPO_ROOT,
    )
    assert result.exit_code == 0
    assert "supersecret" not in result.stdout_tail
    assert "[redacted]" in result.stdout_tail
    assert redact("Bearer abcdef123") == "[redacted]"

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="sleep", timeout=1)

    monkeypatch.setattr(subprocess, "run", timeout)
    timed_out = run_command("slow", "sleep 5", cwd=REPO_ROOT)
    assert timed_out.exit_code == 124
    assert timed_out.error_type == "TimeoutExpired"


def test_analyze_trace_flags_information_bottlenecks():
    trace = {
        "session": {"id": "s-1", "status": "ok", "duration_ms": 120_000},
        "artifacts": {},
        "tasks": [
            {
                "name": "no-verification",
                "status": "ok",
                "duration_ms": 500,
                "rubric_scores": {"Code correctness": "A"},
                "verifications": [],
            },
            {
                "name": "broken-verification",
                "status": "error",
                "duration_ms": 61_000,
                "verifications": [
                    {"step": "build", "exit_code": 2, "error_type": None, "duration_ms": 61_000}
                ],
            },
        ],
        "app_span_signals": [],
    }
    report = analyze_trace(trace, slow_threshold_ms=60_000)
    codes = {f["code"] for f in report["findings"]}
    assert {
        "missing_contract",
        "missing_rubric",
        "slow_session",
        "unverified_task",
        "slow_verification",
        "verification_error_without_type",
    } <= codes
    assert all(f["fix"] for f in report["findings"])
    md = format_report(report)
    assert "verification_error_without_type" in md
    assert "| Fix |" in md


def test_analyze_app_spans_flags_step_a_bottlenecks():
    spans = [
        {
            "name": "chat.generation",
            "attributes": {},
            "events": [{"name": "nutrition.fallback", "attributes": {}}],
        },
        {
            "name": "chat.pubmed.api",
            "attributes": {},
            "events": [{"name": "pubmed.failed", "attributes": {}}],
        },
        {"name": "public.request", "attributes": {}, "events": []},
        {"name": "chat.generation.llm", "attributes": {"gen_ai.operation.name": "chat"}, "events": []},
        {
            "name": "chat.retrieval.db",
            "attributes": {},
            "status": {"status_code": "ERROR"},
            "events": [],
        },
    ]
    codes = {f.code for f in analyze_app_spans(spans)}
    assert {
        "fallback_without_reason",
        "silent_external_failure",
        "untraced_public_chat",
        "llm_missing_model",
        "span_error_without_type",
    } <= codes

    clean = [
        {
            "name": "chat.generation",
            "attributes": {"nutrition.fallback.reason": "no_evidence"},
            "events": [{"name": "nutrition.fallback", "attributes": {"nutrition.fallback.reason": "no_evidence"}}],
        },
        {
            "name": "chat.pubmed.api",
            "attributes": {"nutrition.pubmed.error_type": "TimeoutError"},
            "events": [{"name": "pubmed.failed", "attributes": {"error.type": "TimeoutError"}}],
        },
        {"name": "public.request", "attributes": {}, "events": []},
        {"name": "public.retrieval", "attributes": {}, "events": []},
        {
            "name": "chat.generation.llm",
            "attributes": {"gen_ai.operation.name": "chat", "gen_ai.request.model": "gemini"},
            "events": [],
        },
        {
            "name": "chat.retrieval.db",
            "attributes": {"error.type": "OperationalError"},
            "status": {"status_code": "ERROR"},
            "events": [],
        },
    ]
    assert analyze_app_spans(clean) == []


def test_local_trace_works_when_otel_disabled(monkeypatch, tmp_path):
    import app.observability.otel as otel_module

    monkeypatch.delenv("OTEL_ENABLED", raising=False)
    monkeypatch.setattr(otel_module, "_otel_initialized", False)
    out = tmp_path / "local.json"
    with HarnessTrace("local-session", vcs={"revision": None, "branch": None, "clean": None}) as trace:
        with trace.task("local task") as task:
            with trace.verification(task, "unit", "pytest", exit_code=0) as entry:
                entry["stdout_tail"] = "1 passed"

    saved = trace.save(out)
    data = json.loads(saved.read_text())
    assert data["otel_enabled"] is False
    assert data["session"]["id"] == "local-session"
    assert data["session"]["otel_trace_id"] is None
    assert data["tasks"][0]["verifications"][0]["stdout_tail"] == "1 passed"


def test_cli_run_and_analyze(tmp_path):
    from harness.__main__ import main

    out = tmp_path / "cli.json"
    report_out = tmp_path / "cli.md"
    code = main(
        [
            "run",
            "--session-id",
            "cli-session",
            "--contract",
            str(REPO_ROOT / "docs/harness/sprint-contract.md"),
            "--rubric",
            str(REPO_ROOT / "docs/harness/evaluator-rubric.md"),
            "--step",
            f"unit={PASS}",
            "--grade",
            "Architecture compliance=A",
            "--grade",
            "Test coverage=A",
            "--grade",
            "Process observability=A",
            "--evidence",
            "Architecture compliance=OTel session/task/verification spans with service.name, vcs.*, error.type",
            "--out",
            str(out),
            "--report-out",
            str(report_out),
        ]
    )
    assert code == 0
    data = json.loads(out.read_text())
    assert data["session"]["id"] == "cli-session"
    assert "service.name" in data["tasks"][0]["rubric_evidence"]["Architecture compliance"]
    assert "No information bottlenecks" in report_out.read_text()
    assert main(["analyze", str(out)]) == 0


def test_harness_save_flushes_pending_spans(tmp_path, monkeypatch):
    import harness.trace as harness_trace_module

    flushed: list[bool] = []
    monkeypatch.setattr(
        harness_trace_module,
        "force_flush",
        lambda: flushed.append(True) or True,
    )
    with HarnessTrace("flush-session") as trace:
        pass
    trace.save(tmp_path / "flush.json")
    assert flushed == [True]


def test_ci_collects_harness_traces_and_render_configures_production_otlp():
    ci = (REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "run: make harness-trace" in ci
    assert "actions/upload-artifact@v4" in ci
    assert ".harness/traces/latest.json" in ci
    assert "if: always()" in ci
    assert "vars.OTEL_EXPORTER_OTLP_ENDPOINT" in ci
    assert "secrets.OTEL_EXPORTER_OTLP_HEADERS" in ci

    render = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")
    assert '- key: OTEL_ENABLED\n        value: "true"' in render
    assert "- key: OTEL_EXPORTER_OTLP_ENDPOINT\n        sync: false" in render
    assert "- key: OTEL_EXPORTER_OTLP_HEADERS\n        sync: false" in render
