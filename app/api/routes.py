from fastapi import APIRouter

from app.api.schemas import ChatRequest, ChatResponse

router = APIRouter()


@router.get("/health")
def health_check():
    return {"status": "ok"}


@router.get("/api/message")
def welcome_message():
    return {"message": "Welcome to the Nutrition Research Assistant."}


@router.post("/api/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    # Stub: no retrieval/LLM yet. We return an explicit no-evidence response.
    _ = request
    return ChatResponse(
        answer=(
            "I can’t answer from evidence yet because document retrieval and research "
            "sources are not configured. Once the owner framework and PubMed sources "
            "are indexed, I will answer with cited evidence."
        ),
        citations=[],
        evidence_kinds=[],
        disclaimer=(
            "This is not medical advice. Nutrition research can be uncertain or "
            "conflicting; consult a qualified health professional for personal guidance."
        ),
    )
