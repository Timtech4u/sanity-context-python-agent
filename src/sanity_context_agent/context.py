"""A scoped client for the read tools exposed by Sanity Context MCP."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

import httpx
from jsonschema import ValidationError, validate
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import Tool

from .config import AgentError, ContextSettings

READ_TOOLS = frozenset(
    {
        "initial_context",
        "schema_explorer",
        "groq_query",
        "array_field_reader",
        "knowledge_base_read",
        "knowledge_base_search",
    }
)
CONTENT_TOOLS = READ_TOOLS - {"initial_context", "schema_explorer"}


class ContextClient:
    def __init__(self, session: ClientSession, tools: dict[str, Tool]):
        self.session = session
        self.tools = tools

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in self.tools:
            raise AgentError(f"Tool {name!r} is unavailable or outside the read-tool allowlist.")
        try:
            validate(arguments, self.tools[name].inputSchema)
        except ValidationError as exc:
            raise AgentError(f"Arguments for {name!r} do not match its discovered schema.") from exc
        result = await self.session.call_tool(name, arguments=arguments)
        if result.isError:
            raise AgentError(f"Sanity Context tool {name!r} returned an error.")
        return result.model_dump(mode="json", by_alias=True, exclude_none=True)

    def model_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or tool.name,
                    "parameters": tool.inputSchema,
                },
            }
            for tool in self.tools.values()
        ]


@asynccontextmanager
async def connect(settings: ContextSettings) -> AsyncIterator[ContextClient]:
    try:
        async with _connect_session(settings) as client:
            yield client
    except BaseExceptionGroup as exc:
        # AnyIO nests application errors while closing its transport task groups.
        # Preserve compound failures, but expose a single original error to callers.
        error: BaseException = exc
        while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
            error = error.exceptions[0]
        raise error from None


@asynccontextmanager
async def _connect_session(settings: ContextSettings) -> AsyncIterator[ContextClient]:
    headers = {"Authorization": f"Bearer {settings.token}"} if settings.token else {}
    async with httpx.AsyncClient(
        headers=headers, timeout=settings.timeout, follow_redirects=False
    ) as http_client:
        async with streamable_http_client(settings.url, http_client=http_client) as streams:
            async with ClientSession(
                streams[0],
                streams[1],
                read_timeout_seconds=timedelta(seconds=settings.timeout),
            ) as session:
                await session.initialize()
                tools: dict[str, Tool] = {}
                cursor = None
                seen_cursors: set[str] = set()
                while True:
                    page = await session.list_tools(cursor=cursor)
                    tools.update(
                        (tool.name, tool) for tool in page.tools if tool.name in READ_TOOLS
                    )
                    cursor = page.nextCursor
                    if not cursor:
                        break
                    if cursor in seen_cursors:
                        raise AgentError(
                            "MCP tool discovery returned a repeated pagination cursor."
                        )
                    seen_cursors.add(cursor)
                if "initial_context" not in tools:
                    raise AgentError(
                        "This endpoint has no initial_context tool. Use a Sanity Context MCP URL."
                    )
                yield ContextClient(session, tools)
