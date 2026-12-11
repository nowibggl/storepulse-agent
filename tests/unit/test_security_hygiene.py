"""Static security & hygiene tests: zero hardcoded secrets, zero print() in library code."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from types import SimpleNamespace

from storepulse_agent.config.secrets import SecretManagerProvider

REPO_ROOT = Path(__file__).resolve().parents[2]
LIB_DIR = REPO_ROOT / "storepulse_agent"

# Patterns that must NEVER appear in a public repository
_FORBIDDEN_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
    re.compile(r"-----BEGIN (RSA |EC )?PRIVATE KEY-----"),
    re.compile(r"ghp_[0-9A-Za-z]{36}"),
)


def test_zero_hardcoded_secrets_across_repository() -> None:
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part.startswith(".") and part not in {".env.example", ".github"} for part in path.parts):
            continue
        if "__pycache__" in path.parts:
            continue
        if path.suffix in {".db", ".png", ".mp4", ".wav", ".pyc"}:
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        for pat in _FORBIDDEN_SECRET_PATTERNS:
            assert not pat.search(content), f"Potential hardcoded secret matched in {path}"


def test_zero_bare_print_calls_in_agent_library() -> None:
    for py_file in LIB_DIR.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "print"
            ):
                raise AssertionError(
                    f"Bare print() found in {py_file}:{node.lineno}; use structured JSON logging."
                )


def test_secret_manager_provider_fetches_via_gcp_client_and_audits_without_leaking_value() -> None:
    class _FakeSecretClient:
        def access_secret_version(self, *, request: dict[str, str]):
            assert request["name"] == (
                "projects/demo-proj/secrets/storepulse-gemini-api-key/versions/latest"
            )
            return SimpleNamespace(payload=SimpleNamespace(data=b"synthetic-secret-token"))

    provider = SecretManagerProvider(
        project_id="demo-proj",
        use_secret_manager=True,
        client=_FakeSecretClient(),
    )
    resolved = provider.get_secret("storepulse-gemini-api-key")
    assert resolved == "synthetic-secret-token"
    assert len(provider.audit_trail) == 1
    assert provider.audit_trail[0].source == "gcp_secret_manager"
    assert "synthetic-secret-token" not in str(provider.audit_trail)
