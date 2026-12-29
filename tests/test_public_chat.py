"""Tests for the unauthenticated plain-text widget chat endpoint."""

import re

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.models import Chunk, Conversation, Message, RequestTrace, Workspace, WorkspaceUsage
from app.db.session import get_optional_db
from app.main import app
from app.retrieval import llm
from test_helpers import FakeDB, auth_headers, register_user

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

        def invoke(self, messages, config=None):
            self.messages = messages
            self.config = config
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


def test_public_chat_localizes_no_evidence_answer(db):
    response = client.post("/api/public/chat", json={"question": "Is coffee healthy?", "language": "es"})
    assert response.status_code == 200
    assert response.json()["answer"] == "No tengo suficiente evidencia para responder a esa pregunta ahora mismo."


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

    response = client.post("/api/public/chat", json={"question": "How much protein?", "language": "en"})

    assert response.status_code == 200
    answer = response.json()["answer"]
    _assert_plain_prose(answer)
    assert "protein supports muscle repair" in answer.lower()
    assert model.messages[0] == ("system", llm.PLAIN_SYSTEM_PROMPT)
    assert "Cite evidence by reference labels" not in model.messages[1][1]
    assert "no links" in model.messages[0][1].lower()
    assert "Write the full answer in English." in model.messages[1][1]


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


def _add_many_chunks(db, count: int = 25):
    for index in range(count):
        db.add(
            Chunk(
                id=f"chunk-{index}",
                document_id="google-doc:1",
                source_id="google-doc:1",
                chunk_index=index,
                text=(
                    f"UNIQUE_FRAMEWORK_FACT_{index:02d}: diet and weight guidance "
                    f"from section {index} of the owner framework."
                ),
                metadata_json={
                    "title": "Owner Nutrition Framework",
                    "url": "https://docs.google.com/document/d/1/edit",
                    "reference": f"google-doc:1#chunk-{index}",
                    "kind": "framework",
                },
            )
        )
    db.commit()


def test_public_chat_passes_all_framework_chunks_while_api_chat_uses_limit_three(monkeypatch, db):
    _add_many_chunks(db, 25)
    public_model = _fake_model("The framework covers diet and weight in detail.")
    monkeypatch.setattr(llm, "get_chat_model", lambda: public_model)

    response = client.post("/api/public/chat", json={"question": "What is the best diet to lose weight?"})
    assert response.status_code == 200
    public_prompt = public_model.messages[1][1]
    for index in range(25):
        assert f"UNIQUE_FRAMEWORK_FACT_{index:02d}" in public_prompt
    assert "OWNER FRAMEWORK EVIDENCE:" in public_prompt

    # /api/chat keeps its existing top-3 retrieval behavior.
    auth = register_user(client)
    private_model = _fake_model("Grounded answer.")
    monkeypatch.setattr(llm, "get_chat_model", lambda: private_model)
    private = client.post(
        "/api/chat",
        json={"question": "What is the best diet to lose weight?"},
        headers=auth_headers(auth["token"]),
    )
    assert private.status_code == 200
    private_prompt = private_model.messages[1][1]
    included = [i for i in range(25) if f"UNIQUE_FRAMEWORK_FACT_{i:02d}" in private_prompt]
    assert len(included) == 3


def test_plain_prompt_requests_comprehensive_answer_without_refusal(monkeypatch, db):
    _add_chunk(db, "The best diet to avoid overweight emphasizes whole foods and energy balance.")
    model = _fake_model("Whole foods and energy balance shape the framework's weight guidance.")
    monkeypatch.setattr(llm, "get_chat_model", lambda: model)

    response = client.post("/api/public/chat", json={"question": "best diet to lose weight"})
    assert response.status_code == 200

    system_prompt = model.messages[0][1]
    assert system_prompt == llm.PUBLIC_CHAT_SYSTEM_PROMPT
    lowered = system_prompt.lower()
    for expected in (
        "all relevant information",
        "complete",
        "detailed",
        "comprehensive",
        "multiple paragraphs",
        "same language as the question",
        "no markdown",
        "no links",
        "not include a references",
        "disclaimer",
        "not fabricate",
    ):
        assert expected in lowered, f"Missing prompt instruction {expected!r}"
    assert "one short paragraph" not in lowered
    assert "a few sentences" not in lowered
    assert "not enough evidence" not in lowered
    assert "concise" not in lowered

    human_prompt = model.messages[1][1].lower()
    assert "all relevant owner framework evidence" in human_prompt
    assert "short, direct" not in human_prompt
    assert "not enough evidence" not in human_prompt


