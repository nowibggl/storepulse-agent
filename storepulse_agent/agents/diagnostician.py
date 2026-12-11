"""Stage 2: Gemini Pro Root-Cause Diagnostician correlating cross-system signals."""

from __future__ import annotations

from google.adk.agents import LlmAgent  # type: ignore[import-untyped]

from storepulse_agent.config.model_router import ModelRouter, ModelTier
from storepulse_agent.prompts import ROOT_CAUSE_DIAGNOSTICIAN_CONSTITUTION
from storepulse_agent.tools.playbooks import retrieve_operational_playbooks


def build_root_cause_diagnostician(router: ModelRouter | None = None) -> LlmAgent:
    """Builds the Pro-tier multi-signal causal diagnostician & playbook matcher."""
    model_router = router or ModelRouter()
    pro_model = model_router.model_for_tier(ModelTier.DEEP_REASONING)

    return LlmAgent(
        name="root_cause_diagnostician",
        model=pro_model,
        description=(
            "Synthesizes parallel retail telemetry feeds using Gemini Pro to separate "
            "true multi-signal root causes from single-dashboard noise and retrieve "
            "verified NorthStar Retail SOP playbooks."
        ),
        instruction=ROOT_CAUSE_DIAGNOSTICIAN_CONSTITUTION,
        tools=[retrieve_operational_playbooks],
        output_key="root_cause_diagnosis",
    )
