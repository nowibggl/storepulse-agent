"""District Portfolio & Store Turnaround Specialist (Gemini Pro tier)."""

from __future__ import annotations

from google.adk.agents import LlmAgent  # type: ignore[import-untyped]

from storepulse_agent.config.model_router import ModelRouter, ModelTier
from storepulse_agent.prompts import DISTRICT_TURNAROUND_CONSTITUTION
from storepulse_agent.tools.playbooks import retrieve_operational_playbooks
from storepulse_agent.tools.signals import (
    fetch_district_store_benchmark_outliers,
    fetch_inbound_freight_manifest,
    fetch_safety_compliance_exceptions,
    fetch_workforce_shift_coverage,
)


def build_district_turnaround_agent(router: ModelRouter | None = None) -> LlmAgent:
    """Builds the Pro-tier District Manager cross-store outlier & turnaround specialist."""
    model_router = router or ModelRouter()
    pro_model = model_router.model_for_tier(ModelTier.DEEP_REASONING)

    return LlmAgent(
        name="district_turnaround_agent",
        model=pro_model,
        description=(
            "Benchmarks 8-12+ stores for District Managers, diagnoses outlier stores, "
            "and pairs them with replicable winning playbooks from top-performing peers."
        ),
        instruction=DISTRICT_TURNAROUND_CONSTITUTION,
        tools=[
            fetch_district_store_benchmark_outliers,
            fetch_inbound_freight_manifest,
            fetch_workforce_shift_coverage,
            fetch_safety_compliance_exceptions,
            retrieve_operational_playbooks,
        ],
        output_key="district_turnaround_brief",
    )
