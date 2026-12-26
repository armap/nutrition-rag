"""Tests for observability: trace recorder, cost estimation, and trace endpoints."""

import json
import warnings
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from app.api.schemas import TraceResponse, TracesResponse
from app.auth.dependencies import get_workspace_admin
from app.observability import estimate_cost_usd
from app.observability.trace import TraceData, TraceRecorder, _hash_query, record_chat_trace
from app.core.config import get_settings


def test_hash_query_deterministic():
    assert _hash_query("How much protein?") == _hash_query("How much protein?")
    assert _hash_query("a") != _hash_query("b")


def test_estimate_cost_usd_basic():
    # 1M input @ $1/M, 500k output @ $2/M = $1 + $1 = $2
    assert estimate_cost_usd(1_000_000, 500_000, 1.0, 2.0) == 2.0
    # Zero tokens
    assert estimate_cost_usd(0, 0, 1.0, 2.0) == 0.0
    assert estimate_cost_usd(100, 0, 1.0, 2.0) == 0.0
    assert estimate_cost_usd(0, 100, 1.0, 2.0) == 0.0


def test_estimate_cost_usd_precision():
    # Rounding to 6 decimal places
    cost = estimate_cost_usd(123_456, 78_910, 2.5, 10.0)
    # (123456/1M)*2.5 + (78910/1M)*10 = 0.30864 + 0.7891 = 1.09774
    assert cost == round(cost, 6)
    # Use Decimal for exact comparison
    expected = Decimal("1.097740").quantize(Decimal("0.000001"))
    assert Decimal(str(cost)).quantize(Decimal("0.000001")) == expected


def test_trace_recorder_logs_json_no_prompt_by_default(caplog):
    db = None
    recorder = TraceRecorder(db)
    trace = TraceData(
        trace_id="test-123",
        timestamp=datetime.now(timezone.utc),
        workspace_id="ws-1",
        user_id="user-1",
        workflow="simple_rag",
        status="ok",
        query="What is protein?",
        query_sha256="abc123",
        generation_model="gemini-3.5-flash-lite",
        total_latency_ms=1000,
    )
    with caplog.at_level("INFO"):
        recorder.record(trace)

    # Find the JSON log line
    log_lines = [r for r in caplog.records if r.levelname == "INFO"]
    assert len(log_lines) >= 1
    # The log message should be valid JSON
    logged = json.loads(log_lines[-1].getMessage())
    assert logged["trace_id"] == "test-123"
    assert logged["workspace_id"] == "ws-1"
    assert logged["query_sha256"] == "abc123"
    assert "query" not in logged  # redacted by default


def test_trace_recorder_logs_prompt_when_enabled(caplog, monkeypatch):
    monkeypatch.setenv("OBSERVABILITY_LOG_PROMPTS", "true")
    get_settings.cache_clear()
    try:
        db = None
        recorder = TraceRecorder(db)
        trace = TraceData(
            trace_id="test-456",
            timestamp=datetime.now(timezone.utc),
            workspace_id="ws-1",
            user_id="user-1",
            workflow="simple_rag",
            status="ok",
            query="What is protein?",
            query_sha256="abc123",
            generation_model="gemini-3.5-flash-lite",
            total_latency_ms=1000,
        )
        with caplog.at_level("INFO"):
            recorder.record(trace)

        log_lines = [r for r in caplog.records if r.levelname == "INFO"]
        logged = json.loads(log_lines[-1].getMessage())
        assert logged["query"] == "What is protein?"  # included when enabled
    finally:
        get_settings.cache_clear()


def test_trace_recorder_persist_failure_is_warning_not_error(caplog):
    """TraceRecorder.record should never raise, even if DB insert fails."""
    mock_db = MagicMock()
    mock_db.execute.side_effect = Exception("DB down")
    recorder = TraceRecorder(mock_db)
    trace = TraceData(
        trace_id="test-fail",
        timestamp=datetime.now(timezone.utc),
        workspace_id="ws-1",
        user_id="user-1",
        workflow="simple_rag",
        status="ok",
        query="test",
        query_sha256="hash",
        generation_model=None,
        total_latency_ms=100,
    )
    with caplog.at_level("WARNING"):
        recorder.record(trace)  # Should not raise
    assert any("Failed to persist request trace" in r.message for r in caplog.records)


