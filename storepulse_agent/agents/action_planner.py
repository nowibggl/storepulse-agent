"""Stage 3: Closed-loop Action Brief Planner & Self-Evaluation Quality Critic."""

from __future__ import annotations

from google.adk.agents import LlmAgent, LoopAgent  # type: ignore[import-untyped]
from google.adk.tools import exit_loop  # type: ignore[import-untyped]

from storepulse_agent.config.model_router import ModelRouter, ModelTier
from storepulse_agent.prompts import (
    ACTION_PLANNER_CONSTITUTION,
    SELF_EVAL_CRITIC_CONSTITUTION,
)


def build_brief_quality_loop(router: ModelRouter | None = None) -> LoopAgent:
    """Builds a LoopAgent pairing the Action Brief Planner with a Self-Eval Critic."""
    model_router = router or ModelRouter()
    planner_model = model_router.model_for_tier(ModelTier.FAST_ROUTING)
    critic_model = model_router.model_for_tier(ModelTier.SELF_EVAL_CRITIC)

    action_brief_planner = LlmAgent(
        name="action_brief_planner",
        model=planner_model,
        description=(
            "Drafts the executive Daily Store Pulse Brief (What's Good, What's Not, "
            "Top 1-3 Recommended Next-Best Actions) grounded in retrieved playbooks."
        ),
        instruction=ACTION_PLANNER_CONSTITUTION,
        output_key="draft_store_brief",
    )

    self_eval_quality_critic = LlmAgent(
        name="self_eval_quality_critic",
        model=critic_model,
        description=(
            "Audits the draft store brief for multi-signal grounding, playbook citations, "
            "HITL approval flags, and zero PII/RLS leaks; calls exit_loop when approved."
        ),
        instruction=SELF_EVAL_CRITIC_CONSTITUTION,
        tools=[exit_loop],
        output_key="critic_feedback",
    )

    return LoopAgent(
        name="brief_quality_loop",
        description="Self-evaluating refinement loop ensuring verified executive brief quality.",
        sub_agents=[action_brief_planner, self_eval_quality_critic],
        max_iterations=2,
    )
