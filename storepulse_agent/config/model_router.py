"""Strategic Model Routing for cost, latency, and reasoning-depth optimization.

Routes lightweight, latency-sensitive operations (intent triage, parallel signal
extraction, conversation compaction, structured tool dispatch) to Gemini Flash,
while escalating high-complexity multi-signal causal synthesis, P&L/shrink
root-cause modeling, and cross-store turnaround planning to Gemini Pro.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from storepulse_agent.config.settings import StorePulseSettings, get_settings


class ModelTier(str, Enum):
    """Logical model routing tiers mapped to concrete Gemini model IDs."""

    FAST_ROUTING = "fast_routing"
    PARALLEL_EXTRACTION = "parallel_extraction"
    HISTORY_COMPACTION = "history_compaction"
    ACTION_EXECUTION = "action_execution"
    DEEP_REASONING = "deep_reasoning"
    SELF_EVAL_CRITIC = "self_eval_critic"


@dataclass(frozen=True)
class TaskComplexityProfile:
    """Describes request complexity inputs used for dynamic model escalation."""

    task_type: str
    store_count: int = 1
    signal_sources: int = 1
    requires_causal_synthesis: bool = False
    requires_financial_tradeoff: bool = False


@dataclass(frozen=True)
class ModelRouteDecision:
    """Explicit auditable output of a model routing decision."""

    tier: ModelTier
    model_name: str
    rationale: str


class ModelRouter:
    """Selects the optimal Gemini model per specialist agent and dynamic task."""

    def __init__(self, settings: StorePulseSettings | None = None) -> None:
        self._settings = settings or get_settings()

    def model_for_tier(self, tier: ModelTier) -> str:
        """Returns the concrete model name configured for a static routing tier."""
        if tier in {ModelTier.DEEP_REASONING}:
            return self._settings.pro_model
        return self._settings.flash_model

    def select_model_for_task(self, profile: TaskComplexityProfile) -> ModelRouteDecision:
        """Dynamically selects Flash vs. Pro based on operational task complexity.

        Escalates to Pro when any of the following hold:
        - Multi-store district comparison (``store_count >= 3``)
        - Multi-signal causal correlation across 3+ operational feeds
        - Explicit causal root-cause synthesis or P&L/shrink financial trade-off analysis
        """
        if (
            profile.requires_causal_synthesis
            or profile.requires_financial_tradeoff
            or profile.store_count >= 3
            or profile.signal_sources >= 3
        ):
            reasons: list[str] = []
            if profile.requires_causal_synthesis:
                reasons.append("multi-signal causal root-cause synthesis")
            if profile.requires_financial_tradeoff:
                reasons.append("P&L/shrink financial tradeoff reasoning")
            if profile.store_count >= 3:
                reasons.append(f"cross-store portfolio scope ({profile.store_count} stores)")
            if profile.signal_sources >= 3:
                reasons.append(f"{profile.signal_sources} correlated operational feeds")
            return ModelRouteDecision(
                tier=ModelTier.DEEP_REASONING,
                model_name=self._settings.pro_model,
                rationale=f"Escalated '{profile.task_type}' to Pro for: {', '.join(reasons)}.",
            )

        tier = (
            ModelTier.PARALLEL_EXTRACTION
            if "fetch" in profile.task_type or "extract" in profile.task_type
            else ModelTier.FAST_ROUTING
        )
        return ModelRouteDecision(
            tier=tier,
            model_name=self._settings.flash_model,
            rationale=(
                f"Routed '{profile.task_type}' to Flash for low-latency "
                f"single-scope execution ({profile.store_count} store, "
                f"{profile.signal_sources} feed(s))."
            ),
        )
