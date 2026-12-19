from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_check():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_welcome_message():
    response = client.get("/api/message")

    assert response.status_code == 200
    assert response.json() == {
        "message": "Welcome to the Nutrition Research Assistant."
    }


def test_cors_allows_frontend_origin():
    response = client.get(
        "/api/message",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_chat_stub_returns_safe_no_evidence_response():
    response = client.post("/api/chat", json={"question": "Is coffee healthy?"})

    assert response.status_code == 200
    data = response.json()
    answer = data["answer"].lower().replace("’", "'")
    assert "no relevant framework excerpts" in answer
    assert data["citations"] == []
    assert data["evidence_kinds"] == []
    assert "not medical advice" in data["disclaimer"].lower()


def test_chat_rejects_empty_question():
    response = client.post("/api/chat", json={"question": ""})

    assert response.status_code == 422


def test_chat_returns_framework_citations_when_chunks_found():
    from app.api.routes import get_optional_db
    from app.db.models import Chunk, Conversation, Message

    class FakeSession:
        def __init__(self):
            self.added = []
            self.committed = False
            self._counter = 0

        def scalars(self, _query):
            return [
                Chunk(
                    document_id="google-doc:1",
                    source_id="google-doc:1",
                    chunk_index=0,
                    text="Protein supports muscle repair.",
                    metadata_json={
                        "title": "Owner Nutrition Framework",
                        "url": "https://docs.google.com/document/d/1/edit",
                        "reference": "google-doc:1#chunk-0",
                        "kind": "framework",
                    },
                )
            ]

        def get(self, _model, _pk):
            return None

        def add(self, obj):
            if getattr(obj, "id", None) is None:
                self._counter += 1
                obj.id = f"{obj.__class__.__name__.lower()}-{self._counter}"
            self.added.append(obj)

        def flush(self):
            pass

        def commit(self):
            self.committed = True

        def rollback(self):
            self.rolled_back = True

    session = FakeSession()
    app.dependency_overrides[get_optional_db] = lambda: session
    try:
        response = client.post("/api/chat", json={"question": "How much protein?"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    data = response.json()
    assert "protein supports muscle repair" in data["answer"].lower()
    assert data["evidence_kinds"] == ["framework"]
    assert data["citations"][0]["kind"] == "framework"
    assert data["citations"][0]["reference"] == "google-doc:1#chunk-0"
    assert "not medical advice" in data["disclaimer"].lower()
    assert data["conversation_id"] == "conversation-1"
    assert session.committed is True
    messages = [o for o in session.added if isinstance(o, Message)]
    assert [m.role for m in messages] == ["user", "assistant"]
    assert messages[1].citations_json[0]["reference"] == "google-doc:1#chunk-0"
    conversations = [o for o in session.added if isinstance(o, Conversation)]
    assert len(conversations) == 1


def test_get_conversation_returns_messages():
    from app.api.routes import get_optional_db
    from app.db.models import Conversation, Message

    class FakeSession:
        def get(self, model, pk):
            if model is Conversation and pk == "conv-1":
                return Conversation(id="conv-1")
            return None

        def scalars(self, _query):
            return [
                Message(conversation_id="conv-1", role="user", content="Hi", citations_json=[]),
                Message(
                    conversation_id="conv-1",
                    role="assistant",
                    content="Hello",
                    citations_json=[{"kind": "framework", "title": "Doc", "source": "s"}],
                ),
            ]

    app.dependency_overrides[get_optional_db] = lambda: FakeSession()
    try:
        response = client.get("/api/conversations/conv-1")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    data = response.json()
    assert data["conversation_id"] == "conv-1"
    assert [m["role"] for m in data["messages"]] == ["user", "assistant"]
    assert data["messages"][1]["citations"][0]["source"] == "s"


def test_get_conversation_404_when_missing():
    from app.api.routes import get_optional_db

    class FakeSession:
        def get(self, _model, _pk):
            return None

    app.dependency_overrides[get_optional_db] = lambda: FakeSession()
    try:
        response = client.get("/api/conversations/missing")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 404


def test_chat_includes_pubmed_citations_when_enabled(monkeypatch):
    from app.api.routes import get_optional_db
    from app.research.pubmed import PubMedArticle
    from app.core.config import get_settings

    class FakeSession:
        def __init__(self):
            self.added = []
            self._counter = 0

        def scalars(self, _query):
            return []

        def get(self, _model, _pk):
            return None

        def add(self, obj):
            if getattr(obj, "id", None) is None:
                self._counter += 1
                obj.id = f"{obj.__class__.__name__.lower()}-{self._counter}"
            self.added.append(obj)

        def flush(self):
            pass

        def commit(self):
            pass

        def rollback(self):
            pass

    monkeypatch.setenv("PUBMED_ENABLED", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(
        "app.api.routes.search_pubmed_articles",
        lambda query: [
            PubMedArticle(
                pmid="123",
                title="Dietary fiber and health",
                authors=["Smith A"],
                journal="Nutrition Journal",
                year="2024",
                url="https://pubmed.ncbi.nlm.nih.gov/123/",
            )
        ],
    )

    app.dependency_overrides[get_optional_db] = lambda: FakeSession()
    try:
        response = client.post("/api/chat", json={"question": "fiber and gut health"})
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()

    assert response.status_code == 200
    data = response.json()
    assert data["evidence_kinds"] == ["pubmed"]
    assert data["citations"][0]["kind"] == "pubmed"
    assert data["citations"][0]["reference"] == "PMID:123"
    assert "pmid:123" in data["answer"].lower()


def test_sync_framework_requires_configured_token(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.delenv("ADMIN_SYNC_TOKEN", raising=False)
    get_settings.cache_clear()
    try:
        response = client.post("/api/admin/sync-framework")
    finally:
        get_settings.cache_clear()

    assert response.status_code == 503


def test_sync_framework_rejects_invalid_token(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("ADMIN_SYNC_TOKEN", "secret")
    get_settings.cache_clear()
    try:
        response = client.post("/api/admin/sync-framework", headers={"X-Admin-Token": "wrong"})
    finally:
        get_settings.cache_clear()

    assert response.status_code == 401


def test_sync_framework_runs_indexer_with_valid_token(monkeypatch):
    from app.core.config import get_settings

    called = {}

    def fake_index_owner_framework_text(**kwargs):
        called.update(kwargs)
        return {"status": "indexed", "document_id": "google-doc:1", "chunks": 2}

    monkeypatch.setenv("ADMIN_SYNC_TOKEN", "secret")
    monkeypatch.setattr("app.api.routes.index_owner_framework_text", fake_index_owner_framework_text)
    get_settings.cache_clear()
    try:
        response = client.post("/api/admin/sync-framework", headers={"X-Admin-Token": "secret"})
    finally:
        get_settings.cache_clear()

    assert response.status_code == 200
    assert response.json() == {"ok": True, "status": "indexed", "document_id": "google-doc:1", "chunks": 2}
    assert called == {"from_google": True, "init": True}
