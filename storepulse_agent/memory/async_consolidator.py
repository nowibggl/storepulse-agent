"""Non-blocking asynchronous memory generation and consolidation pipeline.

Expensive long-term memory extraction (distilling resolved store incidents,
verified root causes, and winning playbooks into Vertex AI Memory Bank or local
persistent SQLite memory) runs as background ``asyncio.Task`` workers so user-
facing daily briefs return immediately with zero UI blocking. All memory entries
pass through ``PIIRedactor`` before persistence.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storepulse_agent.config.settings import get_settings
from storepulse_agent.observability.logging import get_logger
from storepulse_agent.observability.pii_redactor import PIIRedactor, get_pii_redactor
from storepulse_agent.observability.tracing import get_tracer

try:
    from google.adk.plugins.base_plugin import BasePlugin  # type: ignore[import-untyped]
except ImportError:

    class BasePlugin:  # type: ignore[no-redef]
        def __init__(self, name: str) -> None:
            self.name = name


@dataclass(frozen=True)
class ConsolidatedMemoryFact:
    """PII-scrubbed long-term operational memory persisted across sessions."""

    session_id: str
    user_id: str
    store_id: str
    fact_summary: str
    tags: tuple[str, ...]
    created_at: str


class PersistentMemoryStore:
    """SQLite-backed long-term memory table mirroring Vertex AI Memory Bank locally."""

    def __init__(self, db_path: Path | str = ":memory:") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._persistent_conn: sqlite3.Connection | None = (
            sqlite3.connect(":memory:", check_same_thread=False)
            if self.db_path == ":memory:"
            else None
        )
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = (
            self._persistent_conn
            if self._persistent_conn is not None
            else sqlite3.connect(self.db_path)
        )
        conn.row_factory = sqlite3.Row
        return conn

    def _close_if_needed(self, conn: sqlite3.Connection) -> None:
        if self._persistent_conn is None:
            conn.close()

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS consolidated_memories (
                    memory_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    store_id TEXT NOT NULL,
                    fact_summary TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()
        finally:
            self._close_if_needed(conn)

    def save_fact(self, fact: ConsolidatedMemoryFact) -> int:
        conn = self._connect()
        try:
            cursor = conn.execute(
                """
                INSERT INTO consolidated_memories
                    (session_id, user_id, store_id, fact_summary, tags_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    fact.session_id,
                    fact.user_id,
                    fact.store_id,
                    fact.fact_summary,
                    json.dumps(list(fact.tags)),
                    fact.created_at,
                ),
            )
            conn.commit()
            return int(cursor.lastrowid or 0)
        finally:
            self._close_if_needed(conn)

    def query_facts(
        self, *, store_id: str | None = None, limit: int = 10
    ) -> list[ConsolidatedMemoryFact]:
        conn = self._connect()
        try:
            if store_id:
                rows = conn.execute(
                    """
                    SELECT * FROM consolidated_memories
                    WHERE store_id = ?
                    ORDER BY memory_id DESC LIMIT ?
                    """,
                    (store_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM consolidated_memories ORDER BY memory_id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [
                ConsolidatedMemoryFact(
                    session_id=str(r["session_id"]),
                    user_id=str(r["user_id"]),
                    store_id=str(r["store_id"]),
                    fact_summary=str(r["fact_summary"]),
                    tags=tuple(json.loads(r["tags_json"])),
                    created_at=str(r["created_at"]),
                )
                for r in rows
            ]
        finally:
            self._close_if_needed(conn)


class AsyncMemoryConsolidator:
    """Dispatches non-blocking background tasks for PII-scrubbed memory consolidation."""

    def __init__(
        self,
        *,
        local_store: PersistentMemoryStore | None = None,
        adk_memory_service: Any | None = None,
        pii_redactor: PIIRedactor | None = None,
    ) -> None:
        settings = get_settings()
        self._local_store = local_store or PersistentMemoryStore(
            db_path=settings.memory_db_path
        )
        self._adk_memory_service = adk_memory_service
        self._redactor = pii_redactor or get_pii_redactor()
        self._logger = get_logger("storepulse.memory.consolidator")
        self._tracer = get_tracer("storepulse.memory.consolidator")
        self._background_tasks: set[asyncio.Task[Any]] = set()

    def schedule_consolidation(
        self,
        *,
        session_id: str,
        user_id: str,
        store_id: str,
        raw_summary: str,
        tags: tuple[str, ...] = ("daily_pulse",),
        adk_session: Any | None = None,
    ) -> asyncio.Task[int]:
        """Schedules memory consolidation asynchronously without blocking caller latency."""
        task = asyncio.create_task(
            self._consolidate_worker(
                session_id=session_id,
                user_id=user_id,
                store_id=store_id,
                raw_summary=raw_summary,
                tags=tags,
                adk_session=adk_session,
            ),
            name=f"consolidate-memory-{session_id}",
        )
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        self._logger.info(
            "async_memory_consolidation_scheduled",
            session_id=session_id,
            store_id=store_id,
            pending_tasks=len(self._background_tasks),
        )
        return task

    async def _consolidate_worker(
        self,
        *,
        session_id: str,
        user_id: str,
        store_id: str,
        raw_summary: str,
        tags: tuple[str, ...],
        adk_session: Any | None,
    ) -> int:
        """Background coroutine: scrubs PII, writes to local SQLite & ADK Memory Bank."""
        with self._tracer.start_as_current_span(
            "storepulse.memory.async_consolidate",
            attributes={"session.id": session_id, "store.id": store_id},
        ):
            # Yield immediately so foreground response delivery completes first.
            await asyncio.sleep(0)
            redaction = self._redactor.redact_text_with_report(raw_summary)
            fact = ConsolidatedMemoryFact(
                session_id=session_id,
                user_id=user_id,
                store_id=store_id,
                fact_summary=redaction.redacted_text,
                tags=tags,
                created_at=datetime.now(timezone.utc).isoformat(),
            )
            memory_id = await asyncio.to_thread(self._local_store.save_fact, fact)

            if self._adk_memory_service is not None and adk_session is not None:
                try:
                    await self._adk_memory_service.add_session_to_memory(adk_session)
                except Exception as exc:
                    self._logger.warning(
                        "adk_memory_bank_sync_skipped",
                        session_id=session_id,
                        reason=type(exc).__name__,
                    )

            self._logger.info(
                "async_memory_consolidation_completed",
                memory_id=memory_id,
                session_id=session_id,
                store_id=store_id,
                pii_redactions=redaction.redactions_applied,
                redaction_engine=redaction.engine,
            )
            return memory_id

    async def flush(self, timeout_seconds: float = 5.0) -> None:
        """Awaits all in-flight background consolidation tasks (for tests & clean shutdown)."""
        if not self._background_tasks:
            return
        await asyncio.wait_for(
            asyncio.gather(*list(self._background_tasks), return_exceptions=True),
            timeout=timeout_seconds,
        )

    @property
    def local_store(self) -> PersistentMemoryStore:
        return self._local_store


class AsyncMemoryConsolidationPlugin(BasePlugin):
    """ADK App plugin that launches background memory consolidation after each run."""

    def __init__(
        self,
        consolidator: AsyncMemoryConsolidator | None = None,
        *,
        name: str = "storepulse_async_memory_consolidation",
    ) -> None:
        super().__init__(name=name)
        self.consolidator = consolidator or AsyncMemoryConsolidator()

    async def after_run_callback(self, *, invocation_context: Any) -> None:
        session = getattr(invocation_context, "session", None)
        if session is None:
            return
        state = getattr(session, "state", {}) or {}
        summary = (
            state.get("draft_store_brief")
            or state.get("root_cause_diagnosis")
            or state.get("district_turnaround_brief")
        )
        if not summary:
            return

        store_id = str(state.get("user:assigned_store_id", "STR-1042"))
        self.consolidator.schedule_consolidation(
            session_id=str(getattr(session, "id", "unknown-session")),
            user_id=str(getattr(session, "user_id", "unknown-user")),
            store_id=store_id,
            raw_summary=str(summary),
            tags=("adk_run_consolidation", store_id),
            adk_session=session,
        )
