"""Active PII redaction pipeline for logs, telemetry, compaction, and memory.

Integrates Google Cloud Sensitive Data Protection (Cloud DLP ``DlpServiceClient``)
when ``ENABLE_CLOUD_DLP=true`` and a GCP project is configured, paired with a
deterministic, zero-latency local regex redactor so sensitive associate/customer
identifiers (emails, phone numbers, SSNs, payment cards, employee badge IDs) are
ALWAYS scrubbed before reaching logs, session compaction summaries, or long-term
memory stores — even in offline local environments.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from storepulse_agent.config.settings import get_settings

# Ordered regex rules covering associate & customer PII patterns.
_LOCAL_PII_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "EMAIL_ADDRESS",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "US_SOCIAL_SECURITY_NUMBER",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        "[REDACTED_SSN]",
    ),
    (
        "PHONE_NUMBER",
        re.compile(r"\b(?:\+?1[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}\b"),
        "[REDACTED_PHONE]",
    ),
    (
        "EMPLOYEE_BADGE_ID",
        re.compile(r"\bEMP-\d{5,8}\b"),
        "[REDACTED_EMPLOYEE_ID]",
    ),
)

# Card numbers validated via Luhn checksum so 16-digit hex/zero span IDs never false-positive.
_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]*?){13,16}\b")

_TELEMETRY_EXEMPT_KEYS = frozenset({"trace_id", "span_id", "function_call_id", "timestamp"})


def _passes_luhn(digits: str) -> bool:
    if not digits.isdigit() or len(digits) < 13 or set(digits) == {"0"}:
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        num = int(ch)
        if idx % 2 == 1:
            num *= 2
            if num > 9:
                num -= 9
        total += num
    return total % 10 == 0

_CLOUD_DLP_INFO_TYPES: tuple[str, ...] = (
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "US_SOCIAL_SECURITY_NUMBER",
    "CREDIT_CARD_NUMBER",
    "PERSON_NAME",
)


@dataclass(frozen=True)
class RedactionResult:
    """Result of scrubbing a string, including redaction audit counters."""

    redacted_text: str
    redactions_applied: int
    engine: str  # "google_cloud_dlp+local" | "local_deterministic"
    detected_types: tuple[str, ...]


class PIIRedactor:
    """Scrubs PII via Google Cloud DLP (optional) plus deterministic regex rules."""

    def __init__(
        self,
        *,
        project_id: str | None = None,
        enable_cloud_dlp: bool | None = None,
        dlp_client: Any | None = None,
    ) -> None:
        settings = get_settings()
        self.project_id = project_id if project_id is not None else settings.gcp_project_id
        self.enable_cloud_dlp = (
            enable_cloud_dlp if enable_cloud_dlp is not None else settings.enable_cloud_dlp
        )
        self._dlp_client = dlp_client

    def _get_dlp_client(self) -> Any:
        if self._dlp_client is not None:
            return self._dlp_client
        from google.cloud import dlp_v2  # type: ignore[import-untyped]

        self._dlp_client = dlp_v2.DlpServiceClient()
        return self._dlp_client

    def _redact_via_cloud_dlp(self, text: str) -> str | None:
        if not (self.enable_cloud_dlp and self.project_id):
            return None
        try:
            client = self._get_dlp_client()
            parent = f"projects/{self.project_id}/locations/global"
            inspect_config = {
                "info_types": [{"name": info_type} for info_type in _CLOUD_DLP_INFO_TYPES]
            }
            deidentify_config = {
                "info_type_transformations": {
                    "transformations": [
                        {
                            "primitive_transformation": {
                                "replace_with_info_type_config": {}
                            }
                        }
                    ]
                }
            }
            response = client.deidentify_content(
                request={
                    "parent": parent,
                    "inspect_config": inspect_config,
                    "deidentify_config": deidentify_config,
                    "item": {"value": text},
                }
            )
            return str(response.item.value)
        except Exception:
            # Fail safe: fall back immediately to deterministic local scrubber.
            return None

    def redact_text_with_report(self, text: str) -> RedactionResult:
        """Scrubs PII from a string and returns audit metadata."""
        if not text:
            return RedactionResult(
                redacted_text=text,
                redactions_applied=0,
                engine="local_deterministic",
                detected_types=(),
            )

        engine = "local_deterministic"
        working = text
        detected: list[str] = []
        total_count = 0

        cloud_redacted = self._redact_via_cloud_dlp(working)
        if cloud_redacted is not None:
            engine = "google_cloud_dlp+local"
            if cloud_redacted != working:
                total_count += 1
                detected.append("CLOUD_DLP_ENTITY")
            working = cloud_redacted

        for info_type, pattern, replacement in _LOCAL_PII_PATTERNS:
            working, n = pattern.subn(replacement, working)
            if n > 0:
                total_count += n
                detected.append(info_type)

        card_hits = 0

        def _replace_card(match: re.Match[str]) -> str:
            nonlocal card_hits
            digits = re.sub(r"[ -]", "", match.group(0))
            if _passes_luhn(digits):
                card_hits += 1
                return "[REDACTED_CARD]"
            return match.group(0)

        working = _CARD_CANDIDATE_RE.sub(_replace_card, working)
        if card_hits > 0:
            total_count += card_hits
            detected.append("CREDIT_CARD_NUMBER")

        return RedactionResult(
            redacted_text=working,
            redactions_applied=total_count,
            engine=engine,
            detected_types=tuple(dict.fromkeys(detected)),
        )

    def redact_text(self, text: str) -> str:
        """Convenience helper returning only the scrubbed text."""
        return self.redact_text_with_report(text).redacted_text

    def redact_payload(self, value: Any) -> Any:
        """Recursively scrubs PII across dicts, lists, tuples, and strings."""
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, dict):
            return {
                k: (v if k in _TELEMETRY_EXEMPT_KEYS else self.redact_payload(v))
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [self.redact_payload(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self.redact_payload(item) for item in value)
        return value


@lru_cache(maxsize=1)
def get_pii_redactor() -> PIIRedactor:
    """Returns the singleton PII redactor configured from runtime settings."""
    return PIIRedactor()
