import json

import httpx
import pytest

from sanity_context_agent.agent import answer
from sanity_context_agent.config import AgentError, ContextSettings, ModelSettings
from sanity_context_agent.context import connect
from sanity_context_agent.model import ChatModel


def tool_call(name, arguments, call_id="call-1"):
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ],
    }


def final(text="Unused products can be returned within 30 days [demo/policies/returns]."):
    return {"role": "assistant", "content": text}


def scripted_transport(messages, requests):
    replies = iter(messages)

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(
            200, json={"choices": [{"finish_reason": "stop", "message": next(replies)}]}
        )

    return httpx.MockTransport(handle)


async def run_script(fixture_url, messages, **limits):
    requests = []
    settings = ModelSettings("https://model.example/v1", "test-model", **limits)
    async with connect(ContextSettings(fixture_url)) as context:
        async with httpx.AsyncClient(transport=scripted_transport(messages, requests)) as client:
            result = await answer(
                context, ChatModel(settings, client), "What is the return window?"
            )
    return result, requests


async def test_agent_retrieves_over_http_and_preserves_tool_call_ids(fixture_url):
    result, requests = await run_script(
        fixture_url,
        [
            tool_call("knowledge_base_search", {"query": "returns"}, "search-1"),
            tool_call("knowledge_base_read", {"paths": ["policies/returns"]}, "read-1"),
            final(),
        ],
    )
    assert "30 days" in result["answer"]
    assert [entry["tool"] for entry in result["tool_calls"]] == [
        "initial_context",
        "knowledge_base_search",
        "knowledge_base_read",
    ]
    tool_messages = [m for m in requests[-1]["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_messages] == ["search-1", "read-1"]
    assert "30 days" in tool_messages[-1]["content"]
    assert "publish_documents" not in json.dumps(requests[0]["tools"])


async def test_agent_can_recover_from_disallowed_tool(fixture_url):
    result, requests = await run_script(
        fixture_url,
        [
            tool_call("publish_documents", {}),
            tool_call("knowledge_base_read", {"paths": ["policies/returns"]}, "read-1"),
            final(),
        ],
    )
    assert result["tool_calls"][1] == {"tool": "publish_documents", "ok": False}
    assert "allowlist" in requests[1]["messages"][-1]["content"]


async def test_agent_handles_invalid_json_arguments(fixture_url):
    malformed = tool_call("knowledge_base_search", {})
    malformed["tool_calls"][0]["function"]["arguments"] = "{invalid"
    result, _ = await run_script(
        fixture_url,
        [
            malformed,
            tool_call("knowledge_base_search", {"query": "returns"}),
            final(),
        ],
    )
    assert result["tool_calls"][1]["ok"] is False


async def test_agent_rejects_answers_without_retrieval(fixture_url):
    with pytest.raises(AgentError, match="Model-round limit"):
        await run_script(fixture_url, [final(), final()], max_rounds=2)


async def test_tool_limit_includes_initial_context(fixture_url):
    with pytest.raises(AgentError, match="Tool-call limit"):
        await run_script(
            fixture_url,
            [tool_call("knowledge_base_search", {"query": "returns"})],
            max_tool_calls=1,
        )


async def test_empty_search_allows_honest_unknown_answer(fixture_url):
    result, _ = await run_script(
        fixture_url,
        [
            tool_call("knowledge_base_search", {"query": "unfindableword"}),
            final("The supplied content does not answer this question."),
        ],
    )
    assert "does not answer" in result["answer"]


@pytest.mark.parametrize(
    "message",
    [
        {"role": "assistant", "content": None},
        {"role": "assistant", "tool_calls": ["invalid"]},
        {"role": "assistant", "tool_calls": [{"function": "invalid"}]},
    ],
)
async def test_model_rejects_invalid_response(message):
    async with httpx.AsyncClient(transport=scripted_transport([message], [])) as client:
        model = ChatModel(ModelSettings("https://model.example/v1", "test-model"), client)
        with pytest.raises(AgentError, match="invalid Chat Completions"):
            await model.complete([], [])


async def test_model_http_error_does_not_expose_response_body():
    transport = httpx.MockTransport(lambda request: httpx.Response(401, text="private details"))
    async with httpx.AsyncClient(transport=transport) as client:
        model = ChatModel(ModelSettings("https://model.example/v1", "test-model"), client)
        with pytest.raises(AgentError, match="HTTP 401") as error:
            await model.complete([], [])
        assert "private details" not in str(error.value)
