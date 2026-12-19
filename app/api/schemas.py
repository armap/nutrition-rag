from typing import Literal

from pydantic import BaseModel, Field


EvidenceKind = Literal["framework", "pubmed", "expert_opinion", "social_media"]


class Citation(BaseModel):
    kind: EvidenceKind
    title: str
    source: str
    url: str | None = None
    reference: str | None = None
    note: str | None = None


class ChatRequest(BaseModel):
    question: str = Field(min_length=1)
    conversation_id: str | None = None


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    evidence_kinds: list[EvidenceKind]
    disclaimer: str
    conversation_id: str | None = None


class ConversationMessage(BaseModel):
    role: str
    content: str
    citations: list[Citation] = Field(default_factory=list)
    created_at: str | None = None


class ConversationHistoryResponse(BaseModel):
    conversation_id: str
    messages: list[ConversationMessage]
