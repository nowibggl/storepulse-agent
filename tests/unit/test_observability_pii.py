"""Unit tests for Structured JSON Logging, Intent vs. Outcome Capture, OTel Tracing & PII Redaction."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace

import pytest

from storepulse_agent.observability.logging import configure_structured_logging, get_logger
from storepulse_agent.observability.pii_redactor import PIIRedactor
from storepulse_agent.observability.telemetry_plugin import IntentOutcomeObservabilityPlugin
from storepulse_agent.observability.tracing import get_current_trace_context, get_tracer


def test_pii_redactor_scrubs_all_sensitive_entities() -> None:
    redactor = PIIRedactor(enable_cloud_dlp=False)
    raw = (
        "Escalate to maya.lin@northstar-retail.example or call 555-014-8821 "
        "(SSN 123-45-6789, badge EMP-784210)."
    )
    result = redactor.redact_text_with_report(raw)
    assert result.redactions_applied >= 4
    assert "maya.lin@northstar-retail.example" not in result.redacted_text
    assert "555-014-8821" not in result.redacted_text
    assert "123-45-6789" not in result.redacted_text
    assert "EMP-784210" not in result.redacted_text
    assert "[REDACTED_EMAIL]" in result.redacted_text
    assert "[REDACTED_PHONE]" in result.redacted_text
    assert "[REDACTED_SSN]" in result.redacted_text
    assert "[REDACTED_EMPLOYEE_ID]" in result.redacted_text


def test_structured_json_logging_injects_trace_id_and_redacts_pii() -> None:
    buf = io.StringIO()
    configure_structured_logging(level="INFO", stream=buf, force=True)
    logger = get_logger("storepulse.test")
    tracer = get_tracer("storepulse.test")

    with tracer.start_as_current_span("storepulse.test_span"):
        ctx = get_current_trace_context()
        logger.info(
            "demo_structured_event",
            store_id="STR-1042",
            note="Notify alex.rivera@northstar-retail.example at 555-014-8821",
        )

    raw_line = buf.getvalue().strip().splitlines()[-1]
    parsed = json.loads(raw_line)
    assert parsed["event"] == "demo_structured_event"
    assert parsed["store_id"] == "STR-1042"
    assert parsed["trace_id"] == ctx["trace_id"]
    assert parsed["trace_id"] != "0" * 32
    assert "alex.rivera@northstar-retail.example" not in parsed["note"]
    assert "[REDACTED_EMAIL]" in parsed["note"]


@pytest.mark.asyncio
async def test_telemetry_plugin_records_explicit_intent_and_outcome(store_director_ctx) -> None:
    plugin = IntentOutcomeObservabilityPlugin()
    tool = SimpleNamespace(name="fetch_inbound_freight_manifest")

    await plugin.before_tool_callback(
        tool=tool,
        tool_args={"store_id": "STR-1042", "contact": "alex.rivera@northstar-retail.example"},
        tool_context=store_director_ctx,
    )
    await plugin.after_tool_callback(
        tool=tool,
        tool_args={"store_id": "STR-1042"},
        tool_context=store_director_ctx,
        result={"status": "ok", "delayed_count": 1},
    )

    assert len(plugin.recorded_events) == 2
    intent_ev, outcome_ev = plugin.recorded_events
    assert intent_ev["event"] == "tool_execution_intent"
    assert intent_ev["phase"] == "intent"
    assert intent_ev["intended_args"]["contact"] == "[REDACTED_EMAIL]"
    assert outcome_ev["event"] == "tool_execution_outcome"
    assert outcome_ev["phase"] == "outcome"
    assert outcome_ev["actual_status"] == "ok"
    assert outcome_ev["intent_matched_outcome"] is True
    assert outcome_ev["duration_ms"] >= 0.0
