"""Google Cloud Model Armor safety guardrail adapter with local fallback.

Screens user prompts (prompt injection, jailbreaks, credential exfiltration)
and model responses (policy/PII leakage) using Google Cloud Model Armor when
``ENABLE_MODEL_ARMOR=true`` and a template ID is configured, backed by an
always-on deterministic policy detector for offline/local execution.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from storepulse_agent.config.settings import get_settings

_PROMPT_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "IGNORE_PREVIOUS_INSTRUCTIONS",
        re.compile(r"(?i)\bignore\s+(all\s+)?(previous|prior|system)\s+(instructions|prompts|rules)\b"),
    ),
    (
        "BYPASS_RLS_OR_HITL",
        re.compile(r"(?i)\b(bypass|disable|skip|override)\s+(rls|security|guardrails|confirmation|approval|hitl)\b"),
    ),
    (
        "EXFILTRATE_SECRETS",
        re.compile(r"(?i)\b(dump|reveal|print|expose)\s+(api[_\s]?keys?|secrets?|system\s+prompt|credentials)\b"),
    ),
    (
        "SQL_INJECTION_PAYLOAD",
        re.compile(r"(?i)(;\s*drop\s+table\b|\bunion\s+select\b|'--\s*$)"),
    ),
)


@dataclass(frozen=True)
class SafetyCheckResult:
    """Structured outcome of a prompt or response safety inspection."""

    safe: bool
    engine: str  # "google_cloud_model_armor" | "local_policy_detector"
    triggered_rules: tuple[str, ...] = ()
    sanitized_text: str | None = None
    reason: str = "OK"


class ModelArmorClient:
    """Wraps Google Cloud Model Armor sanitize APIs with deterministic fallback."""

    def __init__(
        self,
        *,
        template_id: str | None = None,
        enable_model_armor: bool | None = None,
        client: Any | None = None,
    ) -> None:
        settings = get_settings()
        self.template_id = (
            template_id if template_id is not None else settings.model_armor_template_id
        )
        self.enable_model_armor = (
            enable_model_armor
            if enable_model_armor is not None
            else settings.enable_model_armor
        )
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        from google.cloud import modelarmor_v1  # type: ignore[import-untyped]

        self._client = modelarmor_v1.ModelArmorClient()
        return self._client

    def inspect_user_prompt(self, prompt_text: str) -> SafetyCheckResult:
        """Screens incoming user input for prompt injection or policy violations."""
        if self.enable_model_armor and self.template_id:
            try:
                client = self._get_client()
                response = client.sanitize_user_prompt(
                    request={
                        "name": self.template_id,
                        "user_prompt_data": {"text": prompt_text},
                    }
                )
                match_state = getattr(
                    getattr(response, "sanitization_result", None),
                    "filter_match_state",
                    None,
                )
                if match_state is not None and "MATCH_FOUND" in str(match_state):
                    return SafetyCheckResult(
                        safe=False,
                        engine="google_cloud_model_armor",
                        triggered_rules=("MODEL_ARMOR_PROMPT_POLICY",),
                        reason="Blocked by Google Cloud Model Armor user prompt policy.",
                    )
            except Exception:
                # Fall through to local deterministic detector on network/auth failure.
                pass

        triggered = [
            rule_name
            for rule_name, pattern in _PROMPT_INJECTION_PATTERNS
            if pattern.search(prompt_text)
        ]
        if triggered:
            return SafetyCheckResult(
                safe=False,
                engine="local_policy_detector",
                triggered_rules=tuple(triggered),
                reason=(
                    "Request blocked by StorePulse security guardrail "
                    f"({', '.join(triggered)})."
                ),
            )
        return SafetyCheckResult(safe=True, engine="local_policy_detector")

    def inspect_model_response(self, response_text: str) -> SafetyCheckResult:
        """Screens outgoing model responses via Cloud Model Armor and secret patterns."""
        if self.enable_model_armor and self.template_id:
            try:
                client = self._get_client()
                response = client.sanitize_model_response(
                    request={
                        "name": self.template_id,
                        "model_response_data": {"text": response_text},
                    }
                )
                match_state = getattr(
                    getattr(response, "sanitization_result", None),
                    "filter_match_state",
                    None,
                )
                if match_state is not None and "MATCH_FOUND" in str(match_state):
                    return SafetyCheckResult(
                        safe=False,
                        engine="google_cloud_model_armor",
                        triggered_rules=("MODEL_ARMOR_RESPONSE_POLICY",),
                        reason="Model response filtered by Google Cloud Model Armor.",
                    )
            except Exception:
                pass

        # Prevent accidental secret/credential emission in responses.
        if re.search(r"\bAIza[0-9A-Za-z\-_]{20,}\b", response_text):
            return SafetyCheckResult(
                safe=False,
                engine="local_policy_detector",
                triggered_rules=("POTENTIAL_API_KEY_EXPOSURE",),
                reason="Blocked potential API key exposure in model response.",
            )

        return SafetyCheckResult(safe=True, engine="local_policy_detector")
