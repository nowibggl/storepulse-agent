"""Unit tests for Persistent Vector Store, Async Memory Consolidation & Compaction."""

from __future__ import annotations

import asyncio

import pytest

from storepulse_agent.memory.async_consolidator import AsyncMemoryConsolidator
from storepulse_agent.memory.compaction import COMPACTION_PROMPT_TEMPLATE
from storepulse_agent.memory.vector_store import PlaybookVectorStore


def test_persistent_vector_store_retrieves_relevant_playbooks(tmp_path) -> None:
    db_file = tmp_path / "playbooks.db"
    store_writer = PlaybookVectorStore(db_path=db_file)
    results = store_writer.search("produce shrink morning culling", domain="fresh_shrink", top_k=1)
    assert results[0].playbook_id == "PB-FRESH-01"

    # Re-open from disk to prove state persists across process restarts
    store_reader = PlaybookVectorStore(db_path=db_file)
    reloaded = store_reader.search("backroom fire exit pallet overflow", domain="compliance", top_k=1)
    assert reloaded[0].playbook_id == "PB-COMPLIANCE-02"


@pytest.mark.asyncio
async def test_async_memory_consolidator_runs_in_background_and_scrubs_pii(
    isolated_memory_store,
) -> None:
    consolidator = AsyncMemoryConsolidator(local_store=isolated_memory_store)
    task = consolidator.schedule_consolidation(
        session_id="sess-1042-morning",
        user_id="director_1042",
        store_id="STR-1042",
        raw_summary=(
            "Resolved afternoon curbside wait risk via PB-CURBSIDE-02; "
            "escalated with alex.rivera@northstar-retail.example (badge EMP-784210)."
        ),
        tags=("curbside", "PB-CURBSIDE-02"),
    )
    assert isinstance(task, asyncio.Task)
    await consolidator.flush(timeout_seconds=3.0)

    facts = isolated_memory_store.query_facts(store_id="STR-1042", limit=5)
    assert len(facts) == 1
    assert "PB-CURBSIDE-02" in facts[0].fact_summary
    assert "alex.rivera@northstar-retail.example" not in facts[0].fact_summary
    assert "EMP-784210" not in facts[0].fact_summary
    assert "[REDACTED_EMAIL]" in facts[0].fact_summary
    assert "[REDACTED_EMPLOYEE_ID]" in facts[0].fact_summary


def test_compaction_prompt_preserves_required_placeholder_and_operational_ids() -> None:
    assert "{conversation_history}" in COMPACTION_PROMPT_TEMPLATE
    assert "STR-XXXX" in COMPACTION_PROMPT_TEMPLATE
    assert "PB-*" in COMPACTION_PROMPT_TEMPLATE
