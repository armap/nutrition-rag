import json
import logging
import time
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    Citation,
    ConversationHistoryResponse,
    ConversationMessage,
    PublicChatRequest,
    PublicChatResponse,
)
from app.auth.dependencies import (
    get_current_user,
    get_workspace_member,
    primary_membership_for_user,
)
from app.auth.store import list_memberships
from app.billing.plans import consume_query
from app.core.config import get_settings
from app.db.chat_store import (
    ConversationForbiddenError,
    ConversationNotFoundError,
    get_conversation_messages,
    save_chat_turn,
)
from app.db.models import User, Workspace
from app.db.session import get_optional_db
from app.ingestion.index_framework import index_owner_framework_text
from app.observability import record_chat_trace
from app.observability.otel import (
    add_span_event,
    phase_span,
    set_span_attributes,
    span_context_ids,
)
from app.research.pubmed import search_pubmed_articles
from app.research.pubmed_cache import get_cached_articles, set_cached_articles
from app.retrieval.llm import sanitize_plain_text, synthesize_answer
from app.retrieval.service import retrieve_all_framework_chunks, retrieve_framework_chunks

router = APIRouter()
logger = logging.getLogger(__name__)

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


PUBLIC_NO_EVIDENCE_ANSWER = {
    "en": "I don't have enough evidence to answer that question right now.",
    "es": "No tengo suficiente evidencia para responder a esa pregunta ahora mismo.",
    "ca": "No tinc prou evidència per respondre aquesta pregunta ara mateix.",
}
PUBLIC_UNAVAILABLE_ANSWER = {
    "en": "I'm unable to generate an answer right now. Please try again later.",
    "es": "No puedo generar una respuesta ahora mismo. Inténtalo de nuevo más tarde.",
    "ca": "No puc generar una resposta ara mateix. Torna-ho a provar més tard.",
}


