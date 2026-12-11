"""Shared test fixtures and lightweight ADK context doubles for StorePulse AI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from storepulse_agent.data.synthetic_store_db import SyntheticRetailOpsDB
from storepulse_agent.memory.async_consolidator import PersistentMemoryStore
from storepulse_agent.memory.vector_store import (
    PlaybookVectorStore,
    VertexAiSearchPlaybookRetriever,
)


@dataclass
class FakeConfirmation:
    """Minimal stand-in matching ADK ToolConfirmation attributes."""

    confirmed: bool
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakeToolContext:
    """Minimal stand-in matching ADK ToolContext for deterministic unit tests."""

    state: dict[str, Any] = field(default_factory=dict)
    agent_name: str = "test_agent"
    function_call_id: str = "fc-test-001"
    tool_confirmation: FakeConfirmation | None = None
    requested_confirmations: list[dict[str, Any]] = field(default_factory=list)

    def request_confirmation(self, *, hint: str | None = None, payload: Any = None) -> None:
        self.requested_confirmations.append({"hint": hint, "payload": payload})


@pytest.fixture
def isolated_ops_db() -> SyntheticRetailOpsDB:
    """Provides a clean in-memory synthetic NorthStar Retail database per test."""
    return SyntheticRetailOpsDB(db_path=":memory:")


@pytest.fixture
def isolated_playbook_retriever() -> VertexAiSearchPlaybookRetriever:
    """Provides an isolated in-memory vector playbook retriever per test."""
    return VertexAiSearchPlaybookRetriever(local_store=PlaybookVectorStore(db_path=":memory:"))


@pytest.fixture
def isolated_memory_store() -> PersistentMemoryStore:
    """Provides an isolated in-memory long-term memory SQLite table per test."""
    return PersistentMemoryStore(db_path=":memory:")


@pytest.fixture
def store_director_ctx() -> FakeToolContext:
    return FakeToolContext(
        state={
            "user:role": "store_director",
            "user:assigned_store_id": "STR-1042",
            "user:assigned_district_id": "DIST-MIDWEST-04",
        }
    )


@pytest.fixture
def district_manager_ctx() -> FakeToolContext:
    return FakeToolContext(
        state={
            "user:role": "district_manager",
            "user:assigned_district_id": "DIST-MIDWEST-04",
        }
    )
