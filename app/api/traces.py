"""Trace retrieval endpoints for workspace admins and platform admins."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.schemas import TraceResponse, TracesResponse
from app.auth.dependencies import get_workspace_admin
from app.core.config import get_settings
from app.db.models import RequestTrace
from app.db.session import get_db

router = APIRouter(prefix="/api", tags=["traces"])


def _verify_admin_token(request: Request) -> None:
    """Verify X-Admin-Token header (mirrors routes.py logic)."""
    settings = get_settings()
    token = request.headers.get("X-Admin-Token")
    if not settings.admin_sync_token:
        raise HTTPException(status_code=503, detail="Admin sync token not configured")
    if not token or token != settings.admin_sync_token:
        raise HTTPException(status_code=401, detail="Invalid admin token")


def _to_response(row: RequestTrace, *, include_query: bool) -> TraceResponse:
    return TraceResponse(
        trace_id=row.id,
        timestamp=row.created_at,
        workspace_id=row.workspace_id,
        user_id=row.user_id,
        conversation_id=row.conversation_id,
        workflow=row.workflow,
        status=row.status,
        query=row.query if include_query else None,
        query_sha256=row.query_sha256,
        retrieval_duration_ms=row.retrieval_duration_ms,
        documents_retrieved=row.documents_retrieved,
        pubmed_duration_ms=row.pubmed_duration_ms,
        pubmed_articles=row.pubmed_articles,
        generation_model=row.generation_model,
        generation_duration_ms=row.generation_duration_ms,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        total_latency_ms=row.total_latency_ms,
        estimated_cost_usd=row.estimated_cost_usd,
        error_type=row.error_type,
        otel_trace_id=row.otel_trace_id,
        otel_span_id=row.otel_span_id,
        fallback_reason=row.fallback_reason,
        pubmed_error_type=row.pubmed_error_type,
    )


@router.get(
    "/workspaces/{workspace_id}/traces",
    response_model=TracesResponse,
    summary="Get recent request traces for a workspace (admin/owner only)",
)
def get_workspace_traces(
    workspace_id: str,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    membership=Depends(get_workspace_admin),
) -> TracesResponse:
    """Return recent traces for the workspace. Requires admin/owner role."""
    stmt = (
        select(RequestTrace)
        .where(RequestTrace.workspace_id == workspace_id)
        .order_by(desc(RequestTrace.created_at))
        .limit(limit)
    )
    rows = db.execute(stmt).scalars().all()
    include_query = get_settings().observability_log_prompts
    return TracesResponse(
        traces=[_to_response(r, include_query=include_query) for r in rows]
    )


@router.get(
    "/admin/traces",
    response_model=TracesResponse,
    summary="Get recent request traces platform-wide (platform admin only)",
)
def get_admin_traces(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: None = Depends(_verify_admin_token),
) -> TracesResponse:
    """Return recent traces across all workspaces. Requires X-Admin-Token."""
    stmt = select(RequestTrace).order_by(desc(RequestTrace.created_at)).limit(limit)
    rows = db.execute(stmt).scalars().all()
    include_query = get_settings().observability_log_prompts
    return TracesResponse(
        traces=[_to_response(r, include_query=include_query) for r in rows]
    )
