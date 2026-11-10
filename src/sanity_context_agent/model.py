"""Small adapter for providers implementing Chat Completions function calling."""

from typing import Any

import httpx

from .config import AgentError, ModelSettings


class ChatModel:
    def __init__(self, settings: ModelSettings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client

    async def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        headers = (
            {"Authorization": f"Bearer {self.settings.api_key}"} if self.settings.api_key else {}
        )
        response = await self.client.post(
            f"{self.settings.base_url}/chat/completions",
            headers=headers,
            json={
                "model": self.settings.model,
                "messages": messages,
                "tools": tools,
                "tool_choice": "auto",
                "stream": False,
            },
            timeout=self.settings.timeout,
        )
        if response.status_code >= 400:
            raise AgentError(f"Model provider returned HTTP {response.status_code}.")
        try:
            choice = response.json()["choices"][0]
            message = choice["message"]
            if choice.get("finish_reason") in {"length", "content_filter"}:
                raise AgentError("Model response ended before a complete answer was available.")
            if not isinstance(message, dict):
                raise ValueError("message must be an object")
            content = message.get("content")
            calls = message.get("tool_calls") or []
            if content is not None and not isinstance(content, str):
                raise ValueError("content must be text")
            if not isinstance(calls, list):
                raise ValueError("tool_calls must be an array")
            for call in calls:
                if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
                    raise ValueError("invalid function call")
                if (
                    call.get("type") != "function"
                    or not isinstance(call.get("id"), str)
                    or not isinstance(call.get("function", {}).get("name"), str)
                    or not isinstance(call.get("function", {}).get("arguments"), str)
                ):
                    raise ValueError("invalid function call")
            if not calls and not content:
                raise ValueError("empty message")
            result: dict[str, Any] = {"role": "assistant", "content": content}
            if calls:
                result["tool_calls"] = calls
            return result
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise AgentError(
                "Model provider returned an invalid Chat Completions response."
            ) from exc
