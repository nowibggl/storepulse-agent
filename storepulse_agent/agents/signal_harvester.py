"""Stage 1: ParallelAgent concurrently harvesting fragmented retail telemetry feeds."""

from __future__ import annotations

from google.adk.agents import LlmAgent, ParallelAgent  # type: ignore[import-untyped]

from storepulse_agent.config.model_router import ModelRouter, ModelTier
from storepulse_agent.prompts import (
    FREIGHT_AND_FULFILLMENT_FETCHER_CONSTITUTION,
    LABOR_AND_COMPLIANCE_FETCHER_CONSTITUTION,
    SALES_AND_SHRINK_FETCHER_CONSTITUTION,
)
from storepulse_agent.tools.signals import (
    fetch_curbside_fulfillment_queue,
    fetch_inbound_freight_manifest,
    fetch_margin_and_shrink_variance,
    fetch_safety_compliance_exceptions,
    fetch_store_pos_sales_snapshot,
    fetch_workforce_shift_coverage,
)


def build_parallel_signal_harvester(router: ModelRouter | None = None) -> ParallelAgent:
    """Builds a ParallelAgent that fetches all six store feeds concurrently on Flash."""
    model_router = router or ModelRouter()
    flash_model = model_router.model_for_tier(ModelTier.PARALLEL_EXTRACTION)

    sales_and_shrink_fetcher = LlmAgent(
        name="sales_and_shrink_fetcher",
        model=flash_model,
        description="Fetches POS sales comps, gross margin variance, and produce/total shrink.",
        instruction=SALES_AND_SHRINK_FETCHER_CONSTITUTION,
        tools=[fetch_store_pos_sales_snapshot, fetch_margin_and_shrink_variance],
        output_key="sales_shrink_signals",
    )

    freight_and_fulfillment_fetcher = LlmAgent(
        name="freight_and_fulfillment_fetcher",
        model=flash_model,
        description="Fetches inbound freight delays and curbside pickup queue & staging load.",
        instruction=FREIGHT_AND_FULFILLMENT_FETCHER_CONSTITUTION,
        tools=[fetch_inbound_freight_manifest, fetch_curbside_fulfillment_queue],
        output_key="freight_fulfillment_signals",
    )

    labor_and_compliance_fetcher = LlmAgent(
        name="labor_and_compliance_fetcher",
        model=flash_model,
        description="Fetches shift coverage gaps, cross-trained flex pools, and compliance alerts.",
        instruction=LABOR_AND_COMPLIANCE_FETCHER_CONSTITUTION,
        tools=[fetch_workforce_shift_coverage, fetch_safety_compliance_exceptions],
        output_key="labor_compliance_signals",
    )

    return ParallelAgent(
        name="parallel_signal_harvester",
        description=(
            "Concurrently queries POS sales, margin/shrink, inbound freight, curbside queue, "
            "workforce scheduling, and compliance feeds to eliminate manual dashboard hunting."
        ),
        sub_agents=[
            sales_and_shrink_fetcher,
            freight_and_fulfillment_fetcher,
            labor_and_compliance_fetcher,
        ],
    )
