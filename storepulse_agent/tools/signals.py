"""Read-only retail operational signal tools for NorthStar Retail (synthetic data).

Every tool enforces:
- Specific verb-noun naming (never generic ``get_data`` or ``query_db``).
- Comprehensive Google-style docstrings describing intent, parameters, and return fields.
- Strict Pydantic v2 input validation with explicit JSON schemas.
- Defense-in-depth Row-Level Security (RLS) checks alongside the App guardrail plugin.
- Structured ``GuidedToolError`` returns providing concrete recovery instructions to the LLM.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from storepulse_agent.data.synthetic_store_db import SyntheticRetailOpsDB, get_ops_db
from storepulse_agent.guardrails.rls_policy import AccessScope, evaluate_rls_access
from storepulse_agent.observability.pii_redactor import get_pii_redactor
from storepulse_agent.schemas import (
    ComplianceQuery,
    DistrictBenchmarkQuery,
    GuidedToolError,
    StoreSignalQuery,
)


def _schema_error(exc: ValidationError, valid_examples: list[str]) -> dict[str, Any]:
    err = GuidedToolError(
        error_code="INVALID_INPUT_SCHEMA",
        message=f"Tool arguments failed schema validation: {exc.errors()[0]['msg']}",
        recovery_instructions=(
            "Correct the invalid parameter using the exact format shown in valid_examples "
            "and retry the tool call."
        ),
        valid_examples=valid_examples,
        retryable=True,
    )
    return err.model_dump()


def _check_rls_or_error(
    tool_context: Any,
    *,
    store_id: str | None = None,
    district_id: str | None = None,
) -> dict[str, Any] | None:
    if tool_context is None:
        return None
    scope = AccessScope.from_session_state(getattr(tool_context, "state", None))
    decision = evaluate_rls_access(
        scope,
        requested_store_id=store_id,
        requested_district_id=district_id,
    )
    if not decision.allowed:
        return GuidedToolError(
            error_code="RLS_SCOPE_VIOLATION",
            message=decision.reason,
            recovery_instructions=decision.recovery_instructions,
            valid_examples=(
                [scope.assigned_store_id]
                if scope.assigned_store_id and scope.role == "store_director"
                else [scope.assigned_district_id or "DIST-MIDWEST-04"]
            ),
            retryable=False,
        ).model_dump()
    return None


def _store_not_found_error(store_id: str, db: SyntheticRetailOpsDB) -> dict[str, Any]:
    valid_ids = db.list_valid_store_ids()
    return GuidedToolError(
        error_code="INVALID_STORE_ID",
        message=f"Store '{store_id}' does not exist in the NorthStar Retail store directory.",
        recovery_instructions=(
            "Verify the store_id with the manager or choose one of the valid synthetic "
            "store identifiers listed in valid_examples, then retry."
        ),
        valid_examples=valid_ids,
        retryable=True,
    ).model_dump()


def fetch_store_pos_sales_snapshot(
    store_id: str,
    lookback_hours: int = 24,
    tool_context: Any = None,
    *,
    db: SyntheticRetailOpsDB | None = None,
) -> dict[str, Any]:
    """Fetch trailing POS sales, comparable-store growth, and active winning routines.

    Queries the synthetic NorthStar Retail POS ledger for a single authorized store
    to establish baseline revenue momentum and highlight positive operational habits
    worth reinforcing in the daily manager huddle.

    Args:
        store_id: Store identifier matching ``STR-XXXX`` (e.g., ``STR-1042``).
        lookback_hours: Trailing telemetry window in hours (1 to 168; default 24).
        tool_context: ADK tool execution context used for session RLS enforcement.
        db: Optional database override for isolated unit testing.

    Returns:
        Dictionary containing ``status="ok"``, ``feed="pos_sales"``, ``store_id``,
        ``store_name``, ``daily_sales_usd``, ``sales_comp_pct``, and
        ``active_winning_routine`` — or a structured ``GuidedToolError`` dictionary
        with ``recovery_instructions`` on validation or access failure.
    """
    try:
        query = StoreSignalQuery(store_id=store_id, lookback_hours=lookback_hours)
    except ValidationError as exc:
        return _schema_error(exc, ["store_id='STR-1042', lookback_hours=24"])

    rls_err = _check_rls_or_error(tool_context, store_id=query.store_id)
    if rls_err:
        return rls_err

    ops_db = db or get_ops_db()
    store = ops_db.get_store(query.store_id)
    if not store:
        return _store_not_found_error(query.store_id, ops_db)

    return {
        "status": "ok",
        "feed": "pos_sales",
        "store_id": store["store_id"],
        "store_name": store["store_name"],
        "district_id": store["district_id"],
        "lookback_hours": query.lookback_hours,
        "daily_sales_usd": store["daily_sales_usd"],
        "sales_comp_pct": store["sales_comp_pct"],
        "active_winning_routine": store["active_winning_routine"],
    }


def fetch_margin_and_shrink_variance(
    store_id: str,
    lookback_hours: int = 24,
    tool_context: Any = None,
    *,
    db: SyntheticRetailOpsDB | None = None,
) -> dict[str, Any]:
    """Fetch gross margin variance (bps) and produce/total shrink vs. district peers.

    Used to diagnose P&L margin leaks and identify fresh-department shrink wins
    (such as outperforming the district average after a culling cadence rollout).

    Args:
        store_id: Store identifier matching ``STR-XXXX`` (e.g., ``STR-1042``).
        lookback_hours: Trailing telemetry window in hours (1 to 168; default 24).
        tool_context: ADK tool execution context used for session RLS enforcement.
        db: Optional database override for isolated unit testing.

    Returns:
        Dictionary containing ``gross_margin_pct``, ``margin_variance_bps``,
        ``produce_shrink_pct``, ``district_avg_shrink_pct``, ``shrink_delta_bps``,
        ``total_shrink_pct``, and ``labor_overtime_pct`` — or ``GuidedToolError``.
    """
    try:
        query = StoreSignalQuery(store_id=store_id, lookback_hours=lookback_hours)
    except ValidationError as exc:
        return _schema_error(exc, ["store_id='STR-1042', lookback_hours=24"])

    rls_err = _check_rls_or_error(tool_context, store_id=query.store_id)
    if rls_err:
        return rls_err

    ops_db = db or get_ops_db()
    store = ops_db.get_store(query.store_id)
    if not store:
        return _store_not_found_error(query.store_id, ops_db)

    shrink_delta_bps = round(
        (float(store["produce_shrink_pct"]) - float(store["district_avg_shrink_pct"])) * 100
    )
    return {
        "status": "ok",
        "feed": "margin_and_shrink",
        "store_id": store["store_id"],
        "store_name": store["store_name"],
        "gross_margin_pct": store["gross_margin_pct"],
        "margin_variance_bps": store["margin_variance_bps"],
        "produce_shrink_pct": store["produce_shrink_pct"],
        "district_avg_shrink_pct": store["district_avg_shrink_pct"],
        "produce_shrink_vs_district_bps": shrink_delta_bps,
        "total_shrink_pct": store["total_shrink_pct"],
        "labor_overtime_pct": store["labor_overtime_pct"],
        "shrink_performance_flag": "OUTPERFORMING_PEERS" if shrink_delta_bps <= -50 else "WATCH",
    }


def fetch_inbound_freight_manifest(
    store_id: str,
    lookback_hours: int = 24,
    tool_context: Any = None,
    *,
    db: SyntheticRetailOpsDB | None = None,
) -> dict[str, Any]:
    """Fetch scheduled and delayed inbound freight deliveries for a store.

    Surfaces late cold-chain/dairy or produce trailers, pallet counts, dock bays,
    and operational impact notes so the diagnostician can correlate freight delays
    with downstream shelf out-of-stocks or curbside fulfillment bottlenecks.

    Args:
        store_id: Store identifier matching ``STR-XXXX`` (e.g., ``STR-1042``).
        lookback_hours: Trailing telemetry window in hours (1 to 168; default 24).
        tool_context: ADK tool execution context used for session RLS enforcement.
        db: Optional database override for isolated unit testing.

    Returns:
        Dictionary with ``shipments`` list, ``delayed_count``, and
        ``max_delay_minutes`` — or a structured ``GuidedToolError``.
    """
    try:
        query = StoreSignalQuery(store_id=store_id, lookback_hours=lookback_hours)
    except ValidationError as exc:
        return _schema_error(exc, ["store_id='STR-1042', lookback_hours=24"])

    rls_err = _check_rls_or_error(tool_context, store_id=query.store_id)
    if rls_err:
        return rls_err

    ops_db = db or get_ops_db()
    if not ops_db.get_store(query.store_id):
        return _store_not_found_error(query.store_id, ops_db)

    shipments = ops_db.get_inbound_freight(query.store_id)
    delayed = [s for s in shipments if int(s["delay_minutes"]) > 0]
    return {
        "status": "ok",
        "feed": "inbound_freight",
        "store_id": query.store_id,
        "shipment_count": len(shipments),
        "delayed_count": len(delayed),
        "max_delay_minutes": max((int(s["delay_minutes"]) for s in shipments), default=0),
        "shipments": shipments,
    }


def fetch_curbside_fulfillment_queue(
    store_id: str,
    lookback_hours: int = 24,
    tool_context: Any = None,
    *,
    db: SyntheticRetailOpsDB | None = None,
) -> dict[str, Any]:
    """Fetch curbside pickup wait times, peak projections, SLA target, and staging load.

    Explicitly includes ``staging_utilization_pct`` so the Root-Cause Diagnostician
    can determine whether an afternoon wait-time warning is a true staging bottleneck
    (>80% utilization) or an upstream picking/freight correlation.

    Args:
        store_id: Store identifier matching ``STR-XXXX`` (e.g., ``STR-1042``).
        lookback_hours: Trailing telemetry window in hours (1 to 168; default 24).
        tool_context: ADK tool execution context used for session RLS enforcement.
        db: Optional database override for isolated unit testing.

    Returns:
        Dictionary containing ``current_avg_wait_min``, ``projected_peak_wait_min``,
        ``sla_target_min``, ``staging_utilization_pct``, and ``staging_bottleneck_likely``
        — or a structured ``GuidedToolError``.
    """
    try:
        query = StoreSignalQuery(store_id=store_id, lookback_hours=lookback_hours)
    except ValidationError as exc:
        return _schema_error(exc, ["store_id='STR-1042', lookback_hours=24"])

    rls_err = _check_rls_or_error(tool_context, store_id=query.store_id)
    if rls_err:
        return rls_err

    ops_db = db or get_ops_db()
    store = ops_db.get_store(query.store_id)
    if not store:
        return _store_not_found_error(query.store_id, ops_db)

    staging_pct = int(store["curbside_staging_utilization_pct"])
    projected = float(store["curbside_projected_peak_wait_min"])
    sla = float(store["curbside_sla_min"])
    return {
        "status": "ok",
        "feed": "curbside_fulfillment",
        "store_id": store["store_id"],
        "current_avg_wait_min": store["curbside_avg_wait_min"],
        "projected_peak_wait_min": projected,
        "sla_target_min": sla,
        "projected_sla_breach_min": round(max(0.0, projected - sla), 1),
        "staging_utilization_pct": staging_pct,
        "staging_bottleneck_likely": staging_pct >= 80,
    }


def fetch_workforce_shift_coverage(
    store_id: str,
    lookback_hours: int = 24,
    tool_context: Any = None,
    *,
    db: SyntheticRetailOpsDB | None = None,
) -> dict[str, Any]:
    """Fetch departmental shift coverage, open peak shifts, and cross-trained flex capacity.

    Automatically passes raw shift escalation notes through ``PIIRedactor`` so
    associate personal emails, phone numbers, and employee badge IDs are scrubbed
    before entering LLM context, structured logs, or long-term memory.

    Args:
        store_id: Store identifier matching ``STR-XXXX`` (e.g., ``STR-1042``).
        lookback_hours: Trailing telemetry window in hours (1 to 168; default 24).
        tool_context: ADK tool execution context used for session RLS enforcement.
        db: Optional database override for isolated unit testing.

    Returns:
        Dictionary containing ``shifts`` (PII-scrubbed), ``total_open_shifts``, and
        ``cross_trained_flex_pool`` — or a structured ``GuidedToolError``.
    """
    try:
        query = StoreSignalQuery(store_id=store_id, lookback_hours=lookback_hours)
    except ValidationError as exc:
        return _schema_error(exc, ["store_id='STR-1042', lookback_hours=24"])

    rls_err = _check_rls_or_error(tool_context, store_id=query.store_id)
    if rls_err:
        return rls_err

    ops_db = db or get_ops_db()
    if not ops_db.get_store(query.store_id):
        return _store_not_found_error(query.store_id, ops_db)

    redactor = get_pii_redactor()
    raw_shifts = ops_db.get_workforce_shifts(query.store_id)
    sanitized_shifts = [redactor.redact_payload(shift) for shift in raw_shifts]
    return {
        "status": "ok",
        "feed": "workforce_scheduling",
        "store_id": query.store_id,
        "total_open_shifts": sum(int(s["open_shifts"]) for s in sanitized_shifts),
        "cross_trained_flex_pool": sum(
            int(s["cross_trained_available"]) for s in sanitized_shifts
        ),
        "shifts": sanitized_shifts,
    }


def fetch_safety_compliance_exceptions(
    store_id: str,
    min_severity: str = "MEDIUM",
    tool_context: Any = None,
    *,
    db: SyntheticRetailOpsDB | None = None,
) -> dict[str, Any]:
    """Fetch open food-safety, cold-chain, fire-egress, and pricing compliance exceptions.

    Args:
        store_id: Store identifier matching ``STR-XXXX`` (e.g., ``STR-1042``).
        min_severity: Minimum exception severity to include (``LOW``, ``MEDIUM``,
            ``HIGH``, or ``CRITICAL``; default ``MEDIUM``).
        tool_context: ADK tool execution context used for session RLS enforcement.
        db: Optional database override for isolated unit testing.

    Returns:
        Dictionary with ``open_exception_count`` and ``exceptions`` list including
        ``due_in_hours`` and ``sop_reference`` — or a structured ``GuidedToolError``.
    """
    try:
        query = ComplianceQuery(store_id=store_id, min_severity=min_severity)  # type: ignore[arg-type]
    except ValidationError as exc:
        return _schema_error(exc, ["store_id='STR-1042', min_severity='HIGH'"])

    rls_err = _check_rls_or_error(tool_context, store_id=query.store_id)
    if rls_err:
        return rls_err

    ops_db = db or get_ops_db()
    if not ops_db.get_store(query.store_id):
        return _store_not_found_error(query.store_id, ops_db)

    exceptions = ops_db.get_compliance_exceptions(
        query.store_id, min_severity=query.min_severity
    )
    return {
        "status": "ok",
        "feed": "safety_compliance",
        "store_id": query.store_id,
        "min_severity": query.min_severity,
        "open_exception_count": len(exceptions),
        "exceptions": exceptions,
    }


def fetch_district_store_benchmark_outliers(
    district_id: str,
    metric_focus: str = "all",
    max_outliers: int = 5,
    tool_context: Any = None,
    *,
    db: SyntheticRetailOpsDB | None = None,
) -> dict[str, Any]:
    """Benchmark all stores in an authorized district to pinpoint outliers & top peers.

    Restricted to ``district_manager`` callers via Row-Level Security (RLS). Computes
    a composite operational health score across comp sales, produce shrink, curbside
    wait times, and labor overtime so District Managers immediately see which lagging
    stores need turnaround visits and which peer stores hold replicable playbooks.

    Args:
        district_id: District identifier matching ``DIST-REGION-XX`` (e.g., ``DIST-MIDWEST-04``).
        metric_focus: Ranking dimension (``all``, ``shrink``, ``curbside_wait``,
            ``sales_comp``, or ``labor_overtime``).
        max_outliers: Maximum number of store summaries returned (1 to 20; default 5).
        tool_context: ADK tool execution context used for session RLS enforcement.
        db: Optional database override for isolated unit testing.

    Returns:
        Dictionary containing ``top_performing_peer``, ``lowest_performing_outlier``,
        and ranked ``store_benchmarks`` (with director email PII scrubbed) — or a
        structured ``GuidedToolError``.
    """
    try:
        query = DistrictBenchmarkQuery(
            district_id=district_id,
            metric_focus=metric_focus,  # type: ignore[arg-type]
            max_outliers=max_outliers,
        )
    except ValidationError as exc:
        return _schema_error(
            exc, ["district_id='DIST-MIDWEST-04', metric_focus='all', max_outliers=5"]
        )

    rls_err = _check_rls_or_error(tool_context, district_id=query.district_id)
    if rls_err:
        return rls_err

    ops_db = db or get_ops_db()
    stores = ops_db.get_district_stores(query.district_id)
    if not stores:
        return GuidedToolError(
            error_code="INVALID_DISTRICT_ID",
            message=f"District '{query.district_id}' was not found.",
            recovery_instructions=(
                "Use one of the authorized district identifiers from valid_examples and retry."
            ),
            valid_examples=ops_db.list_valid_district_ids(),
            retryable=True,
        ).model_dump()

    ranked: list[dict[str, Any]] = []
    for st in stores:
        # Higher composite score = healthier store execution.
        health_score = round(
            100.0
            + float(st["sales_comp_pct"]) * 4.0
            - float(st["produce_shrink_pct"]) * 8.0
            - float(st["curbside_avg_wait_min"]) * 3.0
            - float(st["labor_overtime_pct"]) * 2.5,
            1,
        )
        ranked.append(
            {
                "store_id": st["store_id"],
                "store_name": st["store_name"],
                "composite_health_score": health_score,
                "sales_comp_pct": st["sales_comp_pct"],
                "margin_variance_bps": st["margin_variance_bps"],
                "produce_shrink_pct": st["produce_shrink_pct"],
                "curbside_avg_wait_min": st["curbside_avg_wait_min"],
                "labor_overtime_pct": st["labor_overtime_pct"],
                "active_winning_routine": st["active_winning_routine"],
            }
        )

    sort_key_map = {
        "all": lambda r: r["composite_health_score"],
        "shrink": lambda r: -r["produce_shrink_pct"],
        "curbside_wait": lambda r: -r["curbside_avg_wait_min"],
        "sales_comp": lambda r: r["sales_comp_pct"],
        "labor_overtime": lambda r: -r["labor_overtime_pct"],
    }
    ranked.sort(key=sort_key_map[query.metric_focus])

    return {
        "status": "ok",
        "feed": "district_benchmark",
        "district_id": query.district_id,
        "metric_focus": query.metric_focus,
        "store_count": len(ranked),
        "lowest_performing_outlier": ranked[0],
        "top_performing_peer": ranked[-1],
        "store_benchmarks": ranked[: query.max_outliers],
    }
