from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    Citation,
    ConversationHistoryResponse,
    ConversationMessage,
)
from app.db.chat_store import get_conversation_messages, get_recent_conversation_messages, save_chat_turn
from app.db.session import get_optional_db
from app.retrieval.service import retrieve_framework_chunks

router = APIRouter()

DISCLAIMER = (
    "This is not medical advice. Nutrition research can be uncertain or "
    "conflicting; consult a qualified health professional for personal guidance."
)


def _no_evidence_response() -> ChatResponse:
    return ChatResponse(
        answer=(
            "I can’t answer from evidence yet because document retrieval and research "
            "sources are not configured. Once the owner framework and PubMed sources "
            "are indexed, I will answer with cited evidence."
        ),
        citations=[],
        evidence_kinds=[],
        disclaimer=DISCLAIMER,
    )


@router.get("/health")
def health_check():
    return {"status": "ok"}


@router.get("/api/message")
def welcome_message():
    return {"message": "Welcome to the Nutrition Research Assistant."}


@router.get("/api/conversations/{conversation_id}", response_model=ConversationHistoryResponse)
def get_conversation(
    conversation_id: str,
    db: Session | None = Depends(get_optional_db),
) -> ConversationHistoryResponse:
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    messages = get_conversation_messages(db, conversation_id)
    if messages is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return ConversationHistoryResponse(
        conversation_id=conversation_id,
        messages=[
            ConversationMessage(
                role=m.role,
                content=m.content,
                citations=m.citations_json or [],
                created_at=m.created_at.isoformat() if m.created_at else None,
            )
            for m in messages
        ],
    )


def _retrieval_query(question: str, history: list) -> str:
    # Minimal follow-up support: include recent user messages as context.
    recent_user = [m.content for m in history if m.role == "user"]
    if not recent_user:
        return question
    context = " ".join(recent_user[-2:])
    if question.lower() in context.lower():
        return context
    return f"{context} {question}"


@router.post("/api/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    db: Session | None = Depends(get_optional_db),
) -> ChatResponse:
    if db is None:
        return _no_evidence_response()

    history = get_recent_conversation_messages(db, request.conversation_id)
    chunks = retrieve_framework_chunks(db, _retrieval_query(request.question, history))
    if not chunks:
        response = _no_evidence_response()
    else:
        citations = [
            Citation(
                kind="framework",
                title=(chunk.metadata_json or {}).get("title") or "Owner Nutrition Framework",
                source=chunk.source_id,
                url=(chunk.metadata_json or {}).get("url"),
                reference=(chunk.metadata_json or {}).get("reference")
                or f"{chunk.source_id}#chunk-{chunk.chunk_index}",
            )
            for chunk in chunks
        ]
        excerpts = "\n".join(f"- {chunk.text}" for chunk in chunks)
        answer = (
            "Based on retrieved owner-framework excerpts (not medical advice), here is the "
            "most relevant evidence I found:\n"
            f"{excerpts}\n\n"
            "This answer is limited to retrieved framework excerpts and may be incomplete."
        )
        response = ChatResponse(
            answer=answer,
            citations=citations,
            evidence_kinds=["framework"],
            disclaimer=DISCLAIMER,
        )

    try:
        response.conversation_id = save_chat_turn(
            db,
            conversation_id=request.conversation_id,
            question=request.question,
            response=response,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return response
