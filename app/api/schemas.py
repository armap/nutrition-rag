from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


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
    workspace_id: str | None = None


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    evidence_kinds: list[EvidenceKind]
    disclaimer: str
    conversation_id: str | None = None


class PublicChatRequest(BaseModel):
    question: str = Field(min_length=1)
    conversation_id: str | None = None
    language: Literal["ca", "es", "en"] | None = None


class PublicChatResponse(BaseModel):
    answer: str
    conversation_id: str | None = None


class ConversationMessage(BaseModel):
    role: str
    content: str
    citations: list[Citation] = Field(default_factory=list)
    created_at: str | None = None


class ConversationHistoryResponse(BaseModel):
    conversation_id: str
    messages: list[ConversationMessage]


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=255)
    workspace_name: str = Field(min_length=1, max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        email = value.strip().lower()
        if email.count("@") != 1 or not email.split("@")[0] or "." not in email.split("@")[1]:
            raise ValueError("Enter a valid email address")
        return email

    @field_validator("display_name", "workspace_name")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Must not be blank")
        return stripped


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)

    @field_validator("name")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Must not be blank")
        return stripped


class UserOut(BaseModel):
    id: str
    email: str
    display_name: str
    is_guest: bool = False


class WorkspaceOut(BaseModel):
    id: str
    name: str
    slug: str
    plan: str
    monthly_query_limit: int


class WorkspaceWithRoleOut(WorkspaceOut):
    role: str


class RegisterResponse(BaseModel):
    token: str
    user: UserOut
    workspace: WorkspaceOut


class AuthSessionResponse(BaseModel):
    token: str
    user: UserOut
    workspaces: list[WorkspaceWithRoleOut]


class MeResponse(BaseModel):
    user: UserOut
    workspaces: list[WorkspaceWithRoleOut]


class WorkspacesResponse(BaseModel):
    workspaces: list[WorkspaceWithRoleOut]


class CreateWorkspaceResponse(BaseModel):
    workspace: WorkspaceOut
    role: str


class LogoutResponse(BaseModel):
    ok: bool


class UsageResponse(BaseModel):
    workspace_id: str
    plan: str
    period: str
    query_count: int
    monthly_query_limit: int
    remaining: int


class BillingResponse(BaseModel):
    plan: str
    status: str
    query_count: int
    monthly_query_limit: int
    current_period_end: str | None = None


class TraceResponse(BaseModel):
    trace_id: str
    timestamp: datetime
    workspace_id: str
    user_id: str
    conversation_id: str | None
    workflow: str
    status: str
    query: str | None
    query_sha256: str
    retrieval_duration_ms: int | None
    documents_retrieved: int | None
    pubmed_duration_ms: int | None
    pubmed_articles: int | None
    generation_model: str | None
    generation_duration_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    total_latency_ms: int
    estimated_cost_usd: float | None
    error_type: str | None
    otel_trace_id: str | None = None
    otel_span_id: str | None = None
    fallback_reason: str | None = None
    pubmed_error_type: str | None = None


class TracesResponse(BaseModel):
    traces: list[TraceResponse]
