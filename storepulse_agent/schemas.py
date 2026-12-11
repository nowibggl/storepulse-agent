"""Explicit JSON schemas (Pydantic v2) for StorePulse AI tools and agent outputs.

Every tool boundary validates inputs and outputs through strict schemas with
``extra="forbid"``, regex-validated domain identifiers, and explicit bounds so
LLMs receive deterministic constraints and actionable recovery guidance on error.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

STORE_ID_PATTERN = r"^STR-\d{4}$"
DISTRICT_ID_PATTERN = r"^DIST-[A-Z]+-\d{2}$"
SHIPMENT_ID_PATTERN = r"^FRT-\d{4}$"
PLAYBOOK_ID_PATTERN = r"^PB-[A-Z]+-\d{2}$"


class StrictSchema(BaseModel):
    """Base schema enforcing strict field validation and JSON Schema export."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------------------------------------------------------------------
# Guided Error Schema (Tool -> LLM Recovery Contract)
# ---------------------------------------------------------------------------


class GuidedToolError(StrictSchema):
    """Structured error returned to the LLM with explicit recovery instructions."""

    status: Literal["error"] = "error"
    error_code: Literal[
        "INVALID_INPUT_SCHEMA",
        "INVALID_STORE_ID",
        "INVALID_DISTRICT_ID",
        "RLS_SCOPE_VIOLATION",
        "RESOURCE_NOT_FOUND",
        "STALE_SIGNAL_FEED",
        "SHIFT_CONFLICT",
        "CONFIRMATION_REQUIRED",
        "CONFIRMATION_REJECTED",
        "INTERNAL_TOOL_ERROR",
    ]
    message: str = Field(..., description="Human- and LLM-readable explanation of what failed.")
    recovery_instructions: str = Field(
        ...,
        description="Step-by-step corrective action the agent should take next.",
    )
    valid_examples: list[str] = Field(
        default_factory=list,
        description="Concrete valid parameter examples to help the LLM self-correct.",
    )
    retryable: bool = Field(
        default=True,
        description="Whether retrying with corrected arguments is expected to succeed.",
    )


# ---------------------------------------------------------------------------
# Tool Input Schemas
# ---------------------------------------------------------------------------


class StoreSignalQuery(StrictSchema):
    """Validated query parameters for single-store operational signal retrieval."""

    store_id: str = Field(
        ...,
        pattern=STORE_ID_PATTERN,
        description="Synthetic NorthStar Retail store identifier (format: STR-XXXX, e.g., STR-1042).",
    )
    lookback_hours: int = Field(
        default=24,
        ge=1,
        le=168,
        description="Number of trailing hours of operational telemetry to analyze (1 to 168).",
    )


class DistrictBenchmarkQuery(StrictSchema):
    """Validated query parameters for cross-store district outlier benchmarking."""

    district_id: str = Field(
        ...,
        pattern=DISTRICT_ID_PATTERN,
        description="Synthetic district identifier (format: DIST-REGION-XX, e.g., DIST-MIDWEST-04).",
    )
    metric_focus: Literal["all", "shrink", "curbside_wait", "sales_comp", "labor_overtime"] = Field(
        default="all",
        description="Primary KPI dimension used to rank outlier stores and top-performing peers.",
    )
    max_outliers: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum number of store profiles to return in the benchmark roll-up.",
    )


class ComplianceQuery(StrictSchema):
    """Validated query parameters for store safety and compliance exception lookup."""

    store_id: str = Field(
        ...,
        pattern=STORE_ID_PATTERN,
        description="Store identifier to inspect (format: STR-XXXX).",
    )
    min_severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = Field(
        default="MEDIUM",
        description="Minimum severity threshold for returned compliance exceptions.",
    )


class PlaybookSearchQuery(StrictSchema):
    """Validated query for semantic SOP and winning-playbook retrieval."""

    query: str = Field(
        ...,
        min_length=3,
        max_length=300,
        description="Natural-language description of the root cause or operational problem.",
    )
    domain: Literal["all", "curbside", "fresh_shrink", "freight", "labor", "compliance", "margin"] = (
        Field(
            default="all",
            description="Optional operational domain filter to narrow playbook retrieval.",
        )
    )
    top_k: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum number of ranked SOP playbooks to retrieve.",
    )


class DepartmentHandoffNoteRequest(StrictSchema):
    """Validated request to draft a non-destructive coaching or delegation note."""

    store_id: str = Field(..., pattern=STORE_ID_PATTERN)
    recipient_role: Literal[
        "Produce Lead",
        "Curbside Fulfillment Lead",
        "Receiving & Freight Lead",
        "General Merchandise Lead",
        "Store Operations Lead",
    ]
    note_type: Literal["recognition", "action_handoff", "compliance_followup"]
    summary: str = Field(..., min_length=10, max_length=600)
    evidence_citations: list[str] = Field(..., min_length=1, max_length=6)


