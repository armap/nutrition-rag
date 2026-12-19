from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import ChatResponse
from app.db.models import Conversation, Message


def get_or_create_conversation(
    session: Session, conversation_id: str | None
) -> Conversation:
    if conversation_id:
        conversation = session.get(Conversation, conversation_id)
        if conversation is not None:
            return conversation
    conversation = Conversation()
    session.add(conversation)
    session.flush()  # populate id
    return conversation


def save_chat_turn(
    session: Session,
    *,
    conversation_id: str | None,
    question: str,
    response: ChatResponse,
) -> str:
    conversation = get_or_create_conversation(session, conversation_id)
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


def get_conversation_messages(session: Session, conversation_id: str) -> list[Message] | None:
    conversation = session.get(Conversation, conversation_id)
    if conversation is None:
        return None
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at, Message.id)
    )
    return list(session.scalars(stmt))


def get_recent_conversation_messages(
    session: Session, conversation_id: str | None, *, limit: int = 6
) -> list[Message]:
    if not conversation_id:
        return []
    messages = get_conversation_messages(session, conversation_id)
    if not messages:
        return []
    return messages[-limit:]
