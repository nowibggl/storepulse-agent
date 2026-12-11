"""Semantic SOP and winning-playbook retrieval tool backed by vector storage."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from storepulse_agent.memory.vector_store import (
    VertexAiSearchPlaybookRetriever,
    get_playbook_store,
)
from storepulse_agent.schemas import GuidedToolError, PlaybookSearchQuery


def retrieve_operational_playbooks(
    query: str,
    domain: str = "all",
    top_k: int = 3,
    *,
    retriever: VertexAiSearchPlaybookRetriever | None = None,
) -> dict[str, Any]:
    """Retrieve ranked NorthStar Retail SOPs and peer-store winning playbooks.

    Searches the persistent vector playbook repository (Vertex AI Search in cloud
    deployments, SQLite cosine vector store locally) to ground recommended next-best
    actions in verified operational playbooks (``PB-*``) rather than generic advice.

    Args:
        query: Natural-language description of the diagnosed root cause or exception
            (3 to 300 characters, e.g., ``"delayed dairy freight and open curbside pick shifts"``).
        domain: Optional operational filter (``all``, ``curbside``, ``fresh_shrink``,
            ``freight``, ``labor``, ``compliance``, or ``margin``).
        top_k: Maximum number of ranked playbooks to return (1 to 10; default 3).
        retriever: Optional retriever override for unit testing.

    Returns:
        Dictionary containing ``status="ok"``, ``retrieval_backend``, and ranked
        ``playbooks`` with ``playbook_id``, ``action_steps``, ``expected_impact``,
        and ``requires_hitl`` flags — or a structured ``GuidedToolError``.
    """
    try:
        req = PlaybookSearchQuery(query=query, domain=domain, top_k=top_k)  # type: ignore[arg-type]
    except ValidationError as exc:
        return GuidedToolError(
            error_code="INVALID_INPUT_SCHEMA",
            message=f"Invalid playbook search parameters: {exc.errors()[0]['msg']}",
            recovery_instructions=(
                "Provide a concise descriptive query (at least 3 characters) and a valid "
                "domain ('all', 'curbside', 'fresh_shrink', 'freight', 'labor', "
                "'compliance', or 'margin'), then retry."
            ),
            valid_examples=[
                "query='delayed dairy freight open curbside picker shifts', domain='curbside'"
            ],
            retryable=True,
        ).model_dump()

    store = retriever or get_playbook_store()
    docs, backend = store.search(req.query, domain=req.domain, top_k=req.top_k)
    if not docs:
        return GuidedToolError(
            error_code="RESOURCE_NOT_FOUND",
            message=f"No operational playbooks matched query '{req.query}' in domain '{req.domain}'.",
            recovery_instructions=(
                "Broaden the search by setting domain='all' and using core retail terms "
                "such as 'curbside', 'shrink', 'freight', 'compliance', or 'margin'."
            ),
            valid_examples=["query='produce shrink culling', domain='all'"],
            retryable=True,
        ).model_dump()

    return {
        "status": "ok",
        "retrieval_backend": backend,
        "result_count": len(docs),
        "playbooks": [doc.to_dict() for doc in docs],
    }
