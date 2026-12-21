from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    Citation,
    ConversationHistoryResponse,
    ConversationMessage,
)
from app.core.config import get_settings
from app.db.chat_store import get_conversation_messages, get_recent_conversation_messages, save_chat_turn
from app.db.session import get_optional_db
from app.ingestion.index_framework import index_owner_framework_text
from app.research.pubmed import search_pubmed_articles
from app.research.pubmed_cache import get_cached_articles, set_cached_articles
from app.retrieval.llm import synthesize_answer
from app.retrieval.service import retrieve_framework_chunks

router = APIRouter()

DISCLAIMER = (
    "This is not medical advice. Nutrition research can be uncertain or "
    "conflicting; consult a qualified health professional for personal guidance."
)


def _no_evidence_response() -> ChatResponse:
    return ChatResponse(
        answer=(
            "I can’t answer from evidence yet because no relevant framework excerpts "
            "or PubMed results were found for this question. Once the owner framework "
            "is indexed or PubMed is enabled, I will answer with cited evidence."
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


@router.post("/api/admin/sync-framework")
def sync_framework(x_admin_token: str | None = Header(default=None, alias="X-Admin-Token")):
    settings = get_settings()
    if not settings.admin_sync_token:
        raise HTTPException(status_code=503, detail="ADMIN_SYNC_TOKEN is not configured")
    if x_admin_token != settings.admin_sync_token:
        raise HTTPException(status_code=401, detail="Invalid admin token")
    try:
        result = index_owner_framework_text(from_google=True, init=True)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Sync failed: {exc}") from exc
    return {"ok": True, **result}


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


def _framework_citations(chunks) -> list[Citation]:
    return [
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


def _pubmed_citations(articles) -> list[Citation]:
    citations = []
    for article in articles:
        author = article.authors[0] + " et al." if article.authors else "Unknown authors"
        details = ", ".join(part for part in [author, article.journal, article.year] if part)
        citations.append(
            Citation(
                kind="pubmed",
                title=article.title,
                source="PubMed",
                url=article.url,
                reference=article.reference,
                note=details or None,
            )
        )
    return citations


def _build_answer(*, question: str, chunks, pubmed_articles) -> ChatResponse:
    parts: list[str] = []
    citations: list[Citation] = []
    evidence_kinds: list[str] = []

    if chunks:
        evidence_kinds.append("framework")
        citations.extend(_framework_citations(chunks))
        excerpts = "\n".join(f"- {chunk.text}" for chunk in chunks)
        parts.append("Owner framework excerpts (retrieved):\n" + excerpts)

    if pubmed_articles:
        evidence_kinds.append("pubmed")
        citations.extend(_pubmed_citations(pubmed_articles))
        lines = []
        for article in pubmed_articles:
            author = article.authors[0] + " et al." if article.authors else "Unknown authors"
            when = f" ({article.year})" if article.year else ""
            lines.append(f"- {article.title} — {author}{when} [{article.reference}]")
        parts.append("External scientific research (PubMed; abstracts/metadata only):\n" + "\n".join(lines))

    if not parts:
        return _no_evidence_response()

    answer = (
        "Evidence found for your question (not medical advice). "
        "Framework claims and external research are listed separately.\n\n"
        + "\n\n".join(parts)
        + "\n\nThis answer is limited to retrieved evidence and may be incomplete. "
        "If evidence conflicts, consult the cited sources and a qualified health professional."
    )
    return ChatResponse(
        answer=answer,
        citations=citations,
        evidence_kinds=evidence_kinds,
        disclaimer=DISCLAIMER,
    )


@router.post("/api/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    db: Session | None = Depends(get_optional_db),
) -> ChatResponse:
    settings = get_settings()
    history = get_recent_conversation_messages(db, request.conversation_id) if db else []
    query = _retrieval_query(request.question, history)

    chunks = retrieve_framework_chunks(db, query) if db else []
    pubmed_articles = []
    if settings.pubmed_enabled:
        try:
            pubmed_articles = None
            if db is not None:
                pubmed_articles = get_cached_articles(db, query, settings.pubmed_max_results)
            if pubmed_articles is None:
                pubmed_articles = search_pubmed_articles(query)
                if db is not None:
                    set_cached_articles(db, query, settings.pubmed_max_results, pubmed_articles)
        except Exception:
            pubmed_articles = []  # fail safe; never fabricate evidence

    response = None
    if chunks or pubmed_articles:
        try:
            response = synthesize_answer(
                question=request.question,
                chunks=chunks,
                pubmed_articles=pubmed_articles,
                disclaimer=DISCLAIMER,
                history=history,
            )
        except Exception:
            response = None
    if response is None:
        response = _build_answer(question=request.question, chunks=chunks, pubmed_articles=pubmed_articles)

    if db is not None:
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
