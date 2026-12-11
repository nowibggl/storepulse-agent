"""Centralized typed runtime settings for StorePulse AI."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from storepulse_agent.config.secrets import SecretManagerProvider


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class StorePulseSettings:
    """Runtime configuration resolved from environment and GCP Secret Manager."""

    environment: str = "local"
    gcp_project_id: str = ""
    gcp_location: str = "us-central1"
    use_vertex_ai: bool = False

    # Strategic model routing defaults
    flash_model: str = "gemini-2.5-flash"
    pro_model: str = "gemini-2.5-pro"

    # Persistent storage paths / URLs
    session_db_url: str = "sqlite+aiosqlite:///./data/storepulse_sessions.db"
    ops_db_path: Path = field(default_factory=lambda: Path("./data/northstar_retail_ops.db"))
    playbook_db_path: Path = field(default_factory=lambda: Path("./data/northstar_playbooks.db"))
    memory_db_path: Path = field(default_factory=lambda: Path("./data/northstar_memory.db"))

    # Managed Vertex AI services (used when populated)
    vertex_agent_engine_id: str = ""
    vertex_ai_search_datastore_id: str = ""

    # Compaction & caching thresholds
    compaction_interval: int = 4
    compaction_overlap_size: int = 1
    compaction_token_threshold: int = 24_000
    compaction_event_retention_size: int = 10
    context_cache_min_tokens: int = 2_048
    context_cache_ttl_seconds: int = 1_800

    # Guardrails & PII redaction
    enable_cloud_dlp: bool = False
    enable_model_armor: bool = False
    model_armor_template_id: str = ""

    # Observability
    otel_service_name: str = "storepulse-ai-agent"
    otel_exporter_mode: str = "console"  # console | gcp_trace | otlp | none
    otel_otlp_endpoint: str = ""
    log_level: str = "INFO"

    # Secret Manager secret IDs (never raw keys)
    gemini_api_key_secret_name: str = "storepulse-gemini-api-key"

    def resolve_gemini_api_key(
        self, provider: SecretManagerProvider | None = None
    ) -> str | None:
        """Resolves Gemini API key via Secret Manager (or local env fallback)."""
        if self.use_vertex_ai:
            return None  # Vertex AI uses Workload Identity / ADC
        secret_provider = provider or SecretManagerProvider(project_id=self.gcp_project_id)
        return secret_provider.get_secret(
            self.gemini_api_key_secret_name,
            env_var="GOOGLE_API_KEY",
            required=False,
        )


@lru_cache(maxsize=1)
def get_settings() -> StorePulseSettings:
    """Loads settings once from process environment variables."""
    try:
        from dotenv import load_dotenv  # type: ignore[import-untyped]

        load_dotenv(override=False)
    except ImportError:
        pass

    return StorePulseSettings(
        environment=os.getenv("STOREPULSE_ENV", "local"),
        gcp_project_id=os.getenv("GOOGLE_CLOUD_PROJECT", ""),
        gcp_location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
        use_vertex_ai=_as_bool(os.getenv("GOOGLE_GENAI_USE_VERTEXAI"), default=False),
        flash_model=os.getenv("STOREPULSE_FLASH_MODEL", "gemini-2.5-flash"),
        pro_model=os.getenv("STOREPULSE_PRO_MODEL", "gemini-2.5-pro"),
        session_db_url=os.getenv(
            "STOREPULSE_SESSION_DB_URL", "sqlite+aiosqlite:///./data/storepulse_sessions.db"
        ),
        ops_db_path=Path(os.getenv("STOREPULSE_OPS_DB_PATH", "./data/northstar_retail_ops.db")),
        playbook_db_path=Path(
            os.getenv("STOREPULSE_PLAYBOOK_DB_PATH", "./data/northstar_playbooks.db")
        ),
        memory_db_path=Path(os.getenv("STOREPULSE_MEMORY_DB_PATH", "./data/northstar_memory.db")),
        vertex_agent_engine_id=os.getenv("VERTEX_AGENT_ENGINE_ID", ""),
        vertex_ai_search_datastore_id=os.getenv("VERTEX_AI_SEARCH_DATASTORE_ID", ""),
        enable_cloud_dlp=_as_bool(os.getenv("ENABLE_CLOUD_DLP"), default=False),
        enable_model_armor=_as_bool(os.getenv("ENABLE_MODEL_ARMOR"), default=False),
        model_armor_template_id=os.getenv("MODEL_ARMOR_TEMPLATE_ID", ""),
        otel_service_name=os.getenv("OTEL_SERVICE_NAME", "storepulse-ai-agent"),
        otel_exporter_mode=os.getenv("OTEL_EXPORTER_MODE", "console"),
        otel_otlp_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", ""),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        gemini_api_key_secret_name=os.getenv(
            "STOREPULSE_API_KEY_SECRET_NAME", "storepulse-gemini-api-key"
        ),
    )
