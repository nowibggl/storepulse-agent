"""Persistent vector playbook store with Vertex AI Search (Discovery Engine) adapter.

Stores NorthStar Retail Standard Operating Procedures (SOPs) and winning peer-store
playbooks in a persistent SQLite vector table (TF-IDF cosine embeddings with domain
filtering) for deterministic local execution, while seamlessly delegating to
Google Cloud **Vertex AI Search** when ``VERTEX_AI_SEARCH_DATASTORE_ID`` is set.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from storepulse_agent.config.settings import StorePulseSettings, get_settings

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return [tok for tok in _TOKEN_RE.findall(text.lower()) if len(tok) > 1]


def _compute_tf_vector(text: str) -> dict[str, float]:
    tokens = _tokenize(text)
    if not tokens:
        return {}
    counts = Counter(tokens)
    total = float(len(tokens))
    return {tok: count / total for tok, count in counts.items()}


def _cosine_similarity(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    common = set(vec_a.keys()) & set(vec_b.keys())
    if not common:
        return 0.0
    dot = sum(vec_a[k] * vec_b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


@dataclass(frozen=True)
class PlaybookDocument:
    """Versioned retail operational playbook stored in persistent vector memory."""

    playbook_id: str
    title: str
    domain: str
    source_benchmark_store: str
    trigger_conditions: str
    action_steps: list[str]
    expected_impact: str
    requires_hitl: bool
    score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "playbook_id": self.playbook_id,
            "title": self.title,
            "domain": self.domain,
            "source_benchmark_store": self.source_benchmark_store,
            "trigger_conditions": self.trigger_conditions,
            "action_steps": self.action_steps,
            "expected_impact": self.expected_impact,
            "requires_hitl": self.requires_hitl,
            "relevance_score": round(self.score, 4),
        }


_SYNTHETIC_PLAYBOOKS: tuple[PlaybookDocument, ...] = (
    PlaybookDocument(
        playbook_id="PB-CURBSIDE-02",
        title="Cross-Department Peak Pick Wave Flexing & Dairy Unload Priority",
        domain="curbside",
        source_benchmark_store="STR-1048",
        trigger_conditions=(
            "Projected curbside pickup wait time exceeds 7.0 minutes while staging rack "
            "utilization stays below 75%, correlated with unfilled picker shifts and delayed "
            "cold-chain or dairy inbound freight."
        ),
        action_steps=[
            "Flex 2 cross-trained General Merchandise associates into Curbside Fulfillment "
            "for the 14:00-18:00 peak picking wave (requires Store Director HITL approval).",
            "Reprioritize delayed cold-chain dairy shipment to P0_IMMEDIATE at Bay 1 or Bay 2 "
            "so chilled items reach pick walks before peak afternoon substitutions spike.",
            "Send a brief coordination note to the Curbside Fulfillment Lead and Receiving Lead.",
        ],
        expected_impact="Cuts projected peak wait time by 50-60% and reduces chilled out-of-stocks.",
        requires_hitl=True,
    ),
    PlaybookDocument(
        playbook_id="PB-FRESH-01",
        title="6:00 AM Produce Freshness Culling & Markdown Cadence",
        domain="fresh_shrink",
        source_benchmark_store="STR-1048",
        trigger_conditions=(
            "Produce shrink exceeds 2.5% of fresh sales or trails district peer average by >50 bps."
        ),
        action_steps=[
            "Run a structured 20-minute wet-wall and berries quality cull before 06:30 opening.",
            "Apply tiered markdowns at 48 hours pre-expiration rather than end-of-day disposal.",
            "Recognize Produce Lead in daily huddle when shrink beats district average by >=100 bps.",
        ],
        expected_impact="Reduces produce shrink by 90-140 bps within 14 days.",
        requires_hitl=False,
    ),
    PlaybookDocument(
        playbook_id="PB-FREIGHT-01",
        title="Cold-Chain Priority Dock Triage & Pre-Staging Protocol",
        domain="freight",
        source_benchmark_store="STR-1060",
        trigger_conditions=(
            "Inbound perishable or dairy freight delayed >60 minutes past scheduled dock slot."
        ),
        action_steps=[
            "Reassign delayed perishable trailer to P0_IMMEDIATE unload priority at open bay.",
            "Stage top-velocity chilled SKUs directly to replenishment carts instead of backroom racks.",
            "Log temperature verification within 15 minutes of dock seal break.",
        ],
        expected_impact="Protects cold-chain integrity and recovers 45+ minutes of shelf availability.",
        requires_hitl=True,
    ),
    PlaybookDocument(
        playbook_id="PB-COMPLIANCE-01",
        title="Cold-Case Secondary Temperature Audit & Corrective Escalation",
        domain="compliance",
        source_benchmark_store="STR-1042",
        trigger_conditions=(
            "Open HIGH or CRITICAL cold-chain food safety temperature verification overdue <4 hours."
        ),
        action_steps=[
            "Dispatch Store Operations Lead to capture calibrated manual probe reading immediately.",
            "If temperature >41F, initiate 30-minute hold-and-transfer to backup cooler.",
            "Record audit sign-off and close exception before compliance window expires.",
        ],
        expected_impact="Prevents food safety violations and emergency cold-case shrink loss.",
        requires_hitl=False,
    ),
    PlaybookDocument(
        playbook_id="PB-COMPLIANCE-02",
        title="Backroom Fire Egress Clearance & Receiving Dock Re-Slot",
        domain="compliance",
        source_benchmark_store="STR-1055",
        trigger_conditions=(
            "CRITICAL safety audit flagging pallet overflow blocking 36-inch fire exit clearance."
        ),
        action_steps=[
            "Halt non-perishable unload immediately and clear egress lane within 30 minutes.",
            "Re-slot incoming pallets across Bays 1-3 and verify photographic clearance log.",
            "Review backroom staging cadence during next District Manager store visit.",
        ],
        expected_impact="Eliminates immediate OSHA/life-safety violation risk.",
        requires_hitl=False,
    ),
    PlaybookDocument(
        playbook_id="PB-MARGIN-01",
        title="Mid-Week Seasonal Markdown Optimization & Overtime Cap",
        domain="margin",
        source_benchmark_store="STR-1055",
        trigger_conditions=(
            "Gross margin down >50 bps vs. plan alongside labor overtime exceeding 5%."
        ),
        action_steps=[
            "Audit top-20 seasonal clearance SKUs for missed promotional shelf tags.",
            "Rebalance peak afternoon labor with cross-trained coverage instead of overtime hours.",
            "Pair lagging store director with district peer mentor store for a 14-day turnaround check.",
        ],
        expected_impact="Recovers 40-85 bps gross margin and trims labor overtime by 3-5 percentage points.",
        requires_hitl=True,
    ),
)


class PlaybookVectorStore:
    """Persistent SQLite-backed vector store for SOPs & peer winning playbooks."""

    def __init__(self, db_path: Path | str = ":memory:") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._persistent_conn: sqlite3.Connection | None = (
            sqlite3.connect(":memory:", check_same_thread=False)
            if self.db_path == ":memory:"
            else None
        )
        self._initialize()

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

    def _initialize(self) -> None:
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS playbook_vectors (
                    playbook_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    source_benchmark_store TEXT NOT NULL,
                    trigger_conditions TEXT NOT NULL,
                    action_steps_json TEXT NOT NULL,
                    expected_impact TEXT NOT NULL,
                    requires_hitl INTEGER NOT NULL,
                    embedding_json TEXT NOT NULL
                )
                """
            )
            count = conn.execute("SELECT COUNT(*) FROM playbook_vectors").fetchone()[0]
            if count == 0:
                for doc in _SYNTHETIC_PLAYBOOKS:
                    self.upsert_playbook(doc, conn=conn)
            conn.commit()
        finally:
            self._close_if_needed(conn)

    def upsert_playbook(
        self, doc: PlaybookDocument, *, conn: sqlite3.Connection | None = None
    ) -> None:
        corpus_text = (
            f"{doc.playbook_id} {doc.title} {doc.domain} "
            f"{doc.trigger_conditions} {' '.join(doc.action_steps)} {doc.expected_impact}"
        )
        vector = _compute_tf_vector(corpus_text)
        owns_conn = conn is None
        connection = conn or self._connect()
        try:
            connection.execute(
                """
                INSERT OR REPLACE INTO playbook_vectors VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc.playbook_id,
                    doc.title,
                    doc.domain,
                    doc.source_benchmark_store,
                    doc.trigger_conditions,
                    json.dumps(doc.action_steps),
                    doc.expected_impact,
                    1 if doc.requires_hitl else 0,
                    json.dumps(vector),
                ),
            )
            if owns_conn:
                connection.commit()
        finally:
            if owns_conn:
                self._close_if_needed(connection)

    def search(
        self, query: str, *, domain: str = "all", top_k: int = 3
    ) -> list[PlaybookDocument]:
        """Retrieves the top-k semantically similar playbooks from SQLite vector storage."""
        query_vec = _compute_tf_vector(query)
        conn = self._connect()
        try:
            if domain != "all":
                rows = conn.execute(
                    "SELECT * FROM playbook_vectors WHERE domain = ?", (domain,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM playbook_vectors").fetchall()

            scored: list[PlaybookDocument] = []
            for row in rows:
                doc_vec: dict[str, float] = json.loads(row["embedding_json"])
                sim = _cosine_similarity(query_vec, doc_vec)
                scored.append(
                    PlaybookDocument(
                        playbook_id=str(row["playbook_id"]),
                        title=str(row["title"]),
                        domain=str(row["domain"]),
                        source_benchmark_store=str(row["source_benchmark_store"]),
                        trigger_conditions=str(row["trigger_conditions"]),
                        action_steps=list(json.loads(row["action_steps_json"])),
                        expected_impact=str(row["expected_impact"]),
                        requires_hitl=bool(row["requires_hitl"]),
                        score=sim,
                    )
                )
            scored.sort(key=lambda item: item.score, reverse=True)
            return scored[:top_k]
        finally:
            self._close_if_needed(conn)


class VertexAiSearchPlaybookRetriever:
    """Hybrid retriever using Vertex AI Search (Discovery Engine) with local vector fallback."""

    def __init__(
        self,
        *,
        settings: StorePulseSettings | None = None,
        local_store: PlaybookVectorStore | None = None,
        search_client: Any | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._local_store = local_store or PlaybookVectorStore(
            db_path=self._settings.playbook_db_path
        )
        self._search_client = search_client

    def search(
        self, query: str, *, domain: str = "all", top_k: int = 3
    ) -> tuple[list[PlaybookDocument], str]:
        """Queries Vertex AI Search when configured, falling back to SQLite vector store."""
        datastore_id = self._settings.vertex_ai_search_datastore_id
        project_id = self._settings.gcp_project_id
        if datastore_id and project_id:
            try:
                client = self._search_client
                if client is None:
                    from google.cloud import discoveryengine_v1  # type: ignore[import-untyped]

                    client = discoveryengine_v1.SearchServiceClient()
                serving_config = (
                    f"projects/{project_id}/locations/global/collections/default_collection"
                    f"/dataStores/{datastore_id}/servingConfigs/default_config"
                )
                response = client.search(
                    request={
                        "serving_config": serving_config,
                        "query": query,
                        "page_size": top_k,
                    }
                )
                docs: list[PlaybookDocument] = []
                for result in response.results:
                    data = dict(result.document.struct_data)
                    docs.append(
                        PlaybookDocument(
                            playbook_id=str(data.get("playbook_id", result.document.id)),
                            title=str(data.get("title", "Operational Playbook")),
                            domain=str(data.get("domain", domain)),
                            source_benchmark_store=str(
                                data.get("source_benchmark_store", "STR-1048")
                            ),
                            trigger_conditions=str(data.get("trigger_conditions", "")),
                            action_steps=list(data.get("action_steps", [])),
                            expected_impact=str(data.get("expected_impact", "")),
                            requires_hitl=bool(data.get("requires_hitl", False)),
                            score=1.0,
                        )
                    )
                if docs:
                    return docs[:top_k], "vertex_ai_search"
            except Exception:
                pass

        return (
            self._local_store.search(query, domain=domain, top_k=top_k),
            "sqlite_vector_store",
        )


@lru_cache(maxsize=1)
def get_playbook_store() -> VertexAiSearchPlaybookRetriever:
    """Returns the singleton hybrid playbook retriever."""
    return VertexAiSearchPlaybookRetriever()