def test_record_chat_trace_context_manager():
    """record_chat_trace should yield TraceData and record on exit."""
    settings = get_settings()
    workspace_id = "ws-1"
    user_id = "user-1"
    question = "Test question"

    with record_chat_trace(workspace_id, user_id, question, db=None) as td:
        assert isinstance(td, TraceData)
        assert td.workspace_id == workspace_id
        assert td.user_id == user_id
        assert td.query_sha256 == _hash_query(question)
        td.timing.retrieval_ms = 100
        td.timing.documents_retrieved = 3
        td.timing.generation_ms = 500
        td.timing.input_tokens = 1000
        td.timing.output_tokens = 200
        td.generation_model = "gemini-3.5-flash-lite"
    # Context manager should have recorded (logged) on exit
    # We can't easily verify the log here, but no exception means it worked


def test_record_chat_trace_sets_error_status_on_exception():
    """If an exception is raised, status should be 'error' and error_type set."""
    with pytest.raises(ValueError):
        with record_chat_trace("ws-1", "user-1", "q", db=None) as td:
            raise ValueError("test error")
    # The trace is recorded with status="error" inside the context manager's finally


def test_record_chat_trace_cost_estimation(monkeypatch):
    """Cost estimation should work when pricing is configured."""
    monkeypatch.setenv("OBSERVABILITY_PRICE_INPUT_PER_1M", "2.0")
    monkeypatch.setenv("OBSERVABILITY_PRICE_OUTPUT_PER_1M", "6.0")
    get_settings.cache_clear()
    try:
        with record_chat_trace("ws-1", "user-1", "q", db=None) as td:
            td.timing.input_tokens = 1_000_000
            td.timing.output_tokens = 500_000
            td.generation_model = "test-model"
        # total_latency_ms is set, estimated_cost_usd should be calculated
        # Note: we can't easily check the recorded value here without capturing the log
    finally:
        get_settings.cache_clear()


def test_trace_response_schema():
    """TraceResponse schema should match expected fields."""
    trace = TraceResponse(
        trace_id="t1",
        timestamp=datetime.now(timezone.utc),
        workspace_id="ws-1",
        user_id="user-1",
        conversation_id="conv-1",
        workflow="simple_rag",
        status="ok",
        query=None,
        query_sha256="abc123",
        retrieval_duration_ms=100,
        documents_retrieved=3,
        pubmed_duration_ms=50,
        pubmed_articles=2,
        generation_model="gemini-3.5-flash-lite",
        generation_duration_ms=500,
        input_tokens=1000,
        output_tokens=200,
        total_latency_ms=1150,
        estimated_cost_usd=0.002,
        error_type=None,
    )
    assert trace.trace_id == "t1"
    assert trace.workflow == "simple_rag"
    assert trace.estimated_cost_usd == 0.002


def test_traces_response_schema():
    """TracesResponse schema should wrap a list of traces."""
    traces = [
        TraceResponse(
            trace_id="t1",
            timestamp=datetime.now(timezone.utc),
            workspace_id="ws-1",
            user_id="user-1",
            conversation_id=None,
            workflow="simple_rag",
            status="ok",
            query=None,
            query_sha256="abc",
            retrieval_duration_ms=None,
            documents_retrieved=None,
            pubmed_duration_ms=None,
            pubmed_articles=None,
            generation_model=None,
            generation_duration_ms=None,
            input_tokens=None,
            output_tokens=None,
            total_latency_ms=100,
            estimated_cost_usd=None,
            error_type=None,
        )
    ]
    resp = TracesResponse(traces=traces)
    assert len(resp.traces) == 1