def test_public_chat_does_not_refuse_when_framework_covers_related_guidance(monkeypatch, db):
    _add_many_chunks(db, 2)
    answer = (
        "The owner framework says the best diet to avoid overweight and lose excess weight "
        "is built around minimally processed whole foods, adequate protein, fiber-rich plants, "
        "and a sustainable energy balance rather than short-term restriction.\n\n"
        "It explains that meals should be satisfying and repeatable, that physical activity and "
        "sleep support weight regulation, and that progress is best judged over time."
    )
    model = _fake_model(answer)
    monkeypatch.setattr(llm, "get_chat_model", lambda: model)

    response = client.post("/api/public/chat", json={"question": "What is the best diet to lose weight?"})
    assert response.status_code == 200
    returned = response.json()["answer"]
    assert "\n\n" in returned
    assert "minimally processed whole foods" in returned
    for refusal in (
        "not enough evidence",
        "insufficient evidence",
        "don't have enough evidence",
        "cannot answer",
        "no evidence",
        "unable to generate",
    ):
        assert refusal not in returned.lower()
    _assert_plain_prose(returned)


def test_sanitize_plain_text_preserves_paragraphs_and_strips_markup():
    messy = (
        "Based on the provided evidence, **Whole foods** support _weight management_ [PMID:42].\n"
        "- See https://docs.google.com/document/d/1/edit for details [google-doc:1#chunk-0]\n\n"
        "## More guidance\n"
        "Fiber and protein help with satiety [google-doc:1#chunk-1].\n"
        "This is not medical advice. Consult a qualified health professional for personal guidance.\n\n"
        "References:\n- Smith A. Made-up study. 2024.\n"
    )
    cleaned = llm.sanitize_plain_text(messy)
    _assert_plain_prose(cleaned)
    paragraphs = cleaned.split("\n\n")
    assert len(paragraphs) == 2
    assert "whole foods support weight management" in paragraphs[0].lower()
    assert "fiber and protein help with satiety" in paragraphs[1].lower()
    assert "more guidance" in paragraphs[1].lower()


def test_public_chat_output_never_includes_fabricated_references(monkeypatch, db):
    _add_chunk(db, "The framework recommends whole foods for avoiding overweight.")
    fabricated = (
        "Eat whole foods and maintain energy balance [PMID:999999]. "
        "See https://pubmed.ncbi.nlm.nih.gov/999999/ and doi:10.9999/fake.\n\n"
        "References:\n- Smith A. Imaginary trial. Nature. 2024.\n"
        "This is not medical advice. Consult your doctor."
    )
    monkeypatch.setattr(llm, "get_chat_model", lambda: _fake_model(fabricated))

    response = client.post("/api/public/chat", json={"question": "best diet to avoid overweight"})
    assert response.status_code == 200
    answer = response.json()["answer"]
    _assert_plain_prose(answer)
    for forbidden in ("pmid", "doi:", "smith", "imaginary trial", "nature. 2024", "https"):
        assert forbidden not in answer.lower()
    assert "eat whole foods and maintain energy balance" in answer.lower()


def test_pubmed_metadata_does_not_displace_framework_or_trigger_refusal(monkeypatch, db):
    from app.research.pubmed import PubMedArticle

    _add_chunk(db, "The best diet to avoid overweight prioritizes whole foods and sustainable habits.")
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
    model = _fake_model(
        "The framework prioritizes whole foods and sustainable habits to avoid overweight."
    )
    monkeypatch.setattr(llm, "get_chat_model", lambda: model)
    try:
        response = client.post("/api/public/chat", json={"question": "best diet to lose weight"})
    finally:
        get_settings.cache_clear()

    assert response.status_code == 200
    prompt = model.messages[1][1]
    assert "OWNER FRAMEWORK EVIDENCE:" in prompt
    assert "PUBMED EVIDENCE (metadata only):" in prompt
    assert prompt.index("OWNER FRAMEWORK EVIDENCE:") < prompt.index("PUBMED EVIDENCE (metadata only):")
    assert "whole foods and sustainable habits" in prompt
    answer = response.json()["answer"]
    assert "whole foods and sustainable habits" in answer
    assert "not enough evidence" not in answer.lower()
    _assert_plain_prose(answer)
