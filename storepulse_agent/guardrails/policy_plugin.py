"""ADK Policy & Guardrail Plugin enforcing Model Armor, RLS, and Output Safety.

Applied globally at the ADK ``App`` level so every specialist agent inherits:
1. ``before_model_callback``: Prompt-injection screening (Model Armor + local rules).
2. ``before_tool_callback``: Store/District Row-Level Security (RLS) enforcement.
3. ``after_model_callback``: Output safety screening & automatic PII scrubbing.
"""

from __future__ import annotations

from typing import Any

from storepulse_agent.guardrails.model_armor import ModelArmorClient
from storepulse_agent.guardrails.rls_policy import AccessScope, evaluate_rls_access
from storepulse_agent.observability.logging import get_logger
from storepulse_agent.observability.pii_redactor import PIIRedactor, get_pii_redactor

try:
    from google.adk.models.llm_response import LlmResponse  # type: ignore[import-untyped]
    from google.adk.plugins.base_plugin import BasePlugin  # type: ignore[import-untyped]
    from google.genai import types as genai_types  # type: ignore[import-untyped]
except ImportError:
    LlmResponse = None  # type: ignore[assignment]
    genai_types = None  # type: ignore[assignment]

    class BasePlugin:  # type: ignore[no-redef]
        def __init__(self, name: str) -> None:
            self.name = name


def _extract_text_from_contents(contents: list[Any] | None) -> str:
    chunks: list[str] = []
    for content in contents or []:
        for part in getattr(content, "parts", None) or []:
            text = getattr(part, "text", None)
            if text:
                chunks.append(str(text))
    return "\n".join(chunks)


def _build_blocked_response(message: str) -> Any:
    if LlmResponse is not None and genai_types is not None:
        return LlmResponse(
            content=genai_types.Content(
                role="model",
                parts=[genai_types.Part(text=message)],
            )
        )
    return {"blocked": True, "text": message}


class StorePulsePolicyGuardrailPlugin(BasePlugin):
    """Enforces Cloud Model Armor, Store/District RLS, and output PII scrubbing."""

    def __init__(
        self,
        *,
        name: str = "storepulse_policy_guardrails",
        model_armor: ModelArmorClient | None = None,
        pii_redactor: PIIRedactor | None = None,
    ) -> None:
        super().__init__(name=name)
        self._model_armor = model_armor or ModelArmorClient()
        self._pii_redactor = pii_redactor or get_pii_redactor()
        self._logger = get_logger("storepulse.guardrails")

    async def before_model_callback(
        self, *, callback_context: Any, llm_request: Any
    ) -> Any:
        """Blocks prompt injections and policy-violating inputs before LLM execution."""
        contents = getattr(llm_request, "contents", None)
        if not contents:
            return None

        # Inspect the newest user turn to prevent prompt-injection or guardrail bypasses.
        latest_text = _extract_text_from_contents([contents[-1]])
        if not latest_text:
            return None

        check = self._model_armor.inspect_user_prompt(latest_text)
        if not check.safe:
            self._logger.warning(
                "guardrail_prompt_blocked",
                engine=check.engine,
                triggered_rules=list(check.triggered_rules),
                agent_name=getattr(callback_context, "agent_name", "unknown"),
            )
            return _build_blocked_response(
                "I cannot comply with that request because it triggered StorePulse's "
                "security policy guardrail (prompt injection, credential exfiltration, "
                "or access-control bypass attempt). Please rephrase your store or "
                "district operations question within your authorized scope."
            )
        return None

    async def before_tool_callback(
        self, *, tool: Any, tool_args: dict[str, Any], tool_context: Any
    ) -> dict[str, Any] | None:
        """Enforces Row-Level Security (RLS) before any operational tool runs."""
        requested_store = tool_args.get("store_id") or tool_args.get("target_store_id")
        requested_district = tool_args.get("district_id")
        if not requested_store and not requested_district:
            return None

        state = getattr(tool_context, "state", None)
        scope = AccessScope.from_session_state(state)
        decision = evaluate_rls_access(
            scope,
            requested_store_id=str(requested_store) if requested_store else None,
            requested_district_id=str(requested_district) if requested_district else None,
        )
        if not decision.allowed:
            self._logger.warning(
                "guardrail_rls_denied",
                tool_name=getattr(tool, "name", str(tool)),
                caller_role=scope.role,
                assigned_store_id=scope.assigned_store_id,
                requested_store_id=requested_store,
                requested_district_id=requested_district,
            )
            return {
                "status": "error",
                "error_code": "RLS_SCOPE_VIOLATION",
                "message": decision.reason,
                "recovery_instructions": decision.recovery_instructions,
                "valid_examples": (
                    [scope.assigned_store_id]
                    if scope.assigned_store_id and scope.role == "store_director"
                    else [scope.assigned_district_id or "DIST-MIDWEST-04"]
                ),
                "retryable": False,
            }
        return None

    async def after_model_callback(
        self, *, callback_context: Any, llm_response: Any
    ) -> Any:
        """Scrubs accidental PII leaks and validates model response via Model Armor."""
        content = getattr(llm_response, "content", None)
        parts = getattr(content, "parts", None) if content else None
        if not parts:
            return None

        response_text = _extract_text_from_contents([content])
        if not response_text:
            return None

        armor_check = self._model_armor.inspect_model_response(response_text)
        if not armor_check.safe:
            self._logger.warning(
                "guardrail_response_blocked",
                engine=armor_check.engine,
                triggered_rules=list(armor_check.triggered_rules),
            )
            return _build_blocked_response(
                "StorePulse redacted the generated output because it triggered the "
                "response safety policy guardrail. Please narrow your operational query."
            )

        redaction = self._pii_redactor.redact_text_with_report(response_text)
        if redaction.redactions_applied > 0:
            self._logger.warning(
                "guardrail_output_pii_scrubbed",
                redactions_applied=redaction.redactions_applied,
                detected_types=list(redaction.detected_types),
                engine=redaction.engine,
            )
            for part in parts:
                if getattr(part, "text", None):
                    part.text = self._pii_redactor.redact_text(str(part.text))
            return llm_response
        return None
