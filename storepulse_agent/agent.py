"""Root ADK multi-agent orchestration and production App wiring for StorePulse AI.

Exposes both ``root_agent`` and ``app`` per ADK CLI conventions (``adk web``,
``adk run``, ``adk eval``, ``adk deploy``) along with ``create_production_runner``
for programmatic Cloud Run / Vertex AI Agent Engine hosting.
"""

from __future__ import annotations

from typing import Any

from google.adk.agents import LlmAgent, SequentialAgent  # type: ignore[import-untyped]
from google.adk.apps import App, ResumabilityConfig  # type: ignore[import-untyped]
from google.adk.runners import Runner  # type: ignore[import-untyped]
from google.adk.tools import load_memory, preload_memory  # type: ignore[import-untyped]

from storepulse_agent.agents import (
    build_action_execution_agent,
    build_brief_quality_loop,
    build_district_turnaround_agent,
    build_parallel_signal_harvester,
    build_root_cause_diagnostician,
)
from storepulse_agent.config.model_router import ModelRouter, ModelTier
from storepulse_agent.config.settings import StorePulseSettings, get_settings
from storepulse_agent.guardrails.policy_plugin import StorePulsePolicyGuardrailPlugin
from storepulse_agent.memory.async_consolidator import (
    AsyncMemoryConsolidationPlugin,
    AsyncMemoryConsolidator,
)
from storepulse_agent.memory.compaction import (
    build_compaction_config,
    build_context_cache_config,
)
from storepulse_agent.memory.session_store import (
    create_memory_service,
    create_session_service,
)
from storepulse_agent.observability.logging import configure_structured_logging
from storepulse_agent.observability.telemetry_plugin import (
    IntentOutcomeObservabilityPlugin,
)
from storepulse_agent.observability.tracing import configure_tracing
from storepulse_agent.prompts import COORDINATOR_CONSTITUTION


def build_store_pulse_pipeline(router: ModelRouter | None = None) -> SequentialAgent:
    """Composes the 3-stage single-store Decision Loop pipeline.

    Stage 1 (ParallelAgent, Flash): Harvest POS, Shrink, Freight, Curbside, Labor, Compliance.
    Stage 2 (LlmAgent, Pro): Correlate multi-signal root causes & retrieve SOP playbooks.
    Stage 3 (LoopAgent, Flash): Draft executive brief + self-eval quality critic loop.
    """
    model_router = router or ModelRouter()
    return SequentialAgent(
        name="store_pulse_pipeline",
        description=(
            "Runs the end-to-end single-store Decision Loop: parallel multi-feed signal "
            "harvesting -> Pro root-cause diagnosis & playbook lookup -> self-evaluated "
            "What's Good / What's Not / Next-Best Action brief."
        ),
        sub_agents=[
            build_parallel_signal_harvester(model_router),
            build_root_cause_diagnostician(model_router),
            build_brief_quality_loop(model_router),
        ],
    )


def build_root_agent(settings: StorePulseSettings | None = None) -> LlmAgent:
    """Constructs the StorePulse AI multi-agent Coordinator."""
    cfg = settings or get_settings()
    router = ModelRouter(cfg)
    coordinator_model = router.model_for_tier(ModelTier.FAST_ROUTING)

    store_pulse_pipeline = build_store_pulse_pipeline(router)
    district_turnaround_agent = build_district_turnaround_agent(router)
    action_execution_agent = build_action_execution_agent(router)

    return LlmAgent(
        name="storepulse_coordinator",
        model=coordinator_model,
        description=(
            "Proactive NorthStar Retail operations coordinator serving Store Directors "
            "and District Managers across daily store briefs, district turnaround "
            "benchmarking, and HITL-gated operational interventions."
        ),
        instruction=COORDINATOR_CONSTITUTION,
        tools=[preload_memory, load_memory],
        sub_agents=[
            store_pulse_pipeline,
            district_turnaround_agent,
            action_execution_agent,
        ],
    )


def build_app(
    settings: StorePulseSettings | None = None,
    *,
    enable_compaction: bool = True,
    enable_context_cache: bool = True,
) -> App:
    """Constructs the production ADK App with plugins, compaction, caching, and HITL."""
    cfg = settings or get_settings()
    configure_structured_logging(level=cfg.log_level)
    configure_tracing(
        service_name=cfg.otel_service_name,
        exporter_mode=cfg.otel_exporter_mode,
        otlp_endpoint=cfg.otel_otlp_endpoint,
    )

    agent = build_root_agent(cfg)
    consolidator = AsyncMemoryConsolidator()

    return App(
        name="storepulse_agent",
        root_agent=agent,
        plugins=[
            StorePulsePolicyGuardrailPlugin(),
            IntentOutcomeObservabilityPlugin(),
            AsyncMemoryConsolidationPlugin(consolidator=consolidator),
        ],
        events_compaction_config=build_compaction_config(cfg) if enable_compaction else None,
        context_cache_config=build_context_cache_config(cfg) if enable_context_cache else None,
        resumability_config=ResumabilityConfig(is_resumable=True),
    )


def create_production_runner(
    settings: StorePulseSettings | None = None,
    *,
    force_in_memory: bool = False,
) -> Runner:
    """Wires the ADK Runner with persistent session state and long-term memory."""
    cfg = settings or get_settings()
    adk_app = build_app(cfg)
    session_service = create_session_service(cfg, force_in_memory=force_in_memory)
    memory_service = create_memory_service(cfg, force_in_memory=force_in_memory)
    return Runner(
        app=adk_app,
        session_service=session_service,
        memory_service=memory_service,
    )


# Canonical ADK CLI entrypoints (`adk web`, `adk run`, `adk eval`, `AgentEvaluator`)
root_agent = build_root_agent()
app = build_app()
