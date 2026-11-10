import httpx
import pytest

from sanity_context_agent.cli import error_text
from sanity_context_agent.config import (
    AgentError,
    ContextSettings,
    ModelSettings,
    positive_int,
    redact,
    validate_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "http://remote.example/mcp",
        "https://user:password@example.com/mcp",
        "https://example.com/mcp?token=secret",
        "file:///tmp/content",
        "https://example.com/#token",
    ],
)
def test_unsafe_urls_are_rejected(url):
    with pytest.raises(AgentError):
        validate_url(url, "endpoint")


@pytest.mark.parametrize("url", ["http://127.0.0.1:8765/mcp", "https://api.sanity.io/mcp"])
def test_supported_urls(url):
    assert validate_url(url, "endpoint") == url


def test_cloud_endpoint_requires_token(clean_env, monkeypatch):
    monkeypatch.setenv("SANITY_CONTEXT_URL", "https://api.sanity.io/mcp")
    with pytest.raises(AgentError, match="Context Viewer"):
        ContextSettings.from_env()


def test_tokens_are_not_in_settings_repr():
    assert "test-secret" not in repr(ContextSettings("https://example.com", "test-secret"))
    assert "test-secret" not in repr(ModelSettings("https://example.com", "model", "test-secret"))


def test_error_redaction(monkeypatch):
    monkeypatch.setenv("SANITY_CONTEXT_TOKEN", "test-context-secret")
    assert redact("failure test-context-secret Bearer abc123") == (
        "failure [REDACTED] Bearer [REDACTED]"
    )


@pytest.mark.parametrize("value", ["0", "-1", "banana"])
def test_invalid_limits(monkeypatch, value):
    monkeypatch.setenv("MAX_MODEL_ROUNDS", value)
    with pytest.raises(AgentError, match="positive integer"):
        positive_int("MAX_MODEL_ROUNDS", 8)


def test_http_auth_error_has_useful_message():
    request = httpx.Request("POST", "https://api.sanity.io/mcp")
    response = httpx.Response(403, request=request)
    error = httpx.HTTPStatusError("details", request=request, response=response)
    assert "Context permissions" in error_text(ExceptionGroup("transport", [error]))
