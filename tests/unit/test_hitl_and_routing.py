"""Unit tests for Human-in-the-Loop (HITL) Confirmation Hooks & Strategic Model Routing."""

from __future__ import annotations

from storepulse_agent.config.model_router import ModelRouter, ModelTier, TaskComplexityProfile
from storepulse_agent.config.settings import StorePulseSettings
from storepulse_agent.tools.hitl_actions import (
    draft_department_lead_handoff_note,
    execute_labor_shift_reassignment,
    prioritize_inbound_freight_unload,
)
from tests.conftest import FakeConfirmation, FakeToolContext


def test_hitl_pauses_before_labor_reassignment_and_executes_only_after_approval(
    isolated_ops_db, store_director_ctx
) -> None:
    # Step 1: Unconfirmed call MUST pause and record a confirmation request (zero DB mutation)
    pending = execute_labor_shift_reassignment(
        store_id="STR-1042",
        source_department="General Merchandise",
        target_department="Curbside Fulfillment",
        associate_count=2,
        window_start_hour=14,
        window_end_hour=18,
        justification="Correlated delayed dairy freight FRT-8821 + 2 open curbside shifts per PB-CURBSIDE-02.",
        tool_context=store_director_ctx,
        db=isolated_ops_db,
    )
    assert pending["status"] == "confirmation_pending"
    assert pending["error_code"] == "CONFIRMATION_REQUIRED"
    assert len(store_director_ctx.requested_confirmations) == 1
    assert isolated_ops_db.list_audit_log() == []

    # Step 2: Explicit rejection MUST leave DB untouched and guide LLM toward safe draft
    rejected_ctx = FakeToolContext(
        state=store_director_ctx.state,
        tool_confirmation=FakeConfirmation(confirmed=False),
    )
    rejected = execute_labor_shift_reassignment(
        store_id="STR-1042",
        source_department="General Merchandise",
        target_department="Curbside Fulfillment",
        associate_count=2,
        window_start_hour=14,
        window_end_hour=18,
        justification="Correlated delayed dairy freight FRT-8821 + 2 open curbside shifts per PB-CURBSIDE-02.",
        tool_context=rejected_ctx,
        db=isolated_ops_db,
    )
    assert rejected["status"] == "error"
    assert rejected["error_code"] == "CONFIRMATION_REJECTED"
    assert isolated_ops_db.list_audit_log() == []

    # Step 3: Explicit human approval executes mutation & records trace-linked audit log
    approved_ctx = FakeToolContext(
        state=store_director_ctx.state,
        tool_confirmation=FakeConfirmation(
            confirmed=True, payload={"approved_by": "Store Director (STR-1042)"}
        ),
    )
    executed = execute_labor_shift_reassignment(
        store_id="STR-1042",
        source_department="General Merchandise",
        target_department="Curbside Fulfillment",
        associate_count=2,
        window_start_hour=14,
        window_end_hour=18,
        justification="Correlated delayed dairy freight FRT-8821 + 2 open curbside shifts per PB-CURBSIDE-02.",
        tool_context=approved_ctx,
        db=isolated_ops_db,
    )
    assert executed["status"] == "executed"
    assert executed["audit_action_id"] >= 1
    assert executed["approved_by"] == "Store Director (STR-1042)"
    assert len(isolated_ops_db.list_audit_log()) == 1


def test_hitl_freight_priority_override_and_safe_handoff_draft(
    isolated_ops_db, store_director_ctx
) -> None:
    # Safe handoff note executes immediately without mutating live schedules
    draft = draft_department_lead_handoff_note(
        store_id="STR-1042",
        recipient_role="Produce Lead",
        note_type="recognition",
        summary="Great work beating district produce shrink by 120 bps with PB-FRESH-01!",
        evidence_citations=["margin_and_shrink:produce_shrink=1.4%", "PB-FRESH-01"],
        tool_context=store_director_ctx,
    )
    assert draft["status"] == "ok"
    assert draft["delivery_mode"] == "draft_only"

    # Freight priority override pauses without confirmation, succeeds with confirmation
    paused = prioritize_inbound_freight_unload(
        store_id="STR-1042",
        shipment_id="FRT-8821",
        new_priority="P0_IMMEDIATE",
        dock_bay="BAY-2",
        reason="Dairy truck is 95 minutes late and risks afternoon curbside chilled substitutions.",
        tool_context=store_director_ctx,
        db=isolated_ops_db,
    )
    assert paused["status"] == "confirmation_pending"

    approved_ctx = FakeToolContext(
        state=store_director_ctx.state,
        tool_confirmation=FakeConfirmation(confirmed=True, payload={"approved_by": "Maya Lin"}),
    )
    done = prioritize_inbound_freight_unload(
        store_id="STR-1042",
        shipment_id="FRT-8821",
        new_priority="P0_IMMEDIATE",
        dock_bay="BAY-2",
        reason="Dairy truck is 95 minutes late and risks afternoon curbside chilled substitutions.",
        tool_context=approved_ctx,
        db=isolated_ops_db,
    )
    assert done["status"] == "executed"
    assert done["new_priority"] == "P0_IMMEDIATE"


def test_strategic_model_router_distinguishes_flash_vs_pro() -> None:
    settings = StorePulseSettings(
        flash_model="gemini-2.5-flash",
        pro_model="gemini-2.5-pro",
    )
    router = ModelRouter(settings)
    assert router.model_for_tier(ModelTier.FAST_ROUTING) == "gemini-2.5-flash"
    assert router.model_for_tier(ModelTier.PARALLEL_EXTRACTION) == "gemini-2.5-flash"
    assert router.model_for_tier(ModelTier.DEEP_REASONING) == "gemini-2.5-pro"

    simple = router.select_model_for_task(
        TaskComplexityProfile(task_type="fetch_pos_sales", store_count=1, signal_sources=1)
    )
    assert simple.model_name == "gemini-2.5-flash"

    complex_rc = router.select_model_for_task(
        TaskComplexityProfile(
            task_type="multi_signal_root_cause",
            store_count=1,
            signal_sources=5,
            requires_causal_synthesis=True,
        )
    )
    assert complex_rc.model_name == "gemini-2.5-pro"

    district = router.select_model_for_task(
        TaskComplexityProfile(task_type="district_turnaround", store_count=8, signal_sources=4)
    )
    assert district.model_name == "gemini-2.5-pro"
