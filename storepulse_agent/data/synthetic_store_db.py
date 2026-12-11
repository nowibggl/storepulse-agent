"""100% synthetic SQLite operational database for fictional NorthStar Retail.

Models five synthetic stores in district ``DIST-MIDWEST-04`` across six
operational feeds: POS Sales, Inbound Freight, Workforce Scheduling, Curbside
Fulfillment, Margin & Shrink Ledger, and Safety/Compliance Exceptions, plus an
audited intervention log for HITL-approved operational actions.

Security Note:
    All store names, metrics, shipment IDs, and associate placeholders are
    entirely fabricated for public demonstration and automated evaluation.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from storepulse_agent.config.settings import get_settings


class SyntheticRetailOpsDB:
    """Persistent SQLite database backing synthetic NorthStar Retail telemetry."""

    def __init__(self, db_path: Path | str = ":memory:") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._persistent_conn: sqlite3.Connection | None = (
            sqlite3.connect(":memory:", check_same_thread=False)
            if self.db_path == ":memory:"
            else None
        )
        self._initialize_schema_and_seed()

    def _connect(self) -> sqlite3.Connection:
        if self._persistent_conn is not None:
            conn = self._persistent_conn
        else:
            conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _close_if_needed(self, conn: sqlite3.Connection) -> None:
        if self._persistent_conn is None:
            conn.close()

    def _initialize_schema_and_seed(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS stores (
                    store_id TEXT PRIMARY KEY,
                    store_name TEXT NOT NULL,
                    district_id TEXT NOT NULL,
                    store_director_name TEXT NOT NULL,
                    store_director_email TEXT NOT NULL,
                    daily_sales_usd REAL NOT NULL,
                    sales_comp_pct REAL NOT NULL,
                    gross_margin_pct REAL NOT NULL,
                    margin_variance_bps INTEGER NOT NULL,
                    produce_shrink_pct REAL NOT NULL,
                    district_avg_shrink_pct REAL NOT NULL,
                    total_shrink_pct REAL NOT NULL,
                    curbside_avg_wait_min REAL NOT NULL,
                    curbside_projected_peak_wait_min REAL NOT NULL,
                    curbside_sla_min REAL NOT NULL,
                    curbside_staging_utilization_pct INTEGER NOT NULL,
                    labor_overtime_pct REAL NOT NULL,
                    active_winning_routine TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS inbound_freight (
                    shipment_id TEXT PRIMARY KEY,
                    store_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    carrier_code TEXT NOT NULL,
                    scheduled_arrival TEXT NOT NULL,
                    delay_minutes INTEGER NOT NULL,
                    pallet_count INTEGER NOT NULL,
                    priority TEXT NOT NULL,
                    dock_bay TEXT NOT NULL,
                    status TEXT NOT NULL,
                    impact_summary TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS workforce_shifts (
                    shift_id TEXT PRIMARY KEY,
                    store_id TEXT NOT NULL,
                    department TEXT NOT NULL,
                    window_label TEXT NOT NULL,
                    scheduled_headcount INTEGER NOT NULL,
                    actual_headcount INTEGER NOT NULL,
                    open_shifts INTEGER NOT NULL,
                    cross_trained_available INTEGER NOT NULL,
                    lead_contact_note TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS compliance_exceptions (
                    exception_id TEXT PRIMARY KEY,
                    store_id TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    title TEXT NOT NULL,
                    due_in_hours INTEGER NOT NULL,
                    sop_reference TEXT NOT NULL,
                    status TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS intervention_audit_log (
                    action_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    store_id TEXT NOT NULL,
                    district_id TEXT,
                    approved_by TEXT NOT NULL,
                    trace_id TEXT,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL
                );
                """
            )
            existing = conn.execute("SELECT COUNT(*) FROM stores").fetchone()[0]
            if existing == 0:
                self._seed_synthetic_records(conn)
            conn.commit()
        finally:
            self._close_if_needed(conn)

    def _seed_synthetic_records(self, conn: sqlite3.Connection) -> None:
        stores = [
            (
                "STR-1042",
                "Oakridge Commons",
                "DIST-MIDWEST-04",
                "Maya Lin",
                "maya.lin@northstar-retail.example",
                148_900.0,
                3.4,
                26.8,
                +35,
                1.4,
                2.6,
                1.9,
                4.6,
                11.4,
                5.0,
                58,
                2.1,
                "Morning 6:00 AM Produce Freshness Culling Cadence (PB-FRESH-01)",
            ),
            (
                "STR-1048",
                "Cedar Park",
                "DIST-MIDWEST-04",
                "Devon Patel",
                "devon.patel@northstar-retail.example",
                162_400.0,
                5.1,
                27.4,
                +62,
                1.3,
                2.6,
                1.6,
                3.8,
                4.4,
                5.0,
                52,
                1.4,
                "Cross-Department Peak Pick Wave Flexing (PB-CURBSIDE-02) & Morning Culling",
            ),
            (
                "STR-1051",
                "Riverbend Plaza",
                "DIST-MIDWEST-04",
                "Jordan Brooks",
                "jordan.brooks@northstar-retail.example",
                119_200.0,
                -4.2,
                24.1,
                -145,
                3.9,
                2.6,
                3.4,
                9.8,
                14.2,
                5.0,
                84,
                14.0,
                "None — trailing district benchmarks across shrink, wait time, and overtime",
            ),
            (
                "STR-1055",
                "Lakeview Market",
                "DIST-MIDWEST-04",
                "Elena Morales",
                "elena.morales@northstar-retail.example",
                141_500.0,
                1.8,
                26.2,
                +10,
                2.3,
                2.6,
                2.2,
                4.9,
                5.4,
                5.0,
                61,
                2.8,
                "Automated Markdown Timing on Bakery Surplus (PB-MARGIN-01)",
            ),
            (
                "STR-1060",
                "Maple Grove",
                "DIST-MIDWEST-04",
                "Samuel Okafor",
                "samuel.okafor@northstar-retail.example",
                133_800.0,
                -0.9,
                25.0,
                -78,
                2.8,
                2.6,
                2.7,
                5.7,
                7.9,
                5.0,
                67,
                5.3,
                "Evening Pallet Pre-Staging Protocol (PB-FREIGHT-01)",
            ),
        ]
        conn.executemany(
            """
            INSERT INTO stores VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            stores,
        )

        freight_rows = [
            (
                "FRT-8821",
                "STR-1042",
                "Cold-Chain Dairy & Chilled",
                "NS-COLD-07",
                "05:30",
                95,
                6,
                "P2_STANDARD",
                "BAY-2",
                "DELAYED_IN_TRANSIT",
                "Delayed dairy pallets directly impact afternoon curbside substitution rate.",
            ),
            (
                "FRT-8824",
                "STR-1042",
                "Dry Grocery Replenishment",
                "NS-DRY-12",
                "06:00",
                0,
                11,
                "P2_STANDARD",
                "BAY-1",
                "UNLOADED",
                "On-schedule dry grocery unload completed at 06:45.",
            ),
            (
                "FRT-8902",
                "STR-1051",
                "Fresh Produce & Floral",
                "NS-COLD-03",
                "05:00",
                130,
                8,
                "P1_HIGH",
                "BAY-1",
                "DELAYED_AT_DOCK",
                "Unloaded 2+ hours late with no receiving dock prioritization; elevated shrink.",
            ),
            (
                "FRT-8910",
                "STR-1060",
                "Seasonal General Merchandise",
                "NS-GM-04",
                "07:00",
                25,
                9,
                "P2_STANDARD",
                "BAY-3",
                "ARRIVED",
                "Minor arrival delay; no chilled-goods exposure.",
            ),
        ]
        conn.executemany(
            "INSERT INTO inbound_freight VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            freight_rows,
        )

        # Note: Synthetic PII strings are deliberately included in raw shift notes
        # to validate and demonstrate active DLP/regex redaction before logging & memory!
        shift_rows = [
            (
                "SHF-441",
                "STR-1042",
                "Curbside Fulfillment",
                "14:00-18:00 Peak Wave",
                8,
                6,
                2,
                0,
                "Unfilled shift escalation contact: alex.rivera@northstar-retail.example "
                "(555-014-8821, badge EMP-784210)",
            ),
            (
                "SHF-442",
                "STR-1042",
                "General Merchandise",
                "14:00-18:00 Afternoon",
                9,
                9,
                0,
                3,
                "3 associates cross-trained in Curbside picking available for 2-hour flex.",
            ),
            (
                "SHF-443",
                "STR-1042",
                "Produce",
                "06:00-14:00 Morning",
                5,
                5,
                0,
                1,
                "Full staffing; morning culling routine completed ahead of schedule.",
            ),
            (
                "SHF-511",
                "STR-1051",
                "Curbside Fulfillment",
                "13:00-19:00 Peak Wave",
                7,
                4,
                3,
                0,
                "High unplanned call-outs driving overtime surge; contact "
                "taylor.chen@northstar-retail.example (555-019-4432, badge EMP-903112)",
            ),
            (
                "SHF-512",
                "STR-1051",
                "General Merchandise",
                "13:00-19:00 Afternoon",
                7,
                7,
                0,
                2,
                "2 associates cross-trained for curbside support.",
            ),
            (
                "SHF-481",
                "STR-1048",
                "Curbside Fulfillment",
                "14:00-18:00 Peak Wave",
                8,
                8,
                0,
                2,
                "Optimal shift alignment via PB-CURBSIDE-02 flex roster.",
            ),
        ]
        conn.executemany(
            "INSERT INTO workforce_shifts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            shift_rows,
        )

        compliance_rows = [
            (
                "CMP-209",
                "STR-1042",
                "Cold-Chain Food Safety",
                "HIGH",
                "Dairy Cooler #2 secondary digital temperature audit overdue",
                3,
                "PB-COMPLIANCE-01",
                "OPEN",
            ),
            (
                "CMP-214",
                "STR-1051",
                "Backroom Fire Egress & Safety",
                "CRITICAL",
                "Receiving Bay 2 pallet overflow within 36-inch fire exit clearance zone",
                1,
                "PB-COMPLIANCE-02",
                "OPEN",
            ),
            (
                "CMP-215",
                "STR-1051",
                "Cold-Chain Food Safety",
                "HIGH",
                "Produce cooler condensation log missed for overnight shift",
                2,
                "PB-COMPLIANCE-01",
                "OPEN",
            ),
            (
                "CMP-220",
                "STR-1060",
                "Pricing Accuracy Audit",
                "MEDIUM",
                "Seasonal endcap promotional shelf tags pending verification",
                6,
                "PB-MARGIN-01",
                "OPEN",
            ),
        ]
        conn.executemany(
            "INSERT INTO compliance_exceptions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            compliance_rows,
        )

    # ------------------------------------------------------------------
    # Query Methods
    # ------------------------------------------------------------------

    def get_store(self, store_id: str) -> dict[str, Any] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM stores WHERE store_id = ?", (store_id,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            self._close_if_needed(conn)

    def list_valid_store_ids(self) -> list[str]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT store_id FROM stores ORDER BY store_id").fetchall()
            return [str(r["store_id"]) for r in rows]
        finally:
            self._close_if_needed(conn)

    def list_valid_district_ids(self) -> list[str]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT DISTINCT district_id FROM stores ORDER BY district_id"
            ).fetchall()
            return [str(r["district_id"]) for r in rows]
        finally:
            self._close_if_needed(conn)

    def get_district_stores(self, district_id: str) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM stores WHERE district_id = ? ORDER BY store_id",
                (district_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            self._close_if_needed(conn)

    def get_inbound_freight(self, store_id: str) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM inbound_freight WHERE store_id = ? ORDER BY delay_minutes DESC",
                (store_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            self._close_if_needed(conn)

    def get_workforce_shifts(self, store_id: str) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM workforce_shifts WHERE store_id = ? ORDER BY open_shifts DESC",
                (store_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            self._close_if_needed(conn)

    def get_compliance_exceptions(
        self, store_id: str, min_severity: str = "MEDIUM"
    ) -> list[dict[str, Any]]:
        rank = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
        threshold = rank.get(min_severity, 2)
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM compliance_exceptions WHERE store_id = ? AND status = 'OPEN'",
                (store_id,),
            ).fetchall()
            return [dict(r) for r in rows if rank.get(str(r["severity"]), 0) >= threshold]
        finally:
            self._close_if_needed(conn)

    # ------------------------------------------------------------------
    # Audited Mutation Methods (Invoked Only After HITL Confirmation)
    # ------------------------------------------------------------------

    def apply_labor_reassignment(
        self,
        *,
        store_id: str,
        source_department: str,
        target_department: str,
        associate_count: int,
        window_label: str,
        approved_by: str,
        trace_id: str,
        justification: str,
    ) -> dict[str, Any]:
        conn = self._connect()
        try:
            source_row = conn.execute(
                """
                SELECT shift_id, cross_trained_available
                FROM workforce_shifts
                WHERE store_id = ? AND department = ?
                """,
                (store_id, source_department),
            ).fetchone()
            if not source_row:
                return {"ok": False, "reason": "SOURCE_DEPARTMENT_NOT_FOUND"}
            available = int(source_row["cross_trained_available"])
            if associate_count > available:
                return {
                    "ok": False,
                    "reason": "INSUFFICIENT_CROSS_TRAINED",
                    "available": available,
                }

            conn.execute(
                """
                UPDATE workforce_shifts
                SET cross_trained_available = cross_trained_available - ?
                WHERE shift_id = ?
                """,
                (associate_count, source_row["shift_id"]),
            )
            conn.execute(
                """
                UPDATE workforce_shifts
                SET actual_headcount = actual_headcount + ?,
                    open_shifts = MAX(0, open_shifts - ?)
                WHERE store_id = ? AND department = ?
                """,
                (associate_count, associate_count, store_id, target_department),
            )
            action_id = self._record_audit_locked(
                conn,
                action_type="LABOR_SHIFT_REASSIGNMENT",
                store_id=store_id,
                district_id=None,
                approved_by=approved_by,
                trace_id=trace_id,
                payload={
                    "source_department": source_department,
                    "target_department": target_department,
                    "associate_count": associate_count,
                    "window_label": window_label,
                    "justification": justification,
                },
            )
            conn.commit()
            return {"ok": True, "action_id": action_id}
        finally:
            self._close_if_needed(conn)

    def update_freight_priority(
        self,
        *,
        store_id: str,
        shipment_id: str,
        new_priority: str,
        dock_bay: str,
        approved_by: str,
        trace_id: str,
        reason: str,
    ) -> dict[str, Any]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT shipment_id, status FROM inbound_freight WHERE store_id = ? AND shipment_id = ?",
                (store_id, shipment_id),
            ).fetchone()
            if not row:
                return {"ok": False, "reason": "SHIPMENT_NOT_FOUND"}
            conn.execute(
                """
                UPDATE inbound_freight
                SET priority = ?, dock_bay = ?, status = 'PRIORITIZED_FOR_UNLOAD'
                WHERE store_id = ? AND shipment_id = ?
                """,
                (new_priority, dock_bay, store_id, shipment_id),
            )
            action_id = self._record_audit_locked(
                conn,
                action_type="FREIGHT_UNLOAD_PRIORITY",
                store_id=store_id,
                district_id=None,
                approved_by=approved_by,
                trace_id=trace_id,
                payload={
                    "shipment_id": shipment_id,
                    "new_priority": new_priority,
                    "dock_bay": dock_bay,
                    "reason": reason,
                },
            )
            conn.commit()
            return {"ok": True, "action_id": action_id}
        finally:
            self._close_if_needed(conn)

    def record_turnaround_plan(
        self,
        *,
        district_id: str,
        target_store_id: str,
        benchmark_store_id: str,
        playbook_ids: list[str],
        visit_focus_items: list[str],
        approved_by: str,
        trace_id: str,
    ) -> int:
        conn = self._connect()
        try:
            action_id = self._record_audit_locked(
                conn,
                action_type="TURNAROUND_PLAN_PUBLISHED",
                store_id=target_store_id,
                district_id=district_id,
                approved_by=approved_by,
                trace_id=trace_id,
                payload={
                    "benchmark_store_id": benchmark_store_id,
                    "playbook_ids": playbook_ids,
                    "visit_focus_items": visit_focus_items,
                },
            )
            conn.commit()
            return action_id
        finally:
            self._close_if_needed(conn)

    def list_audit_log(self, limit: int = 20) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM intervention_audit_log ORDER BY action_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            self._close_if_needed(conn)

    def _record_audit_locked(
        self,
        conn: sqlite3.Connection,
        *,
        action_type: str,
        store_id: str,
        district_id: str | None,
        approved_by: str,
        trace_id: str,
        payload: dict[str, Any],
    ) -> int:
        cursor = conn.execute(
            """
            INSERT INTO intervention_audit_log
                (created_at, action_type, store_id, district_id, approved_by, trace_id, payload_json, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                action_type,
                store_id,
                district_id,
                approved_by,
                trace_id,
                json.dumps(payload),
                "EXECUTED",
            ),
        )
        return int(cursor.lastrowid or 0)


@lru_cache(maxsize=1)
def get_ops_db() -> SyntheticRetailOpsDB:
    """Returns the singleton synthetic operational SQLite database instance."""
    settings = get_settings()
    return SyntheticRetailOpsDB(db_path=settings.ops_db_path)
