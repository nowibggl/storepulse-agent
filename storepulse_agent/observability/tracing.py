"""Distributed tracing configuration using OpenTelemetry & Google Cloud Trace.

Links every user query through coordinator routing, parallel signal fetching,
Pro root-cause synthesis, guardrail checks, and HITL tool execution under one
correlated trace ID. Supports Google Cloud Trace, OTLP HTTP, and console/in-memory
exporters for seamless local testing and production observability.
"""

from __future__ import annotations

import secrets
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator

from storepulse_agent.config.settings import get_settings

_FALLBACK_TRACE_ID: ContextVar[str] = ContextVar("storepulse_trace_id", default="")
_FALLBACK_SPAN_ID: ContextVar[str] = ContextVar("storepulse_span_id", default="")
_TRACING_CONFIGURED = False


class _FallbackSpan:
    """Lightweight span fallback used only when OpenTelemetry SDK is unavailable."""

    def __init__(self, name: str, attributes: dict[str, Any] | None = None) -> None:
        self.name = name
        self.attributes: dict[str, Any] = dict(attributes or {})
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.status_ok = True

    def set_attribute(self, key: str, value: Any) -> None:
        self.attributes[key] = value

    def add_event(self, name: str, attributes: dict[str, Any] | None = None) -> None:
        self.events.append((name, dict(attributes or {})))

    def record_exception(self, exc: BaseException) -> None:
        self.status_ok = False
        self.attributes["error.type"] = type(exc).__name__
        self.attributes["error.message"] = str(exc)


class _FallbackTracer:
    """Context-managed fallback tracer preserving W3C-like hex trace/span IDs."""

    @contextmanager
    def start_as_current_span(
        self, name: str, attributes: dict[str, Any] | None = None
    ) -> Iterator[_FallbackSpan]:
        prev_trace = _FALLBACK_TRACE_ID.get()
        prev_span = _FALLBACK_SPAN_ID.get()
        trace_id = prev_trace or secrets.token_hex(16)
        span_id = secrets.token_hex(8)
        t_tok = _FALLBACK_TRACE_ID.set(trace_id)
        s_tok = _FALLBACK_SPAN_ID.set(span_id)
        span = _FallbackSpan(name, attributes)
        try:
            yield span
        finally:
            _FALLBACK_TRACE_ID.reset(t_tok)
            _FALLBACK_SPAN_ID.reset(s_tok)


def configure_tracing(
    *,
    service_name: str | None = None,
    exporter_mode: str | None = None,
    otlp_endpoint: str | None = None,
    force: bool = False,
) -> Any:
    """Configures the global OpenTelemetry TracerProvider.

    Args:
        service_name: Logical service name attached to every exported span.
        exporter_mode: One of ``gcp_trace``, ``otlp``, ``console``, or ``none``.
        otlp_endpoint: Collector URL when ``exporter_mode="otlp"``.
        force: Reconfigure even if previously initialized.
    """
    global _TRACING_CONFIGURED
    if _TRACING_CONFIGURED and not force:
        return get_tracer(service_name or get_settings().otel_service_name)

    settings = get_settings()
    svc = service_name or settings.otel_service_name
    mode = (exporter_mode or settings.otel_exporter_mode).lower()
    endpoint = otlp_endpoint or settings.otel_otlp_endpoint

    try:
        from opentelemetry import trace  # type: ignore[import-untyped]
        from opentelemetry.sdk.resources import Resource  # type: ignore[import-untyped]
        from opentelemetry.sdk.trace import TracerProvider  # type: ignore[import-untyped]
        from opentelemetry.sdk.trace.export import (  # type: ignore[import-untyped]
            BatchSpanProcessor,
            ConsoleSpanExporter,
            SimpleSpanProcessor,
        )

        resource = Resource.create(
            {
                "service.name": svc,
                "service.namespace": "northstar-retail-ops",
                "deployment.environment": settings.environment,
            }
        )
        provider = TracerProvider(resource=resource)

        if mode == "gcp_trace" and settings.gcp_project_id:
            from opentelemetry.exporter.cloud_trace import (  # type: ignore[import-untyped]
                CloudTraceSpanExporter,
            )

            provider.add_span_processor(
                BatchSpanProcessor(CloudTraceSpanExporter(project_id=settings.gcp_project_id))
            )
        elif mode == "otlp" and endpoint:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (  # type: ignore[import-untyped]
                OTLPSpanExporter,
            )

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        elif mode == "console":
            provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))

        trace.set_tracer_provider(provider)
        _TRACING_CONFIGURED = True
        return trace.get_tracer(svc)
    except ImportError:
        _TRACING_CONFIGURED = True
        return _FallbackTracer()


def get_tracer(name: str = "storepulse-ai-agent") -> Any:
    """Returns an OpenTelemetry Tracer (or context-preserving fallback tracer)."""
    try:
        from opentelemetry import trace  # type: ignore[import-untyped]

        return trace.get_tracer(name)
    except ImportError:
        return _FallbackTracer()


def get_current_trace_context() -> dict[str, str]:
    """Extracts active W3C ``trace_id`` and ``span_id`` for log correlation."""
    try:
        from opentelemetry import trace  # type: ignore[import-untyped]

        span = trace.get_current_span()
        ctx = span.get_span_context()
        if ctx and ctx.is_valid:
            return {
                "trace_id": format(ctx.trace_id, "032x"),
                "span_id": format(ctx.span_id, "016x"),
            }
    except ImportError:
        pass

    trace_id = _FALLBACK_TRACE_ID.get()
    span_id = _FALLBACK_SPAN_ID.get()
    if trace_id:
        return {"trace_id": trace_id, "span_id": span_id or "0000000000000000"}
    return {"trace_id": "0" * 32, "span_id": "0" * 16}
