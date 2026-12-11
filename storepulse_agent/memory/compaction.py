"""History Compaction & Vertex AI Context Caching configuration for ADK App.

Combines three complementary context-bloat defenses:
1. **Sliding-window + Token-threshold compaction** (``EventsCompactionConfig``)
   preventing multi-turn retail briefings from exceeding context budgets.
2. **PII-Safe Summarization** (``PiiSafeEventSummarizer``) running on Gemini Flash
   that scrubs associate PII via ``PIIRedactor`` before writing compaction summaries
   while explicitly preserving ``store_id``, ``district_id``, ``shipment_id``, and
   ``playbook_id`` operational handles.
3. **Explicit Prompt Caching** (``ContextCacheConfig``) to reuse static constitutions
   and SOP context on Gemini 2.5 / Vertex AI across multi-turn sessions.
"""

from __future__ import annotations

from typing import Any

from storepulse_agent.config.model_router import ModelRouter, ModelTier
from storepulse_agent.config.settings import StorePulseSettings, get_settings
from storepulse_agent.observability.pii_redactor import PIIRedactor, get_pii_redactor

COMPACTION_PROMPT_TEMPLATE = """
You are compacting an earlier segment of a NorthStar Retail StorePulse AI session.
Produce a concise, structured operational memory summary that:
1. PRESERVES exact store_ids (STR-XXXX), district_ids (DIST-*), shipment_ids (FRT-XXXX),
   exception_ids (CMP-XXX), playbook_ids (PB-*), and HITL approval outcomes.
2. REMOVES verbose raw tool JSON payloads and redundant status chatter.
3. NEVER retains personal email addresses, phone numbers, or employee badge IDs.

Conversation history to compact:
{conversation_history}
""".strip()


def build_pii_safe_summarizer(
    settings: StorePulseSettings | None = None,
    redactor: PIIRedactor | None = None,
) -> Any:
    """Builds a PII-scrubbing ADK event summarizer routed to Gemini Flash."""
    from google.adk.apps.llm_event_summarizer import (  # type: ignore[import-untyped]
        LlmEventSummarizer,
    )
    from google.adk.models.google_llm import Gemini  # type: ignore[import-untyped]

    cfg = settings or get_settings()
    pii_redactor = redactor or get_pii_redactor()
    flash_model = ModelRouter(cfg).model_for_tier(ModelTier.HISTORY_COMPACTION)

    class PiiSafeLlmEventSummarizer(LlmEventSummarizer):
        """Extends ADK LlmEventSummarizer to scrub PII before persisting compacted events."""

        async def maybe_summarize_events(self, *, events: list[Any]) -> Any:
            compacted_event = await super().maybe_summarize_events(events=events)
            if compacted_event is None:
                return None
            actions = getattr(compacted_event, "actions", None)
            compaction = getattr(actions, "compaction", None)
            content = getattr(compaction, "compacted_content", None)
            for part in getattr(content, "parts", None) or []:
                if getattr(part, "text", None):
                    part.text = pii_redactor.redact_text(str(part.text))
            return compacted_event

    return PiiSafeLlmEventSummarizer(
        llm=Gemini(model=flash_model),
        prompt_template=COMPACTION_PROMPT_TEMPLATE,
    )


def build_compaction_config(settings: StorePulseSettings | None = None) -> Any:
    """Builds ADK EventsCompactionConfig with both sliding-window & token triggers."""
    from google.adk.apps.app import EventsCompactionConfig  # type: ignore[import-untyped]

    cfg = settings or get_settings()
    return EventsCompactionConfig(
        compaction_interval=cfg.compaction_interval,
        overlap_size=cfg.compaction_overlap_size,
        token_threshold=cfg.compaction_token_threshold,
        event_retention_size=cfg.compaction_event_retention_size,
        summarizer=build_pii_safe_summarizer(cfg),
    )


def build_context_cache_config(settings: StorePulseSettings | None = None) -> Any:
    """Builds ADK ContextCacheConfig for Vertex AI / Gemini prefix caching."""
    from google.adk.agents.context_cache_config import (  # type: ignore[import-untyped]
        ContextCacheConfig,
    )

    cfg = settings or get_settings()
    return ContextCacheConfig(
        cache_intervals=10,
        ttl_seconds=cfg.context_cache_ttl_seconds,
        min_tokens=cfg.context_cache_min_tokens,
    )
