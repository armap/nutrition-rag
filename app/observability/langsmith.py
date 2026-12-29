"""Opt-in LangSmith tracing configuration and correlation metadata.

LangChain's native LangSmith integration activates when ``LANGSMITH_TRACING=true``
and ``LANGSMITH_API_KEY`` are set. This module validates the configuration and
attaches safe, non-PII correlation metadata to model invocations.
"""

import logging
import os
import warnings

logger = logging.getLogger(__name__)


def is_langsmith_enabled() -> bool:
    """Check if LangSmith tracing is enabled via environment."""
    return os.getenv("LANGSMITH_TRACING", "false").strip().lower() == "true"


def init_langsmith() -> bool:
    """Validate LangSmith configuration at startup.

    Returns True when LangSmith tracing is enabled and credentials are present.
    LangSmith itself is activated by environment variables read by ``langsmith``.
    """
    if not is_langsmith_enabled():
        return False

    api_key = os.getenv("LANGSMITH_API_KEY")
    endpoint = os.getenv("LANGSMITH_ENDPOINT")
    if not api_key:
        warnings.warn(
            "LANGSMITH_TRACING=true but LANGSMITH_API_KEY is not set; LangSmith traces will not be sent",
            RuntimeWarning,
            stacklevel=2,
        )
        return False

    if os.getenv("LANGSMITH_HIDE_INPUTS", "false").strip().lower() != "true":
        logger.info(
            "LangSmith enabled; prompts and answers leave this host unless "
            "LANGSMITH_HIDE_INPUTS=true (or a self-hosted LANGSMITH_ENDPOINT is used)."
        )
    return True


def langsmith_run_config(metadata: dict | None = None, *, run_name: str = "chat.synthesize") -> dict:
    """Build a LangChain invoke config with safe correlation metadata (never prompts)."""
    safe_metadata = {key: value for key, value in (metadata or {}).items() if value is not None}
    config: dict = {"run_name": run_name}
    if safe_metadata:
        config["metadata"] = safe_metadata
    return config
