"""Observability layer for request tracing and optional OpenTelemetry."""

from app.observability.trace import TraceRecorder, get_trace_recorder, record_chat_trace
from app.observability.cost import estimate_cost_usd

__all__ = [
    "TraceRecorder",
    "get_trace_recorder",
    "record_chat_trace",
    "estimate_cost_usd",
]