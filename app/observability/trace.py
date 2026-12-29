"""Core request trace recorder - structured JSON + DB persistence."""

import hashlib
import json
import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.observability.cost import estimate_cost_usd

from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import RequestTrace

logger = logging.getLogger(__name__)


@dataclass
class TraceTiming:
    """Timing data for different phases."""
    retrieval_ms: int | None = None
    documents_retrieved: int | None = None
    pubmed_ms: int | None = None
    pubmed_articles: int | None = None
    generation_ms: int | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass
class TraceData:
    """Complete trace data for a chat request."""
    trace_id: str = field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    workspace_id: str = ""
    user_id: str = ""
    conversation_id: str | None = None
    workflow: str = "simple_rag"
    status: str = "ok"
    query: str | None = None
    query_sha256: str = ""
    timing: TraceTiming = field(default_factory=TraceTiming)
    generation_model: str | None = None
    total_latency_ms: int = 0
    estimated_cost_usd: float | None = None
    error_type: str | None = None
    otel_trace_id: str | None = None
    otel_span_id: str | None = None
    fallback_reason: str | None = None
    pubmed_error_type: str | None = None


class TraceRecorder:
    """Records chat request traces to JSON log and optionally to database."""

    def __init__(self, db: Session | None = None):
        self.db = db
        self.settings = get_settings()
        self._log_prompts = self.settings.observability_log_prompts

    def record(self, trace: TraceData) -> None:
        """Emit trace to JSON log and persist to DB if available."""
        self._log_json(trace)
        if self.db is not None:
            self._persist(trace)

    def _log_json(self, trace: TraceData) -> None:
        """Emit structured JSON log line (redacts query by default)."""
        t = trace.timing or TraceTiming()
        log_data = {
            "trace_id": trace.trace_id,
            "otel_trace_id": trace.otel_trace_id,
            "otel_span_id": trace.otel_span_id,
            "timestamp": trace.timestamp.isoformat(),
            "workspace_id": trace.workspace_id,
            "user_id": trace.user_id,
            "conversation_id": trace.conversation_id,
            "workflow": trace.workflow,
            "status": trace.status,
            "query_sha256": trace.query_sha256,
            "retrieval": {
                "duration_ms": t.retrieval_ms,
                "documents_retrieved": t.documents_retrieved,
            },
            "pubmed": {
                "duration_ms": t.pubmed_ms,
                "articles_found": t.pubmed_articles,
            },
            "generation": {
                "model": trace.generation_model,
                "duration_ms": t.generation_ms,
                "input_tokens": t.input_tokens,
                "output_tokens": t.output_tokens,
            },
            "total_latency_ms": trace.total_latency_ms,
            "estimated_cost_usd": trace.estimated_cost_usd,
            "error_type": trace.error_type,
            "fallback_reason": trace.fallback_reason,
            "pubmed_error_type": trace.pubmed_error_type,
        }
        # Only include raw query if explicitly enabled
        if self._log_prompts and trace.query:
            log_data["query"] = trace.query
        logger.info(json.dumps(log_data, ensure_ascii=False))

    def _persist(self, trace: TraceData) -> None:
        """Persist trace to database (never breaks chat response on failure)."""
        t = trace.timing or TraceTiming()
        try:
            stmt = insert(RequestTrace).values(
                id=trace.trace_id,
                workspace_id=trace.workspace_id,
                user_id=trace.user_id,
                conversation_id=trace.conversation_id,
                workflow=trace.workflow,
                status=trace.status,
                query_sha256=trace.query_sha256,
                query=trace.query if self._log_prompts else None,
                retrieval_duration_ms=t.retrieval_ms,
                documents_retrieved=t.documents_retrieved,
                pubmed_duration_ms=t.pubmed_ms,
                pubmed_articles=t.pubmed_articles,
                generation_model=trace.generation_model,
                generation_duration_ms=t.generation_ms,
                input_tokens=t.input_tokens,
                output_tokens=t.output_tokens,
                total_latency_ms=trace.total_latency_ms,
                estimated_cost_usd=trace.estimated_cost_usd,
                error_type=trace.error_type,
                otel_trace_id=trace.otel_trace_id,
                otel_span_id=trace.otel_span_id,
                fallback_reason=trace.fallback_reason,
                pubmed_error_type=trace.pubmed_error_type,
            )
            self.db.execute(stmt)
            self.db.commit()
        except Exception as e:
            # Never break chat response due to telemetry failure
            self.db.rollback()
            logger.warning("Failed to persist request trace: %s", e)


def _hash_query(query: str) -> str:
    """Compute SHA-256 of the query for correlation without storing raw text."""
    return hashlib.sha256(query.encode("utf-8")).hexdigest()


@contextmanager
def record_chat_trace(
    workspace_id: str,
    user_id: str,
    question: str,
    db: Session | None = None,
    conversation_id: str | None = None,
    workflow: str = "simple_rag",
    generation_model: str | None = None,
) -> TraceData:
    """
    Context manager for recording a complete chat request trace.

    Usage:
        with record_chat_trace(ws_id, user_id, question, db) as trace:
            trace.timing.retrieval_ms = 240
            trace.timing.documents_retrieved = 5
            trace.timing.generation_ms = 850
            trace.timing.input_tokens = 1200
            trace.timing.output_tokens = 180
            trace.generation_model = "gemini-3.5-flash-lite"
            # trace.status, trace.workflow, trace.error_type can be modified
    """
    start = time.perf_counter()
    settings = get_settings()
    trace = TraceData(
        workspace_id=workspace_id,
        user_id=user_id,
        conversation_id=conversation_id,
        workflow=workflow,
        status="pending",
        query=question if settings.observability_log_prompts else None,
        query_sha256=_hash_query(question),
        generation_model=generation_model,
    )
    recorder = TraceRecorder(db)
    try:
        yield trace
        if trace.status == "pending":
            trace.status = "ok"
    except Exception as e:
        trace.status = "error"
        trace.error_type = type(e).__name__
        raise
    finally:
        trace.total_latency_ms = int((time.perf_counter() - start) * 1000)
        # Estimate cost if pricing is configured
        if (
            trace.timing.input_tokens is not None
            and trace.timing.output_tokens is not None
            and settings.observability_price_input_per_1m > 0
            and settings.observability_price_output_per_1m > 0
        ):
            trace.estimated_cost_usd = estimate_cost_usd(
                trace.timing.input_tokens,
                trace.timing.output_tokens,
                settings.observability_price_input_per_1m,
                settings.observability_price_output_per_1m,
            )
        recorder.record(trace)


def get_trace_recorder(db: Session | None = None) -> TraceRecorder:
    """Get a trace recorder instance."""
    return TraceRecorder(db)