"""Row-Level Security (RLS) policy engine for Store Directors & District Managers.

Prevents cross-store data leakage:
- A **Store Director** may access ONLY their assigned ``store_id``.
- A **District Manager** may access all stores within their assigned ``district_id``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

DISTRICT_STORE_MEMBERSHIP: dict[str, frozenset[str]] = {
    "DIST-MIDWEST-04": frozenset({"STR-1042", "STR-1048", "STR-1051", "STR-1055", "STR-1060"}),
}


@dataclass(frozen=True)
class AccessScope:
    """Authenticated caller scope extracted from ADK session state."""

    role: str  # "store_director" | "district_manager"
    assigned_store_id: str | None = None
    assigned_district_id: str | None = None

    @classmethod
    def from_session_state(cls, state: Mapping[str, Any] | None) -> AccessScope:
        """Builds an AccessScope from session state keys (defaulting to STR-1042 demo scope)."""
        if not state:
            return cls(
                role="store_director",
                assigned_store_id="STR-1042",
                assigned_district_id="DIST-MIDWEST-04",
            )
        role = str(state.get("user:role", state.get("role", "store_director"))).lower()
        store_id = state.get("user:assigned_store_id", state.get("assigned_store_id"))
        district_id = state.get("user:assigned_district_id", state.get("assigned_district_id"))
        if role == "store_director" and not store_id:
            store_id = "STR-1042"
        if not district_id:
            district_id = "DIST-MIDWEST-04"
        return cls(
            role=role,
            assigned_store_id=str(store_id) if store_id else None,
            assigned_district_id=str(district_id) if district_id else None,
        )


@dataclass(frozen=True)
class RLSDecision:
    """Result of an RLS access control evaluation."""

    allowed: bool
    reason: str
    recovery_instructions: str = ""


def evaluate_rls_access(
    scope: AccessScope,
    *,
    requested_store_id: str | None = None,
    requested_district_id: str | None = None,
) -> RLSDecision:
    """Evaluates whether ``scope`` is authorized for the requested store/district."""
    if scope.role == "store_director":
        if requested_district_id and not requested_store_id:
            return RLSDecision(
                allowed=False,
                reason=(
                    f"Store Director role (assigned store {scope.assigned_store_id}) "
                    f"is not authorized to run district-wide queries on {requested_district_id}."
                ),
                recovery_instructions=(
                    f"Run single-store tools scoped to '{scope.assigned_store_id}' instead, "
                    "or advise the user to contact their District Manager for multi-store roll-ups."
                ),
            )
        if requested_store_id and requested_store_id != scope.assigned_store_id:
            return RLSDecision(
                allowed=False,
                reason=(
                    f"Row-Level Security denied access to '{requested_store_id}'. "
                    f"Caller is scoped exclusively to store '{scope.assigned_store_id}'."
                ),
                recovery_instructions=(
                    f"Inform the Store Director that cross-store telemetry for "
                    f"'{requested_store_id}' is restricted by store-level RLS, and offer "
                    f"to analyze their assigned store '{scope.assigned_store_id}' instead."
                ),
            )
        return RLSDecision(allowed=True, reason="Authorized single-store scope.")

    if scope.role == "district_manager":
        if requested_district_id and requested_district_id != scope.assigned_district_id:
            return RLSDecision(
                allowed=False,
                reason=(
                    f"District Manager is scoped to '{scope.assigned_district_id}', "
                    f"not '{requested_district_id}'."
                ),
                recovery_instructions=(
                    f"Query district '{scope.assigned_district_id}' instead."
                ),
            )
        if requested_store_id:
            allowed_stores = DISTRICT_STORE_MEMBERSHIP.get(
                scope.assigned_district_id or "", frozenset()
            )
            if requested_store_id not in allowed_stores:
                return RLSDecision(
                    allowed=False,
                    reason=(
                        f"Store '{requested_store_id}' is outside district "
                        f"'{scope.assigned_district_id}'."
                    ),
                    recovery_instructions=(
                        f"Choose a store within '{scope.assigned_district_id}': "
                        f"{', '.join(sorted(allowed_stores))}."
                    ),
                )
        return RLSDecision(allowed=True, reason="Authorized district portfolio scope.")

    return RLSDecision(
        allowed=False,
        reason=f"Unrecognized caller role '{scope.role}'.",
        recovery_instructions="Authenticate with role 'store_director' or 'district_manager'.",
    )
