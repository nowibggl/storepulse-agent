"""StorePulse AI — Proactive Multi-Agent Retail Store & District Operations Advisor.

Follows the standard Google ADK package convention exporting ``agent`` (which
defines ``root_agent`` and ``app``) for ``adk web``, ``adk run``, ``adk eval``,
and Vertex AI Agent Engine deployments.
"""

from __future__ import annotations

__version__ = "1.0.0"

try:
    from . import agent
    from .agent import app, root_agent

    __all__ = ["agent", "app", "root_agent", "__version__"]
except ImportError:
    # Allows pure-Python subpackage inspection (config, data, guardrails, observability)
    # before installing google-adk.
    __all__ = ["__version__"]
