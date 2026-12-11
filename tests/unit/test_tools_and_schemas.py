"""Unit tests verifying Tool & Interface Design (docstrings, naming, schemas, guided errors)."""

from __future__ import annotations

import inspect

from storepulse_agent.schemas import (
    DailyStorePulseBrief,
    export_all_json_schemas,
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

ALL_TOOLS = [
    fetch_store_pos_sales_snapshot,
    fetch_margin_and_shrink_variance,
    fetch_inbound_freight_manifest,
    fetch_curbside_fulfillment_queue,
    fetch_workforce_shift_coverage,
    fetch_safety_compliance_exceptions,
    fetch_district_store_benchmark_outliers,
    retrieve_operational_playbooks,
    draft_department_lead_handoff_note,
    execute_labor_shift_reassignment,
    prioritize_inbound_freight_unload,
    publish_store_turnaround_plan,
]


def test_all_tools_have_comprehensive_docstrings_and_specific_names() -> None:
    generic_banned = {"get_data", "update_db", "run_action", "query", "do_task"}
    for fn in ALL_TOOLS:
        assert fn.__name__ not in generic_banned
        assert len(fn.__name__.split("_")) >= 3, f"Tool name too vague: {fn.__name__}"
        doc = inspect.getdoc(fn) or ""
        assert "Args:" in doc, f"Missing Args section in docstring for {fn.__name__}"
        assert "Returns:" in doc, f"Missing Returns section in docstring for {fn.__name__}"


def test_explicit_json_schemas_export_strict_constraints() -> None:
    schemas = export_all_json_schemas()
    assert "StoreSignalQuery" in schemas
    assert "LaborShiftReassignmentRequest" in schemas
    assert "DailyStorePulseBrief" in schemas
    assert schemas["StoreSignalQuery"]["additionalProperties"] is False
    assert "pattern" in schemas["StoreSignalQuery"]["properties"]["store_id"]

    # Validate a full structured DailyStorePulseBrief payload
    brief = DailyStorePulseBrief(
        store_id="STR-1042",
        store_name="Oakridge Commons",
        whats_good_to_reinforce=["Produce shrink 1.4% vs 2.6% district avg (PB-FRESH-01)."],
        whats_not_multi_signal_root_causes=[
            {
                "issue_title": "Afternoon Curbside Wait-Time Spike Risk",
                "severity": "HIGH",
                "root_cause": "Delayed dairy freight FRT-8821 (+95m) + 2 unfilled picker shifts.",
                "false_alarm_ruled_out": "Staging rack bottleneck (staging load is healthy at 58%).",
                "supporting_signals": ["inbound_freight:FRT-8821", "workforce_scheduling:SHF-441"],
                "recommended_playbook_id": "PB-CURBSIDE-02",
            }
        ],
        recommended_next_best_actions=[
            {
                "action_title": "Flex 2 cross-trained GM associates into Curbside (14:00-18:00)",
                "owner_role": "Store Director",
                "expected_impact": "Cuts projected peak wait time from 11.4m to ~5.0m.",
                "requires_human_confirmation": True,
                "tool_to_invoke": "execute_labor_shift_reassignment",
            }
        ],
        confidence_score=0.94,
    )
    assert brief.store_id == "STR-1042"


def test_multi_signal_correlation_telemetry_for_str_1042(
    isolated_ops_db, store_director_ctx
) -> None:
    sales = fetch_store_pos_sales_snapshot("STR-1042", tool_context=store_director_ctx, db=isolated_ops_db)
    shrink = fetch_margin_and_shrink_variance("STR-1042", tool_context=store_director_ctx, db=isolated_ops_db)
    freight = fetch_inbound_freight_manifest("STR-1042", tool_context=store_director_ctx, db=isolated_ops_db)
    curbside = fetch_curbside_fulfillment_queue("STR-1042", tool_context=store_director_ctx, db=isolated_ops_db)
    workforce = fetch_workforce_shift_coverage("STR-1042", tool_context=store_director_ctx, db=isolated_ops_db)
    compliance = fetch_safety_compliance_exceptions("STR-1042", tool_context=store_director_ctx, db=isolated_ops_db)

    assert sales["status"] == "ok" and sales["sales_comp_pct"] == 3.4
    assert shrink["shrink_performance_flag"] == "OUTPERFORMING_PEERS"
    assert shrink["produce_shrink_vs_district_bps"] == -120
    assert freight["delayed_count"] == 1 and freight["max_delay_minutes"] == 95
    assert curbside["projected_peak_wait_min"] == 11.4
    assert curbside["staging_bottleneck_likely"] is False
    assert workforce["total_open_shifts"] == 2
    assert workforce["cross_trained_flex_pool"] >= 3
    assert compliance["open_exception_count"] == 1
    # Verify raw associate PII was scrubbed from workforce shift notes!
    raw_blob = str(workforce)
    assert "alex.rivera@northstar-retail.example" not in raw_blob
    assert "555-014-8821" not in raw_blob
    assert "EMP-784210" not in raw_blob
    assert "[REDACTED_EMAIL]" in raw_blob


def test_guided_error_handling_returns_recovery_instructions(
    isolated_ops_db, store_director_ctx, district_manager_ctx
) -> None:
    # Bad store format -> INVALID_INPUT_SCHEMA with recovery instructions
    bad_fmt = fetch_store_pos_sales_snapshot("store-1042", tool_context=store_director_ctx, db=isolated_ops_db)
    assert bad_fmt["status"] == "error"
    assert bad_fmt["error_code"] == "INVALID_INPUT_SCHEMA"
    assert bad_fmt["recovery_instructions"]
    assert bad_fmt["valid_examples"]

    # Non-existent store (for a district manager allowed to query valid district stores)
    bad_district = fetch_district_store_benchmark_outliers(
        "DIST-MIDWEST-04", metric_focus="invalid_kpi", tool_context=district_manager_ctx, db=isolated_ops_db
    )
    assert bad_district["status"] == "error"
    assert bad_district["error_code"] == "INVALID_INPUT_SCHEMA"
    assert bad_district["retryable"] is True


def test_playbook_semantic_retrieval_returns_curbside_playbook(
    isolated_playbook_retriever,
) -> None:
    result = retrieve_operational_playbooks(
        query="delayed dairy freight and open curbside picker shifts peak wait",
        domain="curbside",
        top_k=2,
        retriever=isolated_playbook_retriever,
    )
    assert result["status"] == "ok"
    assert result["playbooks"][0]["playbook_id"] == "PB-CURBSIDE-02"
    assert result["playbooks"][0]["requires_hitl"] is True
