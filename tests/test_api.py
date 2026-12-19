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
    assert "can't answer from evidence yet" in answer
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
