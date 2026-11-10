"""Environment configuration with errors that never print credential values."""

import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit


class AgentError(Exception):
    """An actionable configuration, transport, or agent failure."""


def validate_url(value: str, name: str) -> str:
    parsed = urlsplit(value)
    local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not (parsed.scheme == "https" or (parsed.scheme == "http" and local))
    ):
        raise AgentError(f"{name} must use HTTPS, or HTTP on loopback, without URL credentials.")
    return value.rstrip("/")


def positive_int(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except ValueError as exc:
        raise AgentError(f"{name} must be a positive integer.") from exc
    if value < 1:
        raise AgentError(f"{name} must be a positive integer.")
    return value


def redact(value: str) -> str:
    for name in ("SANITY_CONTEXT_TOKEN", "MODEL_API_KEY", "OPENAI_API_KEY"):
        secret = os.environ.get(name, "")
        if secret:
            value = value.replace(secret, "[REDACTED]")
    return re.sub(r"(?i)Bearer\s+\S+", "Bearer [REDACTED]", value)


@dataclass(frozen=True)
class ContextSettings:
    url: str
    token: str = field(default="", repr=False)
    timeout: int = 30

    @classmethod
    def from_env(cls) -> "ContextSettings":
        url = os.environ.get("SANITY_CONTEXT_URL", "").strip()
        if not url or "YOUR_" in url:
            raise AgentError("Set SANITY_CONTEXT_URL to your Sanity Context MCP endpoint.")
        url = validate_url(url, "SANITY_CONTEXT_URL")
        token = os.environ.get("SANITY_CONTEXT_TOKEN", "").strip()
        if urlsplit(url).scheme == "https" and not token:
            raise AgentError("Set SANITY_CONTEXT_TOKEN to an organization Context Viewer token.")
        return cls(url, token, positive_int("REQUEST_TIMEOUT_SECONDS", 30))


@dataclass(frozen=True)
class ModelSettings:
    base_url: str
    model: str
    api_key: str = field(default="", repr=False)
    timeout: int = 30
    max_tool_calls: int = 12
    max_rounds: int = 8

    @classmethod
    def from_env(cls) -> "ModelSettings":
        base_url = validate_url(
            os.environ.get("MODEL_BASE_URL", "https://api.openai.com/v1"), "MODEL_BASE_URL"
        )
        model = os.environ.get("MODEL_NAME", "").strip()
        key = os.environ.get("MODEL_API_KEY", os.environ.get("OPENAI_API_KEY", "")).strip()
        if not model:
            raise AgentError("Set MODEL_NAME to a model with function-calling support.")
        if urlsplit(base_url).scheme == "https" and not key:
            raise AgentError("Set MODEL_API_KEY for the selected model provider.")
        return cls(
            base_url,
            model,
            key,
            positive_int("REQUEST_TIMEOUT_SECONDS", 30),
            positive_int("MAX_TOOL_CALLS", 12),
            positive_int("MAX_MODEL_ROUNDS", 8),
        )
