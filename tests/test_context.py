import json
import os
import subprocess
import sys

import pytest

from sanity_context_agent.config import AgentError, ContextSettings
from sanity_context_agent.context import connect

from .conftest import ROOT


async def test_real_http_discovery_and_read(fixture_url):
    async with connect(ContextSettings(fixture_url)) as context:
        assert set(context.tools) == {
            "initial_context",
            "knowledge_base_search",
            "knowledge_base_read",
        }
        initial = await context.call("initial_context", {})
        assert "kb-demo" in json.dumps(initial)
        result = await context.call("knowledge_base_read", {"paths": ["policies/returns"]})
        assert "30 days" in json.dumps(result)
        assert "demo/policies/returns" in json.dumps(result)


async def test_write_tool_rejected_before_invocation(fixture_url):
    async with connect(ContextSettings(fixture_url)) as context:
        with pytest.raises(AgentError, match="allowlist"):
            await context.call("publish_documents", {})


async def test_discovered_schema_rejects_invalid_arguments(fixture_url):
    async with connect(ContextSettings(fixture_url)) as context:
        with pytest.raises(AgentError, match="schema"):
            await context.call("knowledge_base_read", {"paths": "policies/returns"})


async def test_server_tool_error_is_not_content(fixture_url):
    async with connect(ContextSettings(fixture_url)) as context:
        with pytest.raises(AgentError, match="returned an error"):
            await context.call("knowledge_base_read", {"paths": ["../../private"]})


def test_inspect_cli_uses_real_http(fixture_url):
    result = subprocess.run(
        [sys.executable, "-m", "sanity_context_agent.cli", "inspect"],
        cwd=ROOT,
        env={**os.environ, "SANITY_CONTEXT_URL": fixture_url},
        text=True,
        capture_output=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert len(payload["tools"]) == 3
    assert "kb-demo" in json.dumps(payload["initial_context"])


def test_missing_configuration_is_actionable(clean_env):
    result = subprocess.run(
        [sys.executable, "-m", "sanity_context_agent.cli", "inspect"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 1
    assert "Set SANITY_CONTEXT_URL" in result.stderr
    assert "Traceback" not in result.stderr


def test_call_cli_retrieves_content(fixture_url):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "sanity_context_agent.cli",
            "call",
            "knowledge_base_search",
            "--arguments",
            '{"query":"returns"}',
        ],
        cwd=ROOT,
        env={**os.environ, "SANITY_CONTEXT_URL": fixture_url},
        text=True,
        capture_output=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert "30 days" in result.stdout


def test_ask_cli_runs_against_local_http_fixtures(fixture_url, model_url):
    url, requests = model_url
    result = subprocess.run(
        [sys.executable, "-m", "sanity_context_agent.cli", "ask", "What is the return window?"],
        cwd=ROOT,
        env={
            **os.environ,
            "SANITY_CONTEXT_URL": fixture_url,
            "MODEL_BASE_URL": url,
            "MODEL_NAME": "fixture",
            "MODEL_API_KEY": "",
        },
        text=True,
        capture_output=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr
    assert "30 days" in json.loads(result.stdout)["answer"]
    assert len(requests) == 2
    assert [m["tool_call_id"] for m in requests[-1]["messages"] if m["role"] == "tool"] == [
        "fixture-read-1"
    ]
