"""Optional OpenTelemetry initialization and scoped phase spans.

Only enabled when ``OTEL_ENABLED=true`` and an OTLP endpoint is configured.
Phase spans are nested under the currently active span (HTTP span from
FastAPI instrumentation or the enclosing ``chat.request`` span) and never
swallow application exceptions.
"""

import logging
import os
import warnings
from contextlib import contextmanager
from typing import Any, Generator

logger = logging.getLogger(__name__)

_otel_initialized = False
_otel_instrumentor: Any = None


def is_otel_enabled() -> bool:
    """Check if OpenTelemetry is enabled via environment."""
    return os.getenv("OTEL_ENABLED", "false").lower() == "true"


def otlp_endpoint() -> str | None:
    """Return the configured OTLP traces or generic endpoint."""
    return (
        os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
        or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    )


def _bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_headers(value: str | None) -> dict[str, str]:
    """Parse OTEL_EXPORTER_OTLP_HEADERS-style comma-separated key=value pairs."""
    headers: dict[str, str] = {}
    for pair in (value or "").split(","):
        pair = pair.strip()
        if not pair or "=" not in pair:
            continue
        key, val = pair.split("=", 1)
        if key.strip():
            headers[key.strip()] = val.strip()
    return headers


def _resource_attributes(service_name: str | None) -> dict[str, str]:
    # Explicit OTEL_SERVICE_NAME wins over the application's display name so
    # resource attributes match the documented service.name in Grafana/Tempo.
    service = os.getenv("OTEL_SERVICE_NAME") or service_name or "nutrition-rag-api"
    attrs = {"service.name": service, "service.version": "0.1.0"}
    app_env = os.getenv("APP_ENV")
    if app_env:
        attrs["deployment.environment.name"] = app_env
    return attrs


def _make_exporter(endpoint: str) -> Any:
    """Build an OTLP span exporter honoring standard OTel environment variables."""
    protocol = os.getenv("OTEL_EXPORTER_OTLP_PROTOCOL", "grpc").strip().lower()
    headers = _parse_headers(
        os.getenv("OTEL_EXPORTER_OTLP_TRACES_HEADERS")
        or os.getenv("OTEL_EXPORTER_OTLP_HEADERS")
    )
    timeout = os.getenv("OTEL_EXPORTER_OTLP_TRACES_TIMEOUT") or os.getenv("OTEL_EXPORTER_OTLP_TIMEOUT")
    timeout_kwargs: dict[str, Any] = {"timeout": int(timeout)} if timeout and timeout.isdigit() else {}

    if protocol in {"grpc", ""}:
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

        insecure = _bool_env("OTEL_EXPORTER_OTLP_TRACES_INSECURE")
        if not os.getenv("OTEL_EXPORTER_OTLP_TRACES_INSECURE") and not os.getenv("OTEL_EXPORTER_OTLP_INSECURE"):
            insecure = endpoint.startswith("http://")
        return OTLPSpanExporter(endpoint=endpoint, insecure=insecure, headers=headers or None, **timeout_kwargs)

    if protocol in {"http/protobuf", "http"}:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        traces_endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
        if not traces_endpoint:
            endpoint = endpoint.rstrip("/") + "/v1/traces"
        return OTLPSpanExporter(endpoint=endpoint, headers=headers or None, **timeout_kwargs)

    raise ValueError(f"Unsupported OTEL_EXPORTER_OTLP_PROTOCOL: {protocol!r}")


