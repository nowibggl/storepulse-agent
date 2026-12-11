"""Secure secret management backed by Google Cloud Secret Manager.

Enforces zero hardcoded credentials across the repository. In cloud deployments
(staging/prod), secrets are fetched dynamically from Google Cloud Secret Manager
using Application Default Credentials (ADC) with bounded in-process caching.
In local development, falls back cleanly to explicit environment variables while
auditing the secret source without ever logging secret material.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol


class SecretResolutionError(RuntimeError):
    """Raised when a required secret cannot be resolved from Secret Manager or env."""


class _SecretManagerClientProtocol(Protocol):
    """Minimal protocol matching google.cloud.secretmanager.SecretManagerServiceClient."""

    def access_secret_version(self, *, request: dict[str, str]) -> object: ...


@dataclass(frozen=True)
class SecretLookupMetadata:
    """Audit metadata describing how a secret was resolved (never holds secret values)."""

    secret_name: str
    source: str  # "gcp_secret_manager" | "environment_fallback"
    version: str


class SecretManagerProvider:
    """Resolves application secrets via Google Cloud Secret Manager with env fallback."""

    def __init__(
        self,
        project_id: str | None = None,
        *,
        use_secret_manager: bool | None = None,
        client: _SecretManagerClientProtocol | None = None,
    ) -> None:
        self.project_id = project_id or os.getenv("GOOGLE_CLOUD_PROJECT", "")
        env_name = os.getenv("STOREPULSE_ENV", "local").lower()
        self.use_secret_manager = (
            use_secret_manager
            if use_secret_manager is not None
            else (env_name in {"staging", "prod"} and bool(self.project_id))
        )
        self._client = client
        self._audit_trail: list[SecretLookupMetadata] = []

    def _get_client(self) -> _SecretManagerClientProtocol:
        if self._client is not None:
            return self._client
        try:
            from google.cloud import secretmanager  # type: ignore[import-untyped]
        except ImportError as exc:
            raise SecretResolutionError(
                "google-cloud-secret-manager is required when Secret Manager mode is enabled. "
                "Install with `pip install google-cloud-secret-manager`."
            ) from exc
        self._client = secretmanager.SecretManagerServiceClient()
        return self._client

    @lru_cache(maxsize=32)  # noqa: B019
    def _fetch_from_gcp(self, secret_id: str, version: str = "latest") -> str:
        if not self.project_id:
            raise SecretResolutionError(
                f"Cannot fetch secret '{secret_id}' from GCP Secret Manager: "
                "GOOGLE_CLOUD_PROJECT is not configured."
            )
        resource_name = f"projects/{self.project_id}/secrets/{secret_id}/versions/{version}"
        client = self._get_client()
        response = client.access_secret_version(request={"name": resource_name})
        payload_bytes: bytes = response.payload.data  # type: ignore[attr-defined]
        return payload_bytes.decode("utf-8").strip()

    def get_secret(
        self,
        secret_id: str,
        *,
        env_var: str | None = None,
        version: str = "latest",
        required: bool = True,
    ) -> str | None:
        """Fetch a secret from GCP Secret Manager (preferred) or env var fallback.

        Args:
            secret_id: Secret Manager secret identifier (e.g., ``storepulse-gemini-api-key``).
            env_var: Local environment variable name allowed when running outside GCP.
            version: Secret version label (default: ``latest``).
            required: If True, raises ``SecretResolutionError`` when unavailable.

        Returns:
            The resolved secret string, or ``None`` if optional and unset.
        """
        if self.use_secret_manager:
            try:
                value = self._fetch_from_gcp(secret_id, version=version)
                if value:
                    self._audit_trail.append(
                        SecretLookupMetadata(
                            secret_name=secret_id,
                            source="gcp_secret_manager",
                            version=version,
                        )
                    )
                    return value
            except Exception as exc:
                if not env_var:
                    if required:
                        raise SecretResolutionError(
                            f"Failed to resolve secret '{secret_id}' from Secret Manager: {exc}"
                        ) from exc
                    return None

        if env_var:
            env_value = os.getenv(env_var, "").strip()
            if env_value and not env_value.startswith("replace-with-"):
                self._audit_trail.append(
                    SecretLookupMetadata(
                        secret_name=secret_id,
                        source="environment_fallback",
                        version="local-env",
                    )
                )
                return env_value

        if required:
            raise SecretResolutionError(
                f"Secret '{secret_id}' is unavailable. Provision it in Google Cloud Secret "
                f"Manager or set '{env_var or secret_id}' for local development."
            )
        return None

    @property
    def audit_trail(self) -> tuple[SecretLookupMetadata, ...]:
        """Returns immutable lookup audit metadata (names and sources only, never values)."""
        return tuple(self._audit_trail)
