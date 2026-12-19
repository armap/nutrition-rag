from app.api.schemas import ChatResponse, Citation
from app.db.chat_store import get_or_create_conversation, save_chat_turn
from app.db.models import Conversation, Message


class FakeSession:
    def __init__(self, objects=None):
        self.objects = objects or {}
        self.added = []

    def get(self, model, pk):
        return self.objects.get((model, pk))

    def add(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = f"{obj.__class__.__name__.lower()}-1"
        self.added.append(obj)
        self.objects[(obj.__class__, obj.id)] = obj

    def flush(self):
        for obj in self.added:
            if getattr(obj, "id", None) is None:
                obj.id = f"{obj.__class__.__name__.lower()}-1"
                self.objects[(obj.__class__, obj.id)] = obj


def test_get_or_create_conversation_reuses_existing():
    existing = Conversation(id="conv-1")
    session = FakeSession(objects={(Conversation, "conv-1"): existing})

    found = get_or_create_conversation(session, "conv-1")

    assert found is existing
    assert not [o for o in session.added if isinstance(o, Conversation)]


def test_save_chat_turn_persists_user_and_assistant_messages():
    session = FakeSession()
    response = ChatResponse(
        answer="Answer with evidence.",
        citations=[
            Citation(
                kind="framework",
                title="Owner Nutrition Framework",
                source="google-doc:1",
                url="https://docs.google.com/document/d/1/edit",
                reference="google-doc:1#chunk-0",
            )
        ],
        evidence_kinds=["framework"],
        disclaimer="Not medical advice.",
    )

    conversation_id = save_chat_turn(
        session,
        conversation_id=None,
        question="How much protein?",
        response=response,
    )

    assert conversation_id == "conversation-1"
    messages = [o for o in session.added if isinstance(o, Message)]
    assert len(messages) == 2
    assert messages[0].role == "user"
    assert messages[0].content == "How much protein?"
    assert messages[1].role == "assistant"
    assert messages[1].citations_json[0]["reference"] == "google-doc:1#chunk-0"