def init_otel(app: Any = None, service_name: str | None = None, *, exporter: Any = None) -> bool:
    """Initialize the OpenTelemetry SDK and instrument ``app`` if enabled.

    Returns True if OTel was initialized, False if disabled or misconfigured.
    Safe to call multiple times; only initializes once. An explicit ``exporter``
    overrides the OTLP exporter (used by deterministic tests and custom backends).
    """
    global _otel_initialized, _otel_instrumentor

    if _otel_initialized:
        return True

    if not is_otel_enabled():
        return False

    endpoint = otlp_endpoint()
    if exporter is None and not endpoint:
        warnings.warn(
            "OTEL_ENABLED=true but no OTLP endpoint configured; OpenTelemetry disabled",
            RuntimeWarning,
            stacklevel=2,
        )
        return False

    try:
        from opentelemetry import trace
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor

        provider = TracerProvider(resource=Resource.create(_resource_attributes(service_name)))
        span_exporter = exporter if exporter is not None else _make_exporter(endpoint)
        processor = (
            SimpleSpanProcessor(span_exporter)
            if exporter is not None
            else BatchSpanProcessor(span_exporter)
        )
        provider.add_span_processor(processor)
        trace.set_tracer_provider(provider)

        if app is not None:
            FastAPIInstrumentor.instrument_app(app, excluded_urls="/health")
            _otel_instrumentor = FastAPIInstrumentor

        _otel_initialized = True
        logger.info("OpenTelemetry initialized for service '%s'", _resource_attributes(service_name)["service.name"])
        return True

    except ImportError as e:
        warnings.warn(
            f"OpenTelemetry dependencies not installed; install the [observability] extra: {e}",
            RuntimeWarning,
            stacklevel=2,
        )
        return False
    except Exception as e:
        warnings.warn(f"Failed to initialize OpenTelemetry: {e}", RuntimeWarning, stacklevel=2)
        return False


def is_active() -> bool:
    """Whether initialized OTel spans should be emitted in this process."""
    return _otel_initialized and is_otel_enabled()


def force_flush(timeout_millis: int = 10_000) -> bool:
    """Flush pending spans before a short-lived process exits.

    ``BatchSpanProcessor`` exports asynchronously (default 5s delay), so CLI runs
    such as ``python -m harness run`` must flush explicitly or their final spans
    can be dropped on interpreter exit.
    """
    if not is_active():
        return False
    try:
        from opentelemetry import trace

        return bool(trace.get_tracer_provider().force_flush(timeout_millis=timeout_millis))
    except Exception:
        return False


def span_context_ids() -> tuple[str | None, str | None]:
    """Return W3C (trace_id, span_id) of the active span, or (None, None)."""
    if not is_active():
        return None, None
    try:
        from opentelemetry import trace
        from opentelemetry.trace import format_span_id, format_trace_id

        ctx = trace.get_current_span().get_span_context()
        if not ctx or not ctx.is_valid:
            return None, None
        return format_trace_id(ctx.trace_id), format_span_id(ctx.span_id)
    except Exception:
        return None, None


def set_span_attributes(span: Any, **attrs: Any) -> None:
    """Safely set non-None attributes on a span if it exists."""
    if span is not None:
        try:
            for key, value in attrs.items():
                if value is not None:
                    span.set_attribute(key, value)
        except Exception:
            pass


def add_span_event(span: Any, name: str, **attrs: Any) -> None:
    """Safely add an event to a span if it exists."""
    if span is not None:
        try:
            span.add_event(name, attributes={k: v for k, v in attrs.items() if v is not None})
        except Exception:
            pass


@contextmanager
def phase_span(name: str, **attrs: Any) -> Generator[Any, None, None]:
    """Run a block inside a span nested under the active span.

    Yields ``None`` when OTel is disabled. Application exceptions are recorded on
    the span and always re-raised; ``error.type`` carries only the exception class
    name so raw error messages never leak into telemetry.
    """
    if not is_active():
        yield None
        return

    try:
        from opentelemetry import trace
        from opentelemetry.trace import Status, StatusCode
    except ImportError:
        yield None
        return

    span = trace.get_tracer("nutrition-rag").start_span(name)
    set_span_attributes(span, **attrs)
    try:
        with trace.use_span(span, end_on_exit=False):
            yield span
    except Exception as exc:
        error_type = type(exc).__name__
        span.set_status(Status(StatusCode.ERROR, error_type))
        span.set_attribute("error.type", error_type)
        span.add_event("exception", {"exception.type": error_type})
        raise
    finally:
        span.end()