class LaborShiftReassignmentRequest(StrictSchema):
    """High-stakes HITL-gated request to flex associate coverage across departments."""

    store_id: str = Field(..., pattern=STORE_ID_PATTERN)
    source_department: Literal[
        "General Merchandise", "Center Store", "Front End", "Seasonal"
    ]
    target_department: Literal["Curbside Fulfillment", "Receiving", "Produce", "Front End"]
    associate_count: int = Field(..., ge=1, le=6)
    window_start_hour: int = Field(..., ge=5, le=22)
    window_end_hour: int = Field(..., ge=6, le=23)
    justification: str = Field(..., min_length=15, max_length=500)

    @field_validator("window_end_hour")
    @classmethod
    def _validate_window(cls, end_hour: int, info: Any) -> int:
        start_hour = info.data.get("window_start_hour")
        if start_hour is not None and end_hour <= start_hour:
            raise ValueError("window_end_hour must be strictly greater than window_start_hour.")
        return end_hour


class FreightUnloadPriorityRequest(StrictSchema):
    """High-stakes HITL-gated request to reprioritize dock unload sequence."""

    store_id: str = Field(..., pattern=STORE_ID_PATTERN)
    shipment_id: str = Field(..., pattern=SHIPMENT_ID_PATTERN)
    new_priority: Literal["P0_IMMEDIATE", "P1_HIGH", "P2_STANDARD"]
    dock_bay: Literal["BAY-1", "BAY-2", "BAY-3"]
    reason: str = Field(..., min_length=15, max_length=400)


class TurnaroundPlanPublicationRequest(StrictSchema):
    """High-stakes HITL-gated request to publish a district turnaround agenda."""

    district_id: str = Field(..., pattern=DISTRICT_ID_PATTERN)
    target_store_id: str = Field(..., pattern=STORE_ID_PATTERN)
    benchmark_store_id: str = Field(..., pattern=STORE_ID_PATTERN)
    playbook_ids: list[str] = Field(..., min_length=1, max_length=5)
    visit_focus_items: list[str] = Field(..., min_length=1, max_length=5)

    @field_validator("playbook_ids")
    @classmethod
    def _validate_playbook_ids(cls, items: list[str]) -> list[str]:
        pattern = re.compile(PLAYBOOK_ID_PATTERN)
        for item in items:
            if not pattern.match(item):
                raise ValueError(f"Invalid playbook ID '{item}'. Expected format PB-AREA-XX.")
        return items


# ---------------------------------------------------------------------------
# Structured Agent Output Schemas
# ---------------------------------------------------------------------------


class SignalCorrelation(StrictSchema):
    """Single correlated causal finding backed by multiple operational feeds."""

    issue_title: str = Field(..., description="Short headline for the detected issue.")
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    root_cause: str = Field(
        ..., description="True underlying cause explaining WHY the metric moved."
    )
    false_alarm_ruled_out: str = Field(
        ..., description="Single-dashboard symptom explicitly ruled out by correlation."
    )
    supporting_signals: list[str] = Field(
        ...,
        min_length=2,
        description="At least two distinct operational feeds verifying the diagnosis.",
    )
    recommended_playbook_id: str | None = Field(
        default=None, description="Verified playbook ID retrieved from vector knowledge base."
    )


class RecommendedAction(StrictSchema):
    """Concrete, scoped next-best action with HITL execution classification."""

    action_title: str
    owner_role: str
    expected_impact: str
    requires_human_confirmation: bool = Field(
        ...,
        description="True when executing this action mutates schedules, freight, or formal plans.",
    )
    tool_to_invoke: str | None = Field(
        default=None,
        description="Exact tool name to run if the manager approves execution.",
    )


class DailyStorePulseBrief(StrictSchema):
    """Canonical structured brief: What's Good, What's Not, and Next-Best Actions."""

    store_id: str = Field(..., pattern=STORE_ID_PATTERN)
    store_name: str
    whats_good_to_reinforce: list[str] = Field(
        ...,
        min_length=1,
        description="Verified store wins and winning routines worth recognizing today.",
    )
    whats_not_multi_signal_root_causes: list[SignalCorrelation] = Field(
        ...,
        min_length=1,
        description="Correlated operational exceptions with root causes and ruled-out noise.",
    )
    recommended_next_best_actions: list[RecommendedAction] = Field(
        ...,
        min_length=1,
        max_length=3,
        description="Top 1-3 prioritized controllable actions for the next 24-72 hours.",
    )
    confidence_score: float = Field(..., ge=0.0, le=1.0)


class SelfEvalVerdict(StrictSchema):
    """Structured output of the Self-Evaluation Quality Critic inside LoopAgent."""

    passed: bool = Field(..., description="True if quality score >= 0.85 with zero policy issues.")
    overall_score: float = Field(..., ge=0.0, le=1.0)
    multi_signal_grounded: bool
    rls_scope_clean: bool
    pii_free: bool
    revision_feedback: str = Field(
        ..., description="Actionable revision instructions if passed=False, else 'APPROVED'."
    )


def export_all_json_schemas() -> dict[str, dict[str, Any]]:
    """Exports strict JSON Schema definitions for documentation and automated checks."""
    models: list[type[BaseModel]] = [
        GuidedToolError,
        StoreSignalQuery,
        DistrictBenchmarkQuery,
        ComplianceQuery,
        PlaybookSearchQuery,
        DepartmentHandoffNoteRequest,
        LaborShiftReassignmentRequest,
        FreightUnloadPriorityRequest,
        TurnaroundPlanPublicationRequest,
        DailyStorePulseBrief,
        SelfEvalVerdict,
    ]
    return {model.__name__: model.model_json_schema() for model in models}
