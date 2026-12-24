"""Tests for the unauthenticated plain-text widget chat endpoint."""

import re

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.models import Chunk, Conversation, Message, RequestTrace, Workspace, WorkspaceUsage
from app.db.session import get_optional_db
from app.main import app
from app.retrieval import llm
from test_helpers import FakeDB, register_user

client = TestClient(app)

MESSY_LLM_ANSWER = (
    "Based on the provided evidence, **Protein** supports _muscle repair_ and _recovery_.\n"
    "## Key points\n"
    "- See https://docs.google.com/document/d/1/edit for details [google-doc:1#chunk-0]\n"
    "* A PubMed study [PMID:123](https://pubmed.ncbi.nlm.nih.gov/123/) found a link.\n"
    "| Claim | Source |\n| --- | --- |\n| Protein | Framework |\n"
    "`omega_3` and #tags are also mentioned.\n\n"
    "References:\n- Smith A. Protein study. 2024.\n"
    "This is not medical advice. Consult a qualified health professional for personal guidance."
)


@pytest.fixture
def db():
    database = FakeDB()
    app.dependency_overrides[get_optional_db] = lambda: database
    try:
        yield database
    finally:
        app.dependency_overrides.clear()


def _add_chunk(db, text="Protein supports muscle repair."):
    db.add(
        Chunk(
            id="chunk-1",
            document_id="google-doc:1",
            source_id="google-doc:1",
            chunk_index=0,
            text=text,
            metadata_json={
                "title": "Owner Nutrition Framework",
                "url": "https://docs.google.com/document/d/1/edit",
                "reference": "google-doc:1#chunk-0",
                "kind": "framework",
            },
        )
    )
    db.commit()


def _fake_model(answer: str = MESSY_LLM_ANSWER):
    class FakeResult:
        content = answer

    class FakeModel:
        def __init__(self):
            self.messages = []

        def invoke(self, messages):
            self.messages = messages
            return FakeResult()

    return FakeModel()


def _assert_plain_prose(answer: str):
    assert answer.strip()
    lowered = answer.lower()
    for forbidden in (
        "**", "__", "`", "#", "_", "*", "|", "http", "www.",
        "docs.google.com", "pubmed.ncbi.nlm.nih.gov", "google-doc:",
        "[pmid", "pmid:", "#chunk-", "references", "cites", "fonts",
        "not medical advice", "consult", "based on the provided evidence",
    ):
        assert forbidden not in lowered, f"Forbidden token {forbidden!r} in: {answer}"
    assert not re.search(r"(?m)^\s*[-•]\s+", answer)
    assert not re.search(r"\[[^\]]*\]", answer)


def test_public_chat_works_without_authorization_header(db):
    response = client.post("/api/public/chat", json={"question": "Is coffee healthy?"})

    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"answer", "conversation_id"}
    assert "don't have enough evidence" in data["answer"].lower()
    _assert_plain_prose(data["answer"])
    assert not [o for o in db.objects.values() if isinstance(o, (Conversation, Message, WorkspaceUsage, RequestTrace))]


def test_public_chat_no_quota_or_usage_consumption(db):
    auth = register_user(client)
    workspace = db.get(Workspace, auth["workspace"]["id"])
    workspace.monthly_query_limit = 0
    _add_chunk(db)

    # Quota is not enforced, no usage records, and no persisted conversations/traces.
    for i in range(12):
        response = client.post("/api/public/chat", json={"question": "How much protein?"})
        assert response.status_code == 200
        assert response.json()["answer"]

    assert not [o for o in db.objects.values() if isinstance(o, WorkspaceUsage)]
    assert not [o for o in db.objects.values() if isinstance(o, (Conversation, Message, RequestTrace))]


def test_public_chat_uses_plain_prompt_and_sanitizes_llm_output(monkeypatch, db):
    _add_chunk(db)
    model = _fake_model()
    monkeypatch.setattr(llm, "get_chat_model", lambda: model)

    response = client.post("/api/public/chat", json={"question": "How much protein?"})

    assert response.status_code == 200
    answer = response.json()["answer"]
    _assert_plain_prose(answer)
    assert "protein supports muscle repair" in answer.lower()
    assert model.messages[0] == ("system", llm.PLAIN_SYSTEM_PROMPT)
    assert "Cite evidence by reference labels" not in model.messages[1][1]
    assert "no links" in model.messages[0][1].lower()


def test_public_chat_conversation_id_round_trip(monkeypatch, db):
    _add_chunk(db)
    monkeypatch.setattr(llm, "get_chat_model", lambda: _fake_model("Protein helps repair muscle."))

    first = client.post(
        "/api/public/chat",
        json={"question": "Protein?", "conversation_id": "widget-conv-123"},
    )
    assert first.status_code == 200
    assert first.json()["conversation_id"] == "widget-conv-123"

    second = client.post("/api/public/chat", json={"question": "Protein?"})
    assert second.status_code == 200
    assert second.json()["conversation_id"]
    assert second.json()["conversation_id"] != "widget-conv-123"

    assert not [o for o in db.objects.values() if isinstance(o, (Conversation, Message))]


def test_public_chat_with_pubmed_enabled_returns_plain_answer(monkeypatch, db):
    from app.research.pubmed import PubMedArticle

    _add_chunk(db)
    monkeypatch.setenv("PUBMED_ENABLED", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(
        "app.api.routes.search_pubmed_articles",
        lambda query: [
            PubMedArticle(
                pmid="123",
                title="Protein and muscle",
                authors=["Smith A"],
                journal="Nutrition Journal",
                year="2024",
                url="https://pubmed.ncbi.nlm.nih.gov/123/",
            )
        ],
    )
    monkeypatch.setattr(llm, "get_chat_model", lambda: _fake_model())
    try:
        response = client.post("/api/public/chat", json={"question": "protein and muscle"})
    finally:
        get_settings.cache_clear()

    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"answer", "conversation_id"}
    _assert_plain_prose(data["answer"])
    assert "protein supports muscle repair" in data["answer"].lower()


def test_public_chat_fallback_when_llm_unavailable_or_failing(monkeypatch, db):
    _add_chunk(db)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    get_settings.cache_clear()
    try:
        response = client.post("/api/public/chat", json={"question": "Protein?"})
        assert response.status_code == 200
        assert "unable to generate" in response.json()["answer"].lower()
        _assert_plain_prose(response.json()["answer"])

        def boom(**kwargs):
            raise RuntimeError("LLM down")

        monkeypatch.setattr("app.api.routes.synthesize_answer", boom)
        failed = client.post("/api/public/chat", json={"question": "Protein?"})
        assert failed.status_code == 200
        assert "unable to generate" in failed.json()["answer"].lower()
        _assert_plain_prose(failed.json()["answer"])
    finally:
        get_settings.cache_clear()


def test_public_chat_rejects_empty_question():
    assert client.post("/api/public/chat", json={"question": ""}).status_code == 422


def test_sanitize_plain_text_removes_residual_markup():
    cleaned = llm.sanitize_plain_text(MESSY_LLM_ANSWER)
    _assert_plain_prose(cleaned)
    assert "protein supports muscle repair" in cleaned.lower()
