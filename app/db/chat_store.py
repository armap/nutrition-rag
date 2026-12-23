from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import ChatResponse
from app.db.models import Conversation, Message


class ConversationNotFoundError(Exception):
    """Raised when a requested conversation does not exist."""


class ConversationForbiddenError(Exception):
    """Raised when a conversation belongs to another workspace or user."""


def _check_scope(
    conversation: Conversation,
    *,
    workspace_id: str | None,
    workspace_ids: Collection[str] | None,
    user_id: str | None,
) -> None:
    if workspace_id is not None and conversation.workspace_id != workspace_id:
        raise ConversationForbiddenError("Conversation does not belong to this workspace")
    if workspace_ids is not None and conversation.workspace_id not in workspace_ids:
        raise ConversationForbiddenError("Conversation does not belong to this workspace")
    if user_id is not None and conversation.user_id != user_id:
        raise ConversationForbiddenError("Conversation does not belong to this user")


def get_or_create_conversation(
    session: Session,
    conversation_id: str | None,
    *,
    workspace_id: str,
    user_id: str,
) -> Conversation:
    if conversation_id:
        conversation = session.get(Conversation, conversation_id)
        if conversation is None:
            raise ConversationNotFoundError("Conversation not found")
        _check_scope(
            conversation, workspace_id=workspace_id, workspace_ids=None, user_id=user_id
        )
        return conversation
    conversation = Conversation(workspace_id=workspace_id, user_id=user_id)
    session.add(conversation)
    session.flush()  # populate id
    return conversation


def save_chat_turn(
    session: Session,
    *,
    conversation_id: str | None,
    question: str,
    response: ChatResponse,
    workspace_id: str,
    user_id: str,
) -> str:
    conversation = get_or_create_conversation(
        session,
        conversation_id,
        workspace_id=workspace_id,
        user_id=user_id,
    )
    session.add(Message(conversation_id=conversation.id, role="user", content=question))
    session.add(
        Message(
            conversation_id=conversation.id,
            role="assistant",
            content=response.answer,
            citations_json=[c.model_dump() for c in response.citations],
        )
    )
    session.flush()
    return conversation.id


def get_conversation_messages(
    session: Session,
    conversation_id: str,
    *,
    workspace_id: str | None = None,
    workspace_ids: Collection[str] | None = None,
    user_id: str | None = None,
) -> list[Message] | None:
    conversation = session.get(Conversation, conversation_id)
    if conversation is None:
        return None
    _check_scope(
        conversation,
        workspace_id=workspace_id,
        workspace_ids=workspace_ids,
        user_id=user_id,
    )
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at, Message.id)
    )
    return list(session.scalars(stmt))


def get_recent_conversation_messages(
    session: Session,
    conversation_id: str | None,
    *,
    workspace_id: str | None = None,
    workspace_ids: Collection[str] | None = None,
    user_id: str | None = None,
    limit: int = 6,
) -> list[Message]:
    if not conversation_id:
        return []
    messages = get_conversation_messages(
        session,
        conversation_id,
        workspace_id=workspace_id,
        workspace_ids=workspace_ids,
        user_id=user_id,
    )
    if not messages:
        return []
    return messages[-limit:]
