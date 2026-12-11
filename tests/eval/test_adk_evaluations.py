"""Live ADK AgentEvaluator regression suite against golden *.test.json datasets.

Runs against live Gemini models when ``GOOGLE_API_KEY`` (or Vertex AI ADC) is
available. Invoke with:
    pytest -m integration tests/eval/test_adk_evaluations.py
or via ADK CLI:
    adk eval storepulse_agent evals/store_pulse.test.json --config_file_path=evals/test_config.json
"""

from __future__ import annotations

import os

import pytest


def _has_live_llm_credentials() -> bool:
    api_key = os.getenv("GOOGLE_API_KEY", "")
    if api_key and not api_key.startswith("replace-with-"):
        return True
    return os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").lower() == "true"


@pytest.mark.integration
@pytest.mark.eval
@pytest.mark.asyncio
async def test_storepulse_single_store_golden_eval_suite() -> None:
    if not _has_live_llm_credentials():
        pytest.skip("Set GOOGLE_API_KEY or GOOGLE_GENAI_USE_VERTEXAI=TRUE to run live ADK evals.")

    from google.adk.evaluation import AgentEvaluator  # type: ignore[import-untyped]

    await AgentEvaluator.evaluate(
        agent_module="storepulse_agent",
        eval_dataset_file_path_or_dir="evals/store_pulse.test.json",
        num_runs=2,
    )


@pytest.mark.integration
@pytest.mark.eval
@pytest.mark.asyncio
async def test_storepulse_district_turnaround_golden_eval_suite() -> None:
    if not _has_live_llm_credentials():
        pytest.skip("Set GOOGLE_API_KEY or GOOGLE_GENAI_USE_VERTEXAI=TRUE to run live ADK evals.")

    from google.adk.evaluation import AgentEvaluator  # type: ignore[import-untyped]

    await AgentEvaluator.evaluate(
        agent_module="storepulse_agent",
        eval_dataset_file_path_or_dir="evals/district_turnaround.test.json",
        num_runs=2,
    )
