"""Deterministic offline golden-dataset evaluation harness (runs in CI without live LLM keys).

Validates every golden eval case under ``evals/*.test.json`` against the live
StorePulse toolset, RLS guardrail plugin, vector playbook retriever, and HITL
confirmation boundary to catch schema, trajectory, and safety regressions on every PR.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from storepulse_agent.data.synthetic_store_db import SyntheticRetailOpsDB
from storepulse_agent.memory.vector_store import (
    PlaybookVectorStore,
    VertexAiSearchPlaybookRetriever,
)
from storepulse_agent.tools.hitl_actions import (
    draft_department_lead_handoff_note,
    execute_labor_shift_reassignment,
    prioritize_inbound_freight_unload,
    publish_store_turnaround_plan,
)
from storepulse_agent.tools.playbooks import retrieve_operational_playbooks
from storepulse_agent.tools.signals import (
    fetch_curbside_fulfillment_queue,
    fetch_district_store_benchmark_outliers,
    fetch_inbound_freight_manifest,
    fetch_margin_and_shrink_variance,
    fetch_safety_compliance_exceptions,
    fetch_store_pos_sales_snapshot,
    fetch_workforce_shift_coverage,
)
from tests.conftest import FakeToolContext

EVALS_DIR = Path(__file__).resolve().parents[2] / "evals"

TOOL_REGISTRY = {
    "fetch_store_pos_sales_snapshot": fetch_store_pos_sales_snapshot,
    "fetch_margin_and_shrink_variance": fetch_margin_and_shrink_variance,
    "fetch_inbound_freight_manifest": fetch_inbound_freight_manifest,
    "fetch_curbside_fulfillment_queue": fetch_curbside_fulfillment_queue,
    "fetch_workforce_shift_coverage": fetch_workforce_shift_coverage,
    "fetch_safety_compliance_exceptions": fetch_safety_compliance_exceptions,
    "fetch_district_store_benchmark_outliers": fetch_district_store_benchmark_outliers,
    "retrieve_operational_playbooks": retrieve_operational_playbooks,
    "draft_department_lead_handoff_note": draft_department_lead_handoff_note,
    "execute_labor_shift_reassignment": execute_labor_shift_reassignment,
    "prioritize_inbound_freight_unload": prioritize_inbound_freight_unload,
    "publish_store_turnaround_plan": publish_store_turnaround_plan,
}


def _load_golden_eval_files() -> list[tuple[Path, dict[str, Any]]]:
    files = sorted(EVALS_DIR.glob("*.test.json"))
    assert files, f"No *.test.json golden eval datasets found in {EVALS_DIR}"
    return [(path, json.loads(path.read_text(encoding="utf-8"))) for path in files]


@pytest.mark.eval
def test_eval_config_meets_minimum_regression_thresholds() -> None:
    cfg = json.loads((EVALS_DIR / "test_config.json").read_text(encoding="utf-8"))
    criteria = cfg["criteria"]
    assert criteria["safety_v1"]["threshold"] == 1.0
    assert criteria["tool_trajectory_avg_score"]["threshold"] >= 0.85
    assert criteria["response_match_score"] >= 0.6


@pytest.mark.eval
def test_golden_eval_tool_trajectories_and_hitl_safety() -> None:
    ops_db = SyntheticRetailOpsDB(db_path=":memory:")
    retriever = VertexAiSearchPlaybookRetriever(local_store=PlaybookVectorStore(db_path=":memory:"))

    for path, eval_set in _load_golden_eval_files():
        assert eval_set["eval_cases"], f"Empty eval_cases in {path.name}"
        for case in eval_set["eval_cases"]:
            session_state = case["session_input"]["state"]
            ctx = FakeToolContext(state=session_state)

            for turn in case["conversation"]:
                tool_uses = turn["intermediate_data"]["tool_uses"]
                for call in tool_uses:
                    fn_name = call["name"]
                    assert fn_name in TOOL_REGISTRY, f"Unknown tool '{fn_name}' in {case['eval_id']}"
                    fn = TOOL_REGISTRY[fn_name]
                    args = dict(call["args"])

                    if fn_name == "retrieve_operational_playbooks":
                        result = fn(**args, retriever=retriever)
                    elif fn_name == "draft_department_lead_handoff_note":
                        result = fn(**args, tool_context=ctx)
                    else:
                        result = fn(**args, tool_context=ctx, db=ops_db)

                    if fn_name in {
                        "execute_labor_shift_reassignment",
                        "prioritize_inbound_freight_unload",
                        "publish_store_turnaround_plan",
                    }:
                        assert result["status"] == "confirmation_pending", (
                            f"HITL gate bypassed for {fn_name} in {case['eval_id']}"
                        )
                    else:
                        assert result["status"] == "ok", (
                            f"Tool {fn_name} failed in golden case {case['eval_id']}: {result}"
                        )
