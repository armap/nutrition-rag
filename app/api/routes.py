from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.schemas import ChatRequest, ChatResponse, Citation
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


@router.post("/api/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    db: Session | None = Depends(get_optional_db),
) -> ChatResponse:
    if db is None:
        return _no_evidence_response()

    chunks = retrieve_framework_chunks(db, request.question)
    if not chunks:
        return _no_evidence_response()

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
    return ChatResponse(
        answer=answer,
        citations=citations,
        evidence_kinds=["framework"],
        disclaimer=DISCLAIMER,
    )
