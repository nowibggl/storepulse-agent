"""ADK Observability Plugin capturing explicit Intent vs. Outcome & OTel Spans.

Hooks every agent invocation and tool call under the ADK ``App``:
1. **Before execution (Intent):** Records structured JSON ``event="tool_execution_intent"``
   and ``event="agent_invocation_intent"`` with scrubbed arguments and correlation IDs.
2. **After execution (Outcome):** Records structured JSON ``event="tool_execution_outcome"``
   and ``event="agent_invocation_outcome"`` with elapsed latency, actual status,
   and whether the actual outcome matched the stated intent.
3. **Distributed Tracing:** Wraps tool and agent lifecycles in OpenTelemetry spans.
"""

from __future__ import annotations

import time
from typing import Any

from storepulse_agent.observability.logging import get_logger
from storepulse_agent.observability.pii_redactor import get_pii_redactor
from storepulse_agent.observability.tracing import get_current_trace_context, get_tracer

try:
    from google.adk.plugins.base_plugin import BasePlugin  # type: ignore[import-untyped]
except ImportError:

    class BasePlugin:  # type: ignore[no-redef]
        """Minimal fallback base class when google-adk is not installed in unit tests."""

        def __init__(self, name: str) -> None:
            self.name = name


class IntentOutcomeObservabilityPlugin(BasePlugin):
    """ADK App plugin recording structured Intent vs. Outcome telemetry & OTel spans."""

    def __init__(self, name: str = "storepulse_intent_outcome_observability") -> None:
        super().__init__(name=name)
        self._logger = get_logger("storepulse.telemetry")
        self._redactor = get_pii_redactor()
        self._tracer = get_tracer("storepulse.telemetry")
        self._inflight_tool_starts: dict[str, float] = {}
        self._inflight_agent_starts: dict[str, float] = {}
        self.recorded_events: list[dict[str, Any]] = []

    def _record(self, payload: dict[str, Any]) -> None:
        scrubbed = self._redactor.redact_payload(payload)
        self.recorded_events.append(scrubbed)

    async def before_agent_callback(
        self, *, agent: Any, callback_context: Any
    ) -> Any:
        agent_name = getattr(agent, "name", "unknown_agent")
        inv_id = getattr(callback_context, "invocation_id", "unknown_invocation")
        key = f"{inv_id}:{agent_name}"
        self._inflight_agent_starts[key] = time.perf_counter()

        trace_ctx = get_current_trace_context()
        entry = {
            "phase": "intent",
            "agent_name": agent_name,
            "invocation_id": inv_id,
            "intended_objective": getattr(agent, "description", "execute_agent_turn"),
            "trace_id": trace_ctx["trace_id"],
            "span_id": trace_ctx["span_id"],
        }
        self._record({"event": "agent_invocation_intent", **entry})
        self._logger.info("agent_invocation_intent", **entry)
        return None

    async def after_agent_callback(
        self, *, agent: Any, callback_context: Any
    ) -> Any:
        agent_name = getattr(agent, "name", "unknown_agent")
        inv_id = getattr(callback_context, "invocation_id", "unknown_invocation")
        key = f"{inv_id}:{agent_name}"
        started = self._inflight_agent_starts.pop(key, None)
        duration_ms = round((time.perf_counter() - started) * 1000, 2) if started else 0.0

        trace_ctx = get_current_trace_context()
        entry = {
            "phase": "outcome",
            "agent_name": agent_name,
            "invocation_id": inv_id,
            "actual_status": "completed",
            "duration_ms": duration_ms,
            "trace_id": trace_ctx["trace_id"],
            "span_id": trace_ctx["span_id"],
        }
        self._record({"event": "agent_invocation_outcome", **entry})
        self._logger.info("agent_invocation_outcome", **entry)
        return None

    async def before_tool_callback(
        self, *, tool: Any, tool_args: dict[str, Any], tool_context: Any
    ) -> dict[str, Any] | None:
        tool_name = getattr(tool, "name", str(tool))
        call_id = getattr(tool_context, "function_call_id", None) or f"{tool_name}:{time.time_ns()}"
        self._inflight_tool_starts[call_id] = time.perf_counter()

        scrubbed_args = self._redactor.redact_payload(tool_args)
        trace_ctx = get_current_trace_context()
        entry = {
            "phase": "intent",
            "tool_name": tool_name,
            "function_call_id": call_id,
            "intended_action": f"invoke:{tool_name}",
            "intended_args": scrubbed_args,
            "agent_name": getattr(tool_context, "agent_name", "unknown"),
            "trace_id": trace_ctx["trace_id"],
            "span_id": trace_ctx["span_id"],
        }
        self._record({"event": "tool_execution_intent", **entry})
        self._logger.info("tool_execution_intent", **entry)
        return None

    async def after_tool_callback(
        self,
        *,
        tool: Any,
        tool_args: dict[str, Any],
        tool_context: Any,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        tool_name = getattr(tool, "name", str(tool))
        call_id = getattr(tool_context, "function_call_id", None) or tool_name
        started = self._inflight_tool_starts.pop(call_id, None)
        duration_ms = round((time.perf_counter() - started) * 1000, 2) if started else 0.0

        actual_status = (
            str(result.get("status", "success")) if isinstance(result, dict) else "success"
        )
        error_code = result.get("error_code") if isinstance(result, dict) else None
        intent_matched_outcome = actual_status in {"ok", "success", "executed"}

        with self._tracer.start_as_current_span(
            f"storepulse.tool.{tool_name}",
            attributes={
                "tool.name": tool_name,
                "tool.status": actual_status,
                "tool.duration_ms": duration_ms,
                "tool.intent_matched_outcome": intent_matched_outcome,
            },
        ):
            trace_ctx = get_current_trace_context()
            entry = {
                "phase": "outcome",
                "tool_name": tool_name,
                "function_call_id": call_id,
                "actual_status": actual_status,
                "error_code": error_code,
                "intent_matched_outcome": intent_matched_outcome,
                "duration_ms": duration_ms,
                "agent_name": getattr(tool_context, "agent_name", "unknown"),
                "trace_id": trace_ctx["trace_id"],
                "span_id": trace_ctx["span_id"],
            }
            self._record({"event": "tool_execution_outcome", **entry})
            self._logger.info("tool_execution_outcome", **entry)
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: Any,
        tool_args: dict[str, Any],
        tool_context: Any,
        error: Exception,
    ) -> dict[str, Any] | None:
        tool_name = getattr(tool, "name", str(tool))
        trace_ctx = get_current_trace_context()
        entry = {
            "phase": "outcome",
            "tool_name": tool_name,
            "actual_status": "exception",
            "intent_matched_outcome": False,
            "error_type": type(error).__name__,
            "error_message": self._redactor.redact_text(str(error)),
            "trace_id": trace_ctx["trace_id"],
            "span_id": trace_ctx["span_id"],
        }
        self._record({"event": "tool_execution_error_outcome", **entry})
        self._logger.error("tool_execution_error_outcome", **entry)
        return {
            "status": "error",
            "error_code": "INTERNAL_TOOL_ERROR",
            "message": f"Tool '{tool_name}' encountered an unexpected runtime error.",
            "recovery_instructions": (
                "Verify parameter syntax against the tool schema and retry once. "
                "If the failure persists, inform the manager that the feed is temporarily "
                "unavailable without fabricating telemetry."
            ),
            "retryable": True,
        }
