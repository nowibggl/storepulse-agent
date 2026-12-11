"""Persistent Session & Memory Service factories for ADK Runner deployments.

Selects the appropriate persistent backend automatically:
- **Vertex AI Agent Engine:** ``VertexAiSessionService`` + ``VertexAiMemoryBankService``
  when ``VERTEX_AGENT_ENGINE_ID`` and ``GOOGLE_CLOUD_PROJECT`` are configured.
- **Cloud SQL PostgreSQL / Local SQLite:** ``DatabaseSessionService`` using
  ``STOREPULSE_SESSION_DB_URL`` so conversational state survives restarts.
- **Unit Testing Override:** Explicit ``InMemorySessionService`` when requested.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from storepulse_agent.config.settings import StorePulseSettings, get_settings
from storepulse_agent.observability.logging import get_logger

_logger = get_logger("storepulse.memory.sessions")


def _ensure_sqlite_parent_dir(db_url: str) -> None:
    if db_url.startswith("sqlite") and ":///" in db_url and ":memory:" not in db_url:
        raw_path = db_url.split(":///", 1)[1]
        Path(raw_path).parent.mkdir(parents=True, exist_ok=True)


def create_session_service(
    settings: StorePulseSettings | None = None,
    *,
    force_in_memory: bool = False,
) -> Any:
    """Creates the ADK session service backed by Vertex AI or SQL database."""
    cfg = settings or get_settings()

    if force_in_memory:
        from google.adk.sessions import InMemorySessionService  # type: ignore[import-untyped]

        _logger.info("session_service_initialized", backend="InMemorySessionService")
        return InMemorySessionService()

    if cfg.vertex_agent_engine_id and cfg.gcp_project_id:
        from google.adk.sessions import VertexAiSessionService  # type: ignore[import-untyped]

        _logger.info(
            "session_service_initialized",
            backend="VertexAiSessionService",
            project=cfg.gcp_project_id,
            location=cfg.gcp_location,
        )
        return VertexAiSessionService(
            project=cfg.gcp_project_id,
            location=cfg.gcp_location,
        )

    from google.adk.sessions import DatabaseSessionService  # type: ignore[import-untyped]

    _ensure_sqlite_parent_dir(cfg.session_db_url)
    _logger.info(
        "session_service_initialized",
        backend="DatabaseSessionService",
        db_scheme=cfg.session_db_url.split(":", 1)[0],
    )
    return DatabaseSessionService(db_url=cfg.session_db_url)


def create_memory_service(
    settings: StorePulseSettings | None = None,
    *,
    force_in_memory: bool = False,
) -> Any:
    """Creates the ADK long-term memory service (Vertex AI Memory Bank or local)."""
    cfg = settings or get_settings()

    if not force_in_memory and cfg.vertex_agent_engine_id and cfg.gcp_project_id:
        from google.adk.memory import VertexAiMemoryBankService  # type: ignore[import-untyped]

        _logger.info(
            "memory_service_initialized",
            backend="VertexAiMemoryBankService",
            project=cfg.gcp_project_id,
            location=cfg.gcp_location,
        )
        return VertexAiMemoryBankService(
            project=cfg.gcp_project_id,
            location=cfg.gcp_location,
            agent_engine_id=cfg.vertex_agent_engine_id,
        )

    from google.adk.memory import InMemoryMemoryService  # type: ignore[import-untyped]

    _logger.info("memory_service_initialized", backend="InMemoryMemoryService")
    return InMemoryMemoryService()
