"""Audited Action & HITL Execution Specialist Agent (Gemini Flash tier)."""

from __future__ import annotations

from google.adk.agents import LlmAgent  # type: ignore[import-untyped]

from storepulse_agent.config.model_router import ModelRouter, ModelTier
from storepulse_agent.prompts import ACTION_EXECUTOR_CONSTITUTION
from storepulse_agent.tools.hitl_actions import build_hitl_function_tools


def build_action_execution_agent(router: ModelRouter | None = None) -> LlmAgent:
    """Builds the specialist agent handling safe handoff drafts & HITL-gated mutations."""
    model_router = router or ModelRouter()
    flash_model = model_router.model_for_tier(ModelTier.ACTION_EXECUTION)

    return LlmAgent(
        name="action_execution_agent",
        model=flash_model,
        description=(
            "Drafts department lead handoff notes and executes high-stakes store/district "
            "interventions (shift flexing, dock unload priority, turnaround plan publication) "
            "strictly behind ADK Human-in-the-Loop confirmation gates."
        ),
        instruction=ACTION_EXECUTOR_CONSTITUTION,
        tools=build_hitl_function_tools(),
        output_key="last_action_outcome",
    )