def _public_message(messages: dict[str, str], language: str | None) -> str:
    return messages.get((language or "en").lower(), messages["en"])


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
    user: User = Depends(get_current_user),
    db: Session | None = Depends(get_optional_db),
) -> ConversationHistoryResponse:
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    allowed_workspace_ids = {m.workspace_id for m in list_memberships(db, user.id)}
    try:
        messages = get_conversation_messages(
            db,
            conversation_id,
            workspace_ids=allowed_workspace_ids,
            user_id=user.id,
        )
    except ConversationForbiddenError as exc:
        raise HTTPException(status_code=403, detail="Conversation belongs to another workspace") from exc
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
    user: User = Depends(get_current_user),
    db: Session | None = Depends(get_optional_db),
) -> ChatResponse:
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured")

    if request.workspace_id is not None:
        membership = get_workspace_member(request.workspace_id, user=user, db=db)
    else:
        membership = primary_membership_for_user(db, user.id)
    workspace = db.get(Workspace, membership.workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    workspace_id = workspace.id
    user_id = user.id

    settings = get_settings()
    initial_workflow = "rag_pubmed" if settings.pubmed_enabled else "simple_rag"

    # One trace per chat attempt, including 403/404/429 failures once the workspace is known.
    with record_chat_trace(
        workspace_id=workspace_id,
        user_id=user_id,
        question=request.question,
        db=db,
        conversation_id=request.conversation_id,
        workflow=initial_workflow,
    ) as td:
        try:
            with phase_span(
                "chat.request",
                **{
                    "nutrition.trace_id": td.trace_id,
                    "nutrition.workflow": td.workflow,
                    "nutrition.llm.provider": settings.llm_provider,
                },
            ):
                td.otel_trace_id, td.otel_span_id = span_context_ids()

                # Validate conversation ownership/existence BEFORE consuming any quota.
                with phase_span("chat.conversation.validate") as validation_span:
                    if request.conversation_id:
                        try:
                            stored_messages = get_conversation_messages(
                                db,
                                request.conversation_id,
                                workspace_id=workspace_id,
                                user_id=user_id,
                            )
                        except ConversationForbiddenError as exc:
                            raise HTTPException(
                                status_code=403, detail="Conversation belongs to another workspace or user"
                            ) from exc
                        if stored_messages is None:
                            raise HTTPException(status_code=404, detail="Conversation not found")
                        history = stored_messages[-6:]
                    else:
                        history = []
                    set_span_attributes(
                        validation_span,
                        **{
                            "nutrition.conversation.present": bool(request.conversation_id),
                            "nutrition.history.messages": len(history),
                        },
                    )

                with phase_span("chat.quota.consume") as quota_span:
                    allowed = consume_query(db, workspace)
                    set_span_attributes(quota_span, **{"nutrition.quota.allowed": allowed})
                    if not allowed:
                        raise HTTPException(
                            status_code=429,
                            detail=(
                                f"Monthly query limit of {workspace.monthly_query_limit} reached "
                                f"for the {workspace.plan} plan."
                            ),
                        )
                    db.commit()

                query = _retrieval_query(request.question, history)

                with phase_span("chat.retrieval", **{"db.system": "postgresql"}) as retrieval_span:
                    started = time.perf_counter()
                    with phase_span("chat.retrieval.db"):
                        chunks = retrieve_framework_chunks(db, query)
                    td.timing.retrieval_ms = int((time.perf_counter() - started) * 1000)
                    td.timing.documents_retrieved = len(chunks)
                    set_span_attributes(
                        retrieval_span,
                        **{"nutrition.documents_retrieved": td.timing.documents_retrieved},
                    )
                    add_span_event(retrieval_span, "retrieval.completed", documents=td.timing.documents_retrieved)

                with phase_span(
                    "chat.pubmed", **{"nutrition.pubmed.enabled": settings.pubmed_enabled}
                ) as pubmed_span:
                    started = time.perf_counter()
                    pubmed_articles = []
                    if settings.pubmed_enabled:
                        try:
                            pubmed_articles = None
                            with phase_span("chat.pubmed.cache", **{"db.system": "postgresql"}):
                                if db is not None:
                                    pubmed_articles = get_cached_articles(db, query, settings.pubmed_max_results)
                            if pubmed_articles is None:
                                with phase_span("chat.pubmed.api"):
                                    pubmed_articles = search_pubmed_articles(query)
                                if db is not None:
                                    set_cached_articles(db, query, settings.pubmed_max_results, pubmed_articles)
                            add_span_event(pubmed_span, "pubmed.completed", articles=len(pubmed_articles))
                        except Exception as exc:
                            pubmed_articles = []  # fail safe; never fabricate evidence
                            td.pubmed_error_type = type(exc).__name__
                            set_span_attributes(
                                pubmed_span, **{"nutrition.pubmed.error_type": td.pubmed_error_type}
                            )
                            add_span_event(
                                pubmed_span, "pubmed.failed", **{"error.type": td.pubmed_error_type}
                            )
                    td.timing.pubmed_ms = int((time.perf_counter() - started) * 1000)
                    td.timing.pubmed_articles = len(pubmed_articles)
                    set_span_attributes(
                        pubmed_span, **{"nutrition.pubmed.articles_found": td.timing.pubmed_articles}
                    )

                response = None
                with phase_span("chat.generation") as generation_span:
                    if chunks or pubmed_articles:
                        started = time.perf_counter()
                        try:
                            # synthesize_answer returns (ChatResponse, usage_dict) or (None, None)
                            with phase_span(
                                "chat.generation.llm",
                                **{
                                    "gen_ai.operation.name": "chat",
                                    "gen_ai.request.model": settings.llm_model,
                                    "nutrition.llm.provider": settings.llm_provider,
                                },
                            ) as llm_span:
                                synth_result = synthesize_answer(
                                    question=request.question,
                                    chunks=chunks,
                                    pubmed_articles=pubmed_articles,
                                    disclaimer=DISCLAIMER,
                                    history=history,
                                    trace_metadata={
                                        "trace_id": td.trace_id,
                                        "otel_trace_id": td.otel_trace_id,
                                        "workflow": td.workflow,
                                        "model": settings.llm_model,
                                        "endpoint": "/api/chat",
                                    },
                                )
                                if synth_result and synth_result[1]:
                                    usage = synth_result[1]
                                    set_span_attributes(
                                        llm_span,
                                        **{
                                            "gen_ai.usage.input_tokens": usage.get("input_tokens"),
                                            "gen_ai.usage.output_tokens": usage.get("output_tokens"),
                                        },
                                    )
                            if synth_result and synth_result[0] is not None:
                                response, usage = synth_result
                                td.status = "ok"
                                if usage:
                                    td.timing.input_tokens = usage.get("input_tokens")
                                    td.timing.output_tokens = usage.get("output_tokens")
                                td.generation_model = settings.llm_model
                            else:
                                td.status = "fallback"
                                td.fallback_reason = "llm_unavailable"
                                set_span_attributes(
                                    generation_span,
                                    **{"nutrition.fallback.reason": td.fallback_reason},
                                )
                                add_span_event(
                                    generation_span, "fallback", reason=td.fallback_reason
                                )
                        except Exception as exc:
                            response = None
                            td.status = "fallback"
                            td.fallback_reason = f"llm_error:{type(exc).__name__}"
                            set_span_attributes(
                                generation_span, **{"nutrition.fallback.reason": td.fallback_reason}
                            )
                            add_span_event(
                                generation_span, "fallback", reason=td.fallback_reason
                            )
                        finally:
                            td.timing.generation_ms = int((time.perf_counter() - started) * 1000)
                            set_span_attributes(
                                generation_span,
                                **{
                                    "gen_ai.request.model": td.generation_model,
                                    "gen_ai.usage.input_tokens": td.timing.input_tokens,
                                    "gen_ai.usage.output_tokens": td.timing.output_tokens,
                                },
                            )
                    else:
                        td.workflow = "no_evidence"
                        td.fallback_reason = "no_evidence"
                        set_span_attributes(
                            generation_span, **{"nutrition.fallback.reason": td.fallback_reason}
                        )
                        add_span_event(generation_span, "fallback", reason=td.fallback_reason)

                if response is None:
                    response = _build_answer(
                        question=request.question, chunks=chunks, pubmed_articles=pubmed_articles
                    )
                    td.status = "fallback"

                with phase_span(
                    "chat.persistence.save", **{"db.system": "postgresql"}
                ) as persistence_span:
                    try:
                        response.conversation_id = save_chat_turn(
                            db,
                            conversation_id=request.conversation_id,
                            question=request.question,
                            response=response,
                            workspace_id=workspace_id,
                            user_id=user_id,
                        )
                        db.commit()
                        set_span_attributes(persistence_span, **{"nutrition.persistence.saved": True})
                    except ConversationForbiddenError as exc:
                        db.rollback()
                        raise HTTPException(
                            status_code=403, detail="Conversation belongs to another workspace"
                        ) from exc
                    except ConversationNotFoundError as exc:
                        db.rollback()
                        raise HTTPException(status_code=404, detail="Conversation not found") from exc
                    except Exception:
                        db.rollback()
                        raise
                return response
        except Exception:
            # Context manager records status="error" and error_type on exit.
            td.workflow = "error"
            raise


@router.post("/api/public/chat", response_model=PublicChatResponse)
def public_chat(
    request: PublicChatRequest,
    db: Session | None = Depends(get_optional_db),
) -> PublicChatResponse:
    """Unauthenticated, unmetered plain-text chat for the embedded widget.

    Stateless by design: conversation_id is echoed back (or generated) without
    creating conversations, messages, usage records, or DB request traces.
    Emits privacy-safe OTel spans and a JSON log line when OTel/logging is active,
    never containing the raw question or answer.
    """
    conversation_id = request.conversation_id or str(uuid4())
    trace_id = str(uuid4())
    settings = get_settings()
    started = time.perf_counter()
    signal: dict[str, object] = {
        "retrieval_error_type": None,
        "pubmed_error_type": None,
        "generation_error_type": None,
        "status": "ok",
    }

    with phase_span(
        "public.request",
        **{
            "nutrition.trace_id": trace_id,
            "nutrition.workflow": "public_rag_pubmed" if settings.pubmed_enabled else "public_simple_rag",
        },
    ):
        otel_trace_id, otel_span_id = span_context_ids()
        chunks = []
        pubmed_articles = []

        with phase_span("public.retrieval", **{"db.system": "postgresql"}) as retrieval_span:
            if db is not None:
                try:
                    chunks = retrieve_all_framework_chunks(db, request.question)
                except Exception as exc:
                    chunks = []
                    signal["retrieval_error_type"] = type(exc).__name__
                    set_span_attributes(retrieval_span, **{"error.type": type(exc).__name__})
            set_span_attributes(retrieval_span, **{"nutrition.documents_retrieved": len(chunks)})

        with phase_span(
            "public.pubmed", **{"nutrition.pubmed.enabled": settings.pubmed_enabled}
        ) as pubmed_span:
            if db is not None and settings.pubmed_enabled:
                try:
                    with phase_span("public.pubmed.cache", **{"db.system": "postgresql"}):
                        pubmed_articles = get_cached_articles(db, request.question, settings.pubmed_max_results)
                    if pubmed_articles is None:
                        with phase_span("public.pubmed.api"):
                            pubmed_articles = search_pubmed_articles(request.question)
                        set_cached_articles(db, request.question, settings.pubmed_max_results, pubmed_articles)
                except Exception as exc:
                    pubmed_articles = []  # fail safe; never fabricate evidence
                    signal["pubmed_error_type"] = type(exc).__name__
                    set_span_attributes(pubmed_span, **{"error.type": type(exc).__name__})
            set_span_attributes(pubmed_span, **{"nutrition.pubmed.articles_found": len(pubmed_articles)})

        response = None
        with phase_span("public.generation") as generation_span:
            if chunks or pubmed_articles:
                try:
                    with phase_span(
                        "public.generation.llm",
                        **{
                            "gen_ai.operation.name": "chat",
                            "gen_ai.request.model": settings.llm_model,
                            "nutrition.llm.provider": settings.llm_provider,
                        },
                    ) as llm_span:
                        synth_result = synthesize_answer(
                            question=request.question,
                            chunks=chunks,
                            pubmed_articles=pubmed_articles,
                            disclaimer="",
                            plain=True,
                            response_language=request.language,
                            trace_metadata={
                                "trace_id": trace_id,
                                "otel_trace_id": otel_trace_id,
                                "workflow": "public_chat",
                                "model": settings.llm_model,
                                "endpoint": "/api/public/chat",
                            },
                        )
                    set_span_attributes(
                        llm_span,
                        **{
                            "gen_ai.usage.input_tokens": (synth_result[1] or {}).get("input_tokens")
                            if synth_result and synth_result[1]
                            else None,
                            "gen_ai.usage.output_tokens": (synth_result[1] or {}).get("output_tokens")
                            if synth_result and synth_result[1]
                            else None,
                        },
                    )
                    if synth_result and synth_result[0] is not None:
                        answer = sanitize_plain_text(synth_result[0].answer)
                        if answer:
                            response = PublicChatResponse(answer=answer, conversation_id=conversation_id)
                except Exception as exc:
                    signal["generation_error_type"] = type(exc).__name__
                    set_span_attributes(generation_span, **{"error.type": type(exc).__name__})
                    add_span_event(generation_span, "fallback", reason=f"llm_error:{type(exc).__name__}")

            if response is None:
                signal["status"] = "no_evidence" if not (chunks or pubmed_articles) else "fallback"
                response = PublicChatResponse(
                    answer=_public_message(
                        PUBLIC_NO_EVIDENCE_ANSWER if not (chunks or pubmed_articles) else PUBLIC_UNAVAILABLE_ANSWER,
                        request.language,
                    ),
                    conversation_id=conversation_id,
                )
                add_span_event(generation_span, "fallback", reason=signal["status"])

        logger.info(
            json.dumps(
                {
                    "trace_id": trace_id,
                    "otel_trace_id": otel_trace_id,
                    "otel_span_id": otel_span_id,
                    "endpoint": "public.chat",
                    "documents_retrieved": len(chunks),
                    "pubmed_articles": len(pubmed_articles),
                    "total_latency_ms": int((time.perf_counter() - started) * 1000),
                    "status": signal["status"],
                    "retrieval_error_type": signal["retrieval_error_type"],
                    "pubmed_error_type": signal["pubmed_error_type"],
                    "generation_error_type": signal["generation_error_type"],
                },
                ensure_ascii=False,
            )
        )
        return response
