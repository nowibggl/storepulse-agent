"""Structured JSON logging with automatic PII scrubbing and OTel trace injection.

Uses ``structlog`` when installed (with a zero-dependency Cloud-Logging-compatible
stdlib JSON formatter fallback) so every event across the agent emits machine-
parseable JSON containing ``severity``, ``timestamp``, ``trace_id``, ``span_id``,
and scrubbed metadata — never raw ``print()`` calls.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any, TextIO

from storepulse_agent.config.settings import get_settings
from storepulse_agent.observability.pii_redactor import get_pii_redactor
from storepulse_agent.observability.tracing import get_current_trace_context

_LOGGING_CONFIGURED = False


def _inject_trace_and_severity(
    _: Any, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Structlog processor injecting GCP Cloud Logging severity & OTel trace IDs."""
    event_dict.setdefault("severity", method_name.upper())
    trace_ctx = get_current_trace_context()
    event_dict.setdefault("trace_id", trace_ctx["trace_id"])
    event_dict.setdefault("span_id", trace_ctx["span_id"])
    return event_dict


def _redact_pii_processor(
    _: Any, __: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Structlog processor actively scrubbing PII before any log line is emitted."""
    redactor = get_pii_redactor()
    return redactor.redact_payload(event_dict)


class _StdlibJsonLogger:
    """Structured JSON logger wrapper used if structlog is not installed."""

    def __init__(self, name: str) -> None:
        self._logger = logging.getLogger(name)

    def _emit(self, level: int, severity: str, event: str, **kwargs: Any) -> None:
        redactor = get_pii_redactor()
        trace_ctx = get_current_trace_context()
        record: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "severity": severity,
            "logger": self._logger.name,
            "event": event,
            "trace_id": trace_ctx["trace_id"],
            "span_id": trace_ctx["span_id"],
            **kwargs,
        }
        scrubbed = redactor.redact_payload(record)
        self._logger.log(level, json.dumps(scrubbed, default=str, sort_keys=True))

    def info(self, event: str, **kwargs: Any) -> None:
        self._emit(logging.INFO, "INFO", event, **kwargs)

    def warning(self, event: str, **kwargs: Any) -> None:
        self._emit(logging.WARNING, "WARNING", event, **kwargs)

    def error(self, event: str, **kwargs: Any) -> None:
        self._emit(logging.ERROR, "ERROR", event, **kwargs)

    def debug(self, event: str, **kwargs: Any) -> None:
        self._emit(logging.DEBUG, "DEBUG", event, **kwargs)


def configure_structured_logging(
    *,
    level: str | None = None,
    stream: TextIO | None = None,
    force: bool = False,
) -> None:
    """Configures process-wide structured JSON logging with PII scrubbing."""
    global _LOGGING_CONFIGURED
    if _LOGGING_CONFIGURED and not force:
        return

    log_level_name = (level or get_settings().log_level).upper()
    log_level = getattr(logging, log_level_name, logging.INFO)
    target_stream = stream or sys.stdout

    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    if force:
        root_logger.handlers.clear()
    if not root_logger.handlers:
        handler = logging.StreamHandler(target_stream)
        handler.setFormatter(logging.Formatter("%(message)s"))
        root_logger.addHandler(handler)

    try:
        import structlog  # type: ignore[import-untyped]

        structlog.configure(
            processors=[
                structlog.contextvars.merge_contextvars,
                structlog.processors.TimeStamper(fmt="iso", utc=True),
                structlog.processors.add_log_level,
                _inject_trace_and_severity,
                _redact_pii_processor,
                structlog.processors.format_exc_info,
                structlog.processors.JSONRenderer(sort_keys=True),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(log_level),
            logger_factory=structlog.PrintLoggerFactory(file=target_stream),
            cache_logger_on_first_use=False,
        )
    except ImportError:
        pass

    _LOGGING_CONFIGURED = True


def get_logger(name: str) -> Any:
    """Returns a configured structured JSON logger."""
    configure_structured_logging()
    try:
        import structlog  # type: ignore[import-untyped]

        return structlog.get_logger(name)
    except ImportError:
        return _StdlibJsonLogger(name)
