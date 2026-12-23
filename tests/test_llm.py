from app.db.models import Chunk
from app.retrieval.llm import _extract_text, _format_evidence, _is_transient_llm_error, get_chat_model, synthesize_answer
from app.research.pubmed import PubMedArticle


def test_get_chat_model_returns_none_without_config(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        assert get_chat_model() is None
    finally:
        get_settings.cache_clear()


def test_format_evidence_includes_framework_refs_and_pubmed():
    chunks = [
        Chunk(
            document_id="d",
            source_id="google-doc:1",
            chunk_index=0,
            text="Protein matters.",
            metadata_json={"reference": "google-doc:1#chunk-0", "title": "Doc"},
        )
    ]
    articles = [
        PubMedArticle(
            pmid="123",
            title="Protein study",
            authors=["Smith A"],
            journal="J",
            year="2024",
            url="https://pubmed.ncbi.nlm.nih.gov/123/",
        )
    ]
    text = _format_evidence(chunks, articles)
    assert "google-doc:1#chunk-0" in text
    assert "PMID:123" in text


def test_synthesize_answer_returns_none_when_model_unavailable(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        result = synthesize_answer(question="q", chunks=[], pubmed_articles=[], disclaimer="d")
    finally:
        get_settings.cache_clear()
    assert result == (None, None)


def test_extract_text_handles_string_and_content_blocks():
    assert _extract_text("plain answer") == "plain answer"
    blocks = [
        {"type": "text", "text": "first "},
        {"type": "thinking", "thought": "ignored"},
        {"type": "text", "text": "second"},
    ]
    assert _extract_text(blocks) == "first second"



def test_transient_llm_error_detection():
    class Unavailable(Exception):
        pass

    assert _is_transient_llm_error(Unavailable("503 high demand"))
    assert not _is_transient_llm_error(ValueError("bad config"))


def test_synthesize_answer_uses_injected_model_and_conversation_history(monkeypatch):
    from app.api.schemas import ChatResponse, Citation
    from app.db.models import Chunk
    from app.retrieval import llm

    chunk = Chunk(
        document_id="d",
        source_id="google-doc:1",
        chunk_index=0,
        text="Evidence text.",
        metadata_json={"reference": "google-doc:1#chunk-0", "title": "Doc"},
    )

    class FakeMessage:
        role = "user"
        content = "Earlier question"

    class FakeResult:
        content = [{"type": "text", "text": "Grounded answer [google-doc:1#chunk-0]"}]

    class FakeModel:
        def invoke(self, messages):
            assert "Earlier question" in messages[1][1]
            return FakeResult()

    monkeypatch.setattr(llm, "get_chat_model", lambda: FakeModel())
    result = llm.synthesize_answer(
        question="Follow-up?",
        chunks=[chunk],
        pubmed_articles=[],
        disclaimer="d",
        history=[FakeMessage()],
    )

    assert isinstance(result, tuple) and len(result) == 2
    response, usage = result
    assert isinstance(response, ChatResponse)
    assert response.answer.startswith("Grounded answer")
    assert response.citations[0].reference == "google-doc:1#chunk-0"
    assert usage == {}  # FakeResult doesn't have response_metadata
