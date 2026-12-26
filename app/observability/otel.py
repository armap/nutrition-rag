"""Optional OpenTelemetry initialization for vendor-neutral tracing."""

import logging
import os
import warnings
from contextlib import contextmanager
from typing import Any, Generator

logger = logging.getLogger(__name__)

_otel_initialized = False


def is_otel_enabled() -> bool:
    """Check if OpenTelemetry is enabled via environment."""
    return os.getenv("OTEL_ENABLED", "false").lower() == "true"


def init_otel(service_name: str | None = None) -> bool:
    """
    Initialize OpenTelemetry SDK with OTLP exporter if enabled.

    Returns True if OTel was initialized, False if disabled or failed.
    Safe to call multiple times; only initializes once.
    """
    global _otel_initialized

    if _otel_initialized:
        return True

    if not is_otel_enabled():
        return False

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        service = service_name or os.getenv("OTEL_SERVICE_NAME", "nutrition-rag-api")
        resource = Resource.create({"service.name": service})

        provider = TracerProvider(resource=resource)
        trace.set_tracer_provider(provider)

        endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
        if endpoint:
            exporter = OTLPSpanExporter(endpoint=endpoint, insecure=True)
            provider.add_span_processor(BatchSpanProcessor(exporter))
        else:
            warnings.warn(
                "OTEL_ENABLED=true but OTEL_EXPORTER_OTLP_ENDPOINT not set; traces will not be exported",
                RuntimeWarning,
            )

        # Auto-instrument FastAPI
        FastAPIInstrumentor.instrument()

        _otel_initialized = True
        logger.info(f"OpenTelemetry initialized for service '{service}'")
        return True

    except ImportError as e:
        warnings.warn(
            f"OpenTelemetry dependencies not installed; install with 'pip install .[observability]': {e}",
            RuntimeWarning,
        )
        return False
    except Exception as e:
        warnings.warn(f"Failed to initialize OpenTelemetry: {e}", RuntimeWarning)
        return False


@contextmanager
def chat_spans(
    workspace_id: str,
    user_id: str,
    trace_id: str,
    workflow: str = "simple_rag",
) -> Generator[dict[str, Any], None, None]:
    """
    Create OTel spans for chat request phases.

    Returns a dict of span names -> span objects that can be used to set attributes.
    If OTel is not enabled, yields empty dict and does nothing.

    Usage:
        with chat_spans(ws, user, trace_id) as spans:
            spans["retrieval"].set_attribute("documents_retrieved", 5)
    """
    if not _otel_initialized or not is_otel_enabled():
        yield {}
        return

    try:
        from opentelemetry import trace
        from opentelemetry.trace import Status, StatusCode

        tracer = trace.get_tracer("nutrition-rag")
        spans = {}

        with tracer.start_as_current_span("chat.request") as parent_span:
            parent_span.set_attribute("workspace.id", workspace_id)
            parent_span.set_attribute("user.id", user_id)
            parent_span.set_attribute("chat.trace_id", trace_id)
            parent_span.set_attribute("chat.workflow", workflow)

            # Create child spans for each phase
            phase_names = ["retrieval", "pubmed", "generation", "persistence"]
            child_spans = {}
            for phase in phase_names:
                child_spans[phase] = tracer.start_span(f"chat.{phase}")

            spans = child_spans
            try:
                yield spans
                parent_span.set_status(Status(StatusCode.OK))
            except Exception as e:
                parent_span.set_status(Status(StatusCode.ERROR, str(e)))
                raise
            finally:
                for span in child_spans.values():
                    span.end()

    except ImportError:
        yield {}
    except Exception:
        # Never break chat response due to OTel issues
        yield {}


def set_span_attributes(span: Any, **attrs: Any) -> None:
    """Safely set attributes on a span if it exists."""
    if span is not None:
        try:
            for k, v in attrs.items():
                if v is not None:
                    span.set_attribute(k, v)
        except Exception:
            pass