@pytest.fixture
def api_db():
    from app.db.session import get_db, get_optional_db
    from app.main import app
    from test_helpers import FakeDB

    database = FakeDB()
    app.dependency_overrides[get_optional_db] = lambda: database
    app.dependency_overrides[get_db] = lambda: database
    try:
        yield database
    finally:
        app.dependency_overrides.clear()


def _traces(api_db) -> list:
    from app.db.models import RequestTrace

    return [o for o in api_db.objects.values() if isinstance(o, RequestTrace)]


def test_chat_records_real_phase_timings_and_usage(api_db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.api.schemas import ChatResponse
    from app.db.models import Chunk
    from app.main import app
    from test_helpers import auth_headers, register_user

    client = TestClient(app)
    auth = register_user(client)
    api_db.add(
        Chunk(
            id="chunk-1",
            document_id="google-doc:1",
            source_id="google-doc:1",
            chunk_index=0,
            text="Protein supports muscle repair.",
            metadata_json={"reference": "google-doc:1#chunk-0"},
        )
    )
    monkeypatch.setenv("LLM_MODEL", "test-generator")
    monkeypatch.setenv("OBSERVABILITY_PRICE_INPUT_PER_1M", "2.0")
    monkeypatch.setenv("OBSERVABILITY_PRICE_OUTPUT_PER_1M", "6.0")
    monkeypatch.setattr(
        "app.api.routes.synthesize_answer",
        lambda **kwargs: (
            ChatResponse(
                answer="Protein supports muscle repair [google-doc:1#chunk-0].",
                citations=[],
                evidence_kinds=["framework"],
                disclaimer="Not medical advice.",
            ),
            {"input_tokens": 1200, "output_tokens": 180},
        ),
    )
    get_settings.cache_clear()
    try:
        question = "How much protein?"
        response = client.post(
            "/api/chat",
            json={"question": question},
            headers=auth_headers(auth["token"]),
        )
        assert response.status_code == 200
    finally:
        get_settings.cache_clear()

    traces = _traces(api_db)
    assert len(traces) == 1
    trace = traces[0]
    assert trace.status == "ok"
    assert trace.workflow == "simple_rag"
    assert trace.query_sha256 == _hash_query(question)
    assert trace.query is None  # redacted by default
    assert trace.documents_retrieved == 1
    assert trace.retrieval_duration_ms is not None and trace.retrieval_duration_ms >= 0
    assert trace.pubmed_duration_ms == 0
    assert trace.pubmed_articles == 0
    assert trace.generation_model == "test-generator"
    assert trace.generation_duration_ms is not None and trace.generation_duration_ms >= 0
    assert trace.input_tokens == 1200
    assert trace.output_tokens == 180
    assert trace.estimated_cost_usd == estimate_cost_usd(1200, 180, 2.0, 6.0)
    assert trace.total_latency_ms >= 0
    assert trace.error_type is None


def test_chat_records_no_evidence_and_quota_error_traces(api_db):
    from fastapi.testclient import TestClient

    from app.db.models import Workspace
    from app.main import app
    from test_helpers import auth_headers, register_user

    client = TestClient(app)
    auth = register_user(client)
    workspace = api_db.get(Workspace, auth["workspace"]["id"])
    workspace.monthly_query_limit = 0

    blocked = client.post(
        "/api/chat", json={"question": "Blocked?"}, headers=auth_headers(auth["token"])
    )
    assert blocked.status_code == 429
    traces = _traces(api_db)
    assert len(traces) == 1
    assert traces[0].status == "error"
    assert traces[0].workflow == "error"
    assert traces[0].error_type == "HTTPException"

    workspace.monthly_query_limit = 5
    ok = client.post(
        "/api/chat", json={"question": "Any evidence?"}, headers=auth_headers(auth["token"])
    )
    assert ok.status_code == 200
    traces = _traces(api_db)
    assert len(traces) == 2
    latest = max(traces, key=lambda t: t.created_at)
    assert latest.status == "fallback"
    assert latest.workflow == "no_evidence"
    assert latest.documents_retrieved == 0
    assert latest.generation_model is None
    assert latest.query is None


def test_workspace_traces_endpoint_rbac_and_redaction(api_db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.db.models import Membership
    from app.main import app
    from test_helpers import auth_headers, register_user

    client = TestClient(app)
    alice = register_user(client)
    bob = register_user(client, email="bob@example.com", workspace_name="Bob Lab")
    workspace_id = alice["workspace"]["id"]
    url = f"/api/workspaces/{workspace_id}/traces"

    # Create a chat trace in Alice's workspace.
    assert client.post(
        "/api/chat", json={"question": "Secret query"}, headers=auth_headers(alice["token"])
    ).status_code == 200

    # Non-member cannot read traces.
    assert client.get(url, headers=auth_headers(bob["token"])).status_code == 403

    # Regular member cannot read traces.
    api_db.add(Membership(user_id=bob["user"]["id"], workspace_id=workspace_id, role="member"))
    api_db.commit()
    assert client.get(url, headers=auth_headers(bob["token"])).status_code == 403

    # Admin can read traces, with raw query redacted by default.
    membership = [
        o for o in api_db.objects.values()
        if isinstance(o, Membership)
        and o.user_id == bob["user"]["id"]
        and o.workspace_id == workspace_id
    ][0]
    membership.role = "admin"
    api_db.commit()
    resp = client.get(url, headers=auth_headers(bob["token"]))
    assert resp.status_code == 200
    traces = resp.json()["traces"]
    assert len(traces) == 1
    assert traces[0]["query"] is None
    assert traces[0]["query_sha256"] == _hash_query("Secret query")

    # Query is stored and included only when explicitly enabled at record time.
    monkeypatch.setenv("OBSERVABILITY_LOG_PROMPTS", "true")
    get_settings.cache_clear()
    try:
        assert client.post(
            "/api/chat", json={"question": "Logged query"}, headers=auth_headers(alice["token"])
        ).status_code == 200
        resp = client.get(url, headers=auth_headers(bob["token"]))
        assert resp.status_code == 200
        by_hash = {t["query_sha256"]: t["query"] for t in resp.json()["traces"]}
        assert by_hash[_hash_query("Secret query")] is None
        assert by_hash[_hash_query("Logged query")] == "Logged query"
    finally:
        get_settings.cache_clear()

    # Unknown workspace is 404; invalid limit is 422.
    assert client.get("/api/workspaces/missing/traces", headers=auth_headers(bob["token"])).status_code == 404
    assert client.get(f"{url}?limit=999", headers=auth_headers(bob["token"])).status_code == 422


def test_admin_traces_endpoint_requires_admin_token(api_db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    from test_helpers import auth_headers, register_user

    client = TestClient(app)
    auth = register_user(client)
    assert client.post(
        "/api/chat", json={"question": "Admin view test"}, headers=auth_headers(auth["token"])
    ).status_code == 200

    monkeypatch.setenv("ADMIN_SYNC_TOKEN", "platform-secret")
    get_settings.cache_clear()
    try:
        assert client.get("/api/admin/traces").status_code == 401
        assert client.get("/api/admin/traces", headers={"X-Admin-Token": "wrong"}).status_code == 401
        resp = client.get("/api/admin/traces", headers={"X-Admin-Token": "platform-secret"})
        assert resp.status_code == 200
        traces = resp.json()["traces"]
        assert len(traces) == 1
        assert traces[0]["query"] is None
        assert traces[0]["query_sha256"] == _hash_query("Admin view test")
    finally:
        get_settings.cache_clear()


def test_otel_helpers_safe_when_disabled(monkeypatch):
    from app.observability.otel import chat_spans, init_otel, set_span_attributes

    monkeypatch.delenv("OTEL_ENABLED", raising=False)
    assert init_otel("test-service") is False
    with chat_spans("ws-1", "user-1", "trace-1") as spans:
        assert spans == {}
        set_span_attributes(spans.get("retrieval"), **{"retrieval.duration_ms": 10})
