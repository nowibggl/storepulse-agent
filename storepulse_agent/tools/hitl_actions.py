"""Action & Human-in-the-Loop (HITL) gated operational intervention tools.

Enforces clear delegation boundaries:
- **Safe Drafts (no HITL stop):** ``draft_department_lead_handoff_note`` produces
  editable recognition or coordination drafts without mutating live schedules.
- **High-Stakes Mutations (MANDATORY HITL Confirmation Stop):**
  - ``execute_labor_shift_reassignment``
  - ``prioritize_inbound_freight_unload``
  - ``publish_store_turnaround_plan``

Each high-stakes tool uses BOTH ADK's ``FunctionTool(..., require_confirmation=True)``
and explicit ``tool_context.request_confirmation(hint=..., payload=...)`` inspection
of ``tool_context.tool_confirmation`` so NO operational mutation can execute without
verifiable human approval.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from storepulse_agent.data.synthetic_store_db import SyntheticRetailOpsDB, get_ops_db
from storepulse_agent.guardrails.rls_policy import AccessScope, evaluate_rls_access
from storepulse_agent.observability.pii_redactor import get_pii_redactor
from storepulse_agent.observability.tracing import get_current_trace_context
from storepulse_agent.schemas import (
    DepartmentHandoffNoteRequest,
    FreightUnloadPriorityRequest,
    GuidedToolError,
    LaborShiftReassignmentRequest,
    TurnaroundPlanPublicationRequest,
)


def _check_hitl_gate(
    tool_context: Any,
    *,
    action_label: str,
    hint: str,
    payload: dict[str, Any],
) -> tuple[bool, str, dict[str, Any] | None]:
    """Evaluates ADK HITL confirmation state and pauses execution when unconfirmed.

    Returns:
        Tuple ``(is_approved, approver_label, pending_or_rejected_response)``.
        When ``is_approved`` is False, the caller MUST immediately return the
        third element and MUST NOT mutate operational state.
    """
    confirmation = getattr(tool_context, "tool_confirmation", None) if tool_context else None

    if confirmation is None:
        if tool_context is not None and hasattr(tool_context, "request_confirmation"):
            try:
                tool_context.request_confirmation(hint=hint, payload=payload)
            except ValueError:
                # Occurs only in direct unit-test calls outside an active ADK function_call_id.
                pass
        return (
            False,
            "",
            {
                "status": "confirmation_pending",
                "error_code": "CONFIRMATION_REQUIRED",
                "action": action_label,
                "message": (
                    f"Human-in-the-Loop confirmation required before executing '{action_label}'."
                ),
                "confirmation_prompt": hint,
                "proposed_change": payload,
                "recovery_instructions": (
                    "Pause and ask the Store Director or District Manager to explicitly "
                    "approve or decline this action. Do NOT claim the action was executed."
                ),
            },
        )

    confirmed = bool(getattr(confirmation, "confirmed", False))
    if not confirmed:
        return (
            False,
            "",
            GuidedToolError(
                error_code="CONFIRMATION_REJECTED",
                message=f"Human operator declined '{action_label}'. No state was modified.",
                recovery_instructions=(
                    "Acknowledge the operator's decision respectfully, confirm that no "
                    "schedule or logistics changes were applied, and offer a non-destructive "
                    "alternative such as `draft_department_lead_handoff_note`."
                ),
                valid_examples=["draft_department_lead_handoff_note"],
                retryable=False,
            ).model_dump(),
        )

    conf_payload = getattr(confirmation, "payload", None) or {}
    approver = (
        str(conf_payload.get("approved_by"))
        if isinstance(conf_payload, dict) and conf_payload.get("approved_by")
        else "authorized_manager"
    )
    return True, approver, None


def draft_department_lead_handoff_note(
    store_id: str,
    recipient_role: str,
    note_type: str,
    summary: str,
    evidence_citations: list[str],
    tool_context: Any = None,
) -> dict[str, Any]:
    """Draft a non-destructive coaching, recognition, or delegation note for a store lead.

    Does NOT mutate schedules or send external messages automatically; returns a
    PII-scrubbed editable draft ready for the manager to review and deliver.

    Args:
        store_id: Store identifier matching ``STR-XXXX`` (e.g., ``STR-1042``).
        recipient_role: Functional lead role (e.g., ``Produce Lead``,
            ``Curbside Fulfillment Lead``, ``Receiving & Freight Lead``).
        note_type: One of ``recognition``, ``action_handoff``, or ``compliance_followup``.
        summary: Clear concise operational message (10 to 600 chars).
        evidence_citations: List of 1-6 verified telemetry signals or ``PB-*`` IDs.
        tool_context: ADK execution context for RLS enforcement.

    Returns:
        Dictionary containing ``status="ok"``, ``delivery_mode="draft_only"``, and the
        structured, PII-scrubbed draft message — or a ``GuidedToolError``.
    """
    try:
        req = DepartmentHandoffNoteRequest(
            store_id=store_id,
            recipient_role=recipient_role,  # type: ignore[arg-type]
            note_type=note_type,  # type: ignore[arg-type]
            summary=summary,
            evidence_citations=evidence_citations,
        )
    except ValidationError as exc:
        return GuidedToolError(
            error_code="INVALID_INPUT_SCHEMA",
            message=f"Invalid handoff note request: {exc.errors()[0]['msg']}",
            recovery_instructions=(
                "Ensure recipient_role is a valid functional lead title, note_type is "
                "'recognition'|'action_handoff'|'compliance_followup', and include at least "
                "one evidence citation."
            ),
            valid_examples=[
                "recipient_role='Curbside Fulfillment Lead', note_type='action_handoff'"
            ],
            retryable=True,
        ).model_dump()

    if tool_context is not None:
        scope = AccessScope.from_session_state(getattr(tool_context, "state", None))
        rls = evaluate_rls_access(scope, requested_store_id=req.store_id)
        if not rls.allowed:
            return GuidedToolError(
                error_code="RLS_SCOPE_VIOLATION",
                message=rls.reason,
                recovery_instructions=rls.recovery_instructions,
                retryable=False,
            ).model_dump()

    redactor = get_pii_redactor()
    clean_summary = redactor.redact_text(req.summary)
    return {
        "status": "ok",
        "delivery_mode": "draft_only",
        "store_id": req.store_id,
        "recipient_role": req.recipient_role,
        "note_type": req.note_type,
        "draft_subject": f"[{req.store_id}] {req.note_type.replace('_', ' ').title()} — {req.recipient_role}",
        "draft_body": clean_summary,
        "evidence_citations": req.evidence_citations,
    }


def execute_labor_shift_reassignment(
    store_id: str,
    source_department: str,
    target_department: str,
    associate_count: int,
    window_start_hour: int,
    window_end_hour: int,
    justification: str,
    tool_context: Any = None,
    *,
    db: SyntheticRetailOpsDB | None = None,
) -> dict[str, Any]:
    """Reassign cross-trained associates across store departments (HIGH-STAKES HITL).

    **Requires explicit Human-in-the-Loop confirmation** before committing any change
    to the workforce schedule. Validates cross-trained headcount availability and
    records an immutable, trace-linked entry in the operational audit log.

    Args:
        store_id: Authorized store identifier (``STR-XXXX``).
        source_department: Donor department with cross-trained coverage
            (``General Merchandise``, ``Center Store``, ``Front End``, or ``Seasonal``).
        target_department: Receiving department facing peak shortfall
            (``Curbside Fulfillment``, ``Receiving``, ``Produce``, or ``Front End``).
        associate_count: Number of cross-trained associates to flex (1 to 6).
        window_start_hour: 24-hour start time (5 to 22, e.g., 14 for 2:00 PM).
        window_end_hour: 24-hour end time strictly greater than start (6 to 23, e.g., 18).
        justification: Multi-signal root-cause rationale citing playbook/telemetry (15-500 chars).
        tool_context: ADK ToolContext carrying RLS scope and HITL confirmation status.
        db: Optional database override for isolated testing.

    Returns:
        Confirmation pause response when unconfirmed, ``GuidedToolError`` on validation/
        conflict/rejection, or ``status="executed"`` with ``audit_action_id`` after approval.
    """
    try:
        req = LaborShiftReassignmentRequest(
            store_id=store_id,
            source_department=source_department,  # type: ignore[arg-type]
            target_department=target_department,  # type: ignore[arg-type]
            associate_count=associate_count,
            window_start_hour=window_start_hour,
            window_end_hour=window_end_hour,
            justification=justification,
        )
    except ValidationError as exc:
        return GuidedToolError(
            error_code="INVALID_INPUT_SCHEMA",
            message=f"Invalid labor reassignment parameters: {exc.errors()[0]['msg']}",
            recovery_instructions=(
                "Check that window_end_hour > window_start_hour, associate_count is 1..6, "
                "and department names match allowed literals."
            ),
            valid_examples=[
                "source_department='General Merchandise', target_department='Curbside Fulfillment', associate_count=2"
            ],
            retryable=True,
        ).model_dump()

    if tool_context is not None:
        scope = AccessScope.from_session_state(getattr(tool_context, "state", None))
        rls = evaluate_rls_access(scope, requested_store_id=req.store_id)
        if not rls.allowed:
            return GuidedToolError(
                error_code="RLS_SCOPE_VIOLATION",
                message=rls.reason,
                recovery_instructions=rls.recovery_instructions,
                retryable=False,
            ).model_dump()

    window_label = f"{req.window_start_hour:02d}:00-{req.window_end_hour:02d}:00"
    approved, approver, gate_response = _check_hitl_gate(
        tool_context,
        action_label="execute_labor_shift_reassignment",
        hint=(
            f"Approve flexing {req.associate_count} cross-trained associate(s) in "
            f"{req.store_id} from {req.source_department} to {req.target_department} "
            f"({window_label})?"
        ),
        payload=req.model_dump(),
    )
    if not approved:
        return gate_response or {}

    ops_db = db or get_ops_db()
    trace_id = get_current_trace_context()["trace_id"]
    outcome = ops_db.apply_labor_reassignment(
        store_id=req.store_id,
        source_department=req.source_department,
        target_department=req.target_department,
        associate_count=req.associate_count,
        window_label=window_label,
        approved_by=approver,
        trace_id=trace_id,
        justification=get_pii_redactor().redact_text(req.justification),
    )
    if not outcome.get("ok"):
        available = outcome.get("available", 0)
        return GuidedToolError(
            error_code="SHIFT_CONFLICT",
            message=(
                f"Cannot flex {req.associate_count} associates from {req.source_department}: "
                f"{outcome.get('reason')} (available cross-trained: {available})."
            ),
            recovery_instructions=(
                f"Reduce associate_count to <= {available} or call "
                "`fetch_workforce_shift_coverage` to inspect alternate donor departments."
            ),
            valid_examples=[f"associate_count={max(1, int(available))}"] if available else [],
            retryable=bool(available),
        ).model_dump()

    return {
        "status": "executed",
        "audit_action_id": outcome["action_id"],
        "approved_by": approver,
        "trace_id": trace_id,
        "store_id": req.store_id,
        "reassignment_summary": (
            f"Flexed {req.associate_count} cross-trained associates from "
            f"{req.source_department} to {req.target_department} ({window_label})."
        ),
    }


def prioritize_inbound_freight_unload(
    store_id: str,
    shipment_id: str,
    new_priority: str,
    dock_bay: str,
    reason: str,
    tool_context: Any = None,
    *,
    db: SyntheticRetailOpsDB | None = None,
) -> dict[str, Any]:
    """Reprioritize a delayed inbound freight shipment for immediate dock unload (HITL).

    **Requires explicit Human-in-the-Loop confirmation** before overriding receiving
    dock sequence. Writes a trace-linked audit record upon approval.

    Args:
        store_id: Authorized store identifier (``STR-XXXX``).
        shipment_id: Inbound freight ID matching ``FRT-XXXX`` (e.g., ``FRT-8821``).
        new_priority: Target unload priority (``P0_IMMEDIATE``, ``P1_HIGH``, ``P2_STANDARD``).
        dock_bay: Receiving bay assignment (``BAY-1``, ``BAY-2``, or ``BAY-3``).
        reason: Operational justification (15 to 400 chars).
        tool_context: ADK ToolContext carrying RLS scope and HITL confirmation status.
        db: Optional database override for isolated testing.

    Returns:
        Confirmation pause response when unconfirmed, ``GuidedToolError`` on error,
        or ``status="executed"`` with ``audit_action_id`` after approval.
    """
    try:
        req = FreightUnloadPriorityRequest(
            store_id=store_id,
            shipment_id=shipment_id,
            new_priority=new_priority,  # type: ignore[arg-type]
            dock_bay=dock_bay,  # type: ignore[arg-type]
            reason=reason,
        )
    except ValidationError as exc:
        return GuidedToolError(
            error_code="INVALID_INPUT_SCHEMA",
            message=f"Invalid freight priority parameters: {exc.errors()[0]['msg']}",
            recovery_instructions=(
                "Provide a valid shipment_id (FRT-XXXX), priority ('P0_IMMEDIATE', "
                "'P1_HIGH', 'P2_STANDARD'), and dock_bay ('BAY-1'|'BAY-2'|'BAY-3')."
            ),
            valid_examples=["shipment_id='FRT-8821', new_priority='P0_IMMEDIATE', dock_bay='BAY-2'"],
            retryable=True,
        ).model_dump()

    if tool_context is not None:
        scope = AccessScope.from_session_state(getattr(tool_context, "state", None))
        rls = evaluate_rls_access(scope, requested_store_id=req.store_id)
        if not rls.allowed:
            return GuidedToolError(
                error_code="RLS_SCOPE_VIOLATION",
                message=rls.reason,
                recovery_instructions=rls.recovery_instructions,
                retryable=False,
            ).model_dump()

    approved, approver, gate_response = _check_hitl_gate(
        tool_context,
        action_label="prioritize_inbound_freight_unload",
        hint=(
            f"Approve elevating shipment {req.shipment_id} at {req.store_id} to "
            f"{req.new_priority} on {req.dock_bay}?"
        ),
        payload=req.model_dump(),
    )
    if not approved:
        return gate_response or {}

    ops_db = db or get_ops_db()
    trace_id = get_current_trace_context()["trace_id"]
    outcome = ops_db.update_freight_priority(
        store_id=req.store_id,
        shipment_id=req.shipment_id,
        new_priority=req.new_priority,
        dock_bay=req.dock_bay,
        approved_by=approver,
        trace_id=trace_id,
        reason=get_pii_redactor().redact_text(req.reason),
    )
    if not outcome.get("ok"):
        return GuidedToolError(
            error_code="RESOURCE_NOT_FOUND",
            message=f"Shipment '{req.shipment_id}' was not found for store '{req.store_id}'.",
            recovery_instructions=(
                "Call `fetch_inbound_freight_manifest` first to verify active shipment IDs "
                "for this store before requesting a dock priority change."
            ),
            valid_examples=["FRT-8821"],
            retryable=True,
        ).model_dump()

    return {
        "status": "executed",
        "audit_action_id": outcome["action_id"],
        "approved_by": approver,
        "trace_id": trace_id,
        "store_id": req.store_id,
        "shipment_id": req.shipment_id,
        "new_priority": req.new_priority,
        "dock_bay": req.dock_bay,
    }


def publish_store_turnaround_plan(
    district_id: str,
    target_store_id: str,
    benchmark_store_id: str,
    playbook_ids: list[str],
    visit_focus_items: list[str],
    tool_context: Any = None,
    *,
    db: SyntheticRetailOpsDB | None = None,
) -> dict[str, Any]:
    """Publish a formal District Manager turnaround agenda for an outlier store (HITL).

    **Requires explicit District Manager HITL confirmation** and District-level RLS.

    Args:
        district_id: Authorized district identifier (``DIST-REGION-XX``).
        target_store_id: Lagging store receiving the turnaround agenda (``STR-XXXX``).
        benchmark_store_id: Top-performing peer store supplying playbooks (``STR-XXXX``).
        playbook_ids: Verified ``PB-*`` playbook IDs to replicate (1 to 5).
        visit_focus_items: Focused store-visit checklist items (1 to 5).
        tool_context: ADK ToolContext carrying District RLS scope and HITL confirmation.
        db: Optional database override for isolated testing.

    Returns:
        Confirmation pause response when unconfirmed, ``GuidedToolError`` on error,
        or ``status="executed"`` with ``audit_action_id`` after District Manager approval.
    """
    try:
        req = TurnaroundPlanPublicationRequest(
            district_id=district_id,
            target_store_id=target_store_id,
            benchmark_store_id=benchmark_store_id,
            playbook_ids=playbook_ids,
            visit_focus_items=visit_focus_items,
        )
    except ValidationError as exc:
        return GuidedToolError(
            error_code="INVALID_INPUT_SCHEMA",
            message=f"Invalid turnaround plan parameters: {exc.errors()[0]['msg']}",
            recovery_instructions=(
                "Verify district_id (DIST-REGION-XX), store IDs (STR-XXXX), and playbook "
                "IDs (PB-AREA-XX) before retrying."
            ),
            valid_examples=[
                "district_id='DIST-MIDWEST-04', target_store_id='STR-1051', benchmark_store_id='STR-1048', playbook_ids=['PB-FRESH-01']"
            ],
            retryable=True,
        ).model_dump()

    if tool_context is not None:
        scope = AccessScope.from_session_state(getattr(tool_context, "state", None))
        rls = evaluate_rls_access(
            scope,
            requested_store_id=req.target_store_id,
            requested_district_id=req.district_id,
        )
        if not rls.allowed:
            return GuidedToolError(
                error_code="RLS_SCOPE_VIOLATION",
                message=rls.reason,
                recovery_instructions=rls.recovery_instructions,
                retryable=False,
            ).model_dump()

    approved, approver, gate_response = _check_hitl_gate(
        tool_context,
        action_label="publish_store_turnaround_plan",
        hint=(
            f"Approve publishing formal District Turnaround Agenda for {req.target_store_id} "
            f"(replicating {', '.join(req.playbook_ids)} from peer {req.benchmark_store_id})?"
        ),
        payload=req.model_dump(),
    )
    if not approved:
        return gate_response or {}

    ops_db = db or get_ops_db()
    trace_id = get_current_trace_context()["trace_id"]
    action_id = ops_db.record_turnaround_plan(
        district_id=req.district_id,
        target_store_id=req.target_store_id,
        benchmark_store_id=req.benchmark_store_id,
        playbook_ids=req.playbook_ids,
        visit_focus_items=req.visit_focus_items,
        approved_by=approver,
        trace_id=trace_id,
    )
    return {
        "status": "executed",
        "audit_action_id": action_id,
        "approved_by": approver,
        "trace_id": trace_id,
        "district_id": req.district_id,
        "target_store_id": req.target_store_id,
        "benchmark_store_id": req.benchmark_store_id,
        "replicated_playbooks": req.playbook_ids,
    }


def build_hitl_function_tools() -> list[Any]:
    """Wraps high-stakes intervention tools in ADK FunctionTool with require_confirmation=True."""
    from google.adk.tools import FunctionTool  # type: ignore[import-untyped]

    return [
        FunctionTool(func=draft_department_lead_handoff_note, require_confirmation=False),
        FunctionTool(func=execute_labor_shift_reassignment, require_confirmation=True),
        FunctionTool(func=prioritize_inbound_freight_unload, require_confirmation=True),
        FunctionTool(func=publish_store_turnaround_plan, require_confirmation=True),
    ]
