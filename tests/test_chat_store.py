import pytest

from app.api.schemas import ChatResponse, Citation
from app.db.chat_store import (
    ConversationForbiddenError,
    ConversationNotFoundError,
    get_conversation_messages,
    get_or_create_conversation,
    save_chat_turn,
)
from app.db.models import Conversation, Message
from test_helpers import FakeDB

WORKSPACE_ID = "workspace-1"
USER_ID = "user-1"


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
    existing = Conversation(id="conv-1", workspace_id=WORKSPACE_ID, user_id=USER_ID)
    session = FakeSession(objects={(Conversation, "conv-1"): existing})

    found = get_or_create_conversation(
        session, "conv-1", workspace_id=WORKSPACE_ID, user_id=USER_ID
    )

    assert found is existing
    assert not [o for o in session.added if isinstance(o, Conversation)]


def test_get_or_create_conversation_scopes_new_conversation():
    session = FakeSession()
    created = get_or_create_conversation(
        session, None, workspace_id=WORKSPACE_ID, user_id=USER_ID
    )
    assert created.workspace_id == WORKSPACE_ID
    assert created.user_id == USER_ID


def test_get_or_create_conversation_rejects_cross_workspace():
    existing = Conversation(id="conv-1", workspace_id="workspace-other", user_id=USER_ID)
    session = FakeSession(objects={(Conversation, "conv-1"): existing})

    with pytest.raises(ConversationForbiddenError):
        get_or_create_conversation(
            session, "conv-1", workspace_id=WORKSPACE_ID, user_id=USER_ID
        )


def test_get_or_create_conversation_404_when_missing():
    with pytest.raises(ConversationNotFoundError):
        get_or_create_conversation(
            FakeSession(), "missing", workspace_id=WORKSPACE_ID, user_id=USER_ID
        )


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
        workspace_id=WORKSPACE_ID,
        user_id=USER_ID,
    )

    assert conversation_id == "conversation-1"
    conversations = [o for o in session.added if isinstance(o, Conversation)]
    assert len(conversations) == 1
    assert conversations[0].workspace_id == WORKSPACE_ID
    assert conversations[0].user_id == USER_ID
    messages = [o for o in session.added if isinstance(o, Message)]
    assert len(messages) == 2
    assert messages[0].role == "user"
    assert messages[0].content == "How much protein?"
    assert messages[1].role == "assistant"
    assert messages[1].citations_json[0]["reference"] == "google-doc:1#chunk-0"


def test_get_conversation_messages_enforces_workspace_scope():
    db = FakeDB()
    conversation = Conversation(id="conv-1", workspace_id=WORKSPACE_ID, user_id=USER_ID)
    db.add(conversation)
    db.add(Message(conversation_id="conv-1", role="user", content="Hi", citations_json=[]))

    assert len(get_conversation_messages(
        db, "conv-1", workspace_id=WORKSPACE_ID, user_id=USER_ID
    )) == 1
    with pytest.raises(ConversationForbiddenError):
        get_conversation_messages(db, "conv-1", workspace_id="workspace-2", user_id=USER_ID)
    with pytest.raises(ConversationForbiddenError):
        get_conversation_messages(db, "conv-1", workspace_id=WORKSPACE_ID, user_id="user-2")
