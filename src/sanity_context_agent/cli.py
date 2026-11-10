"""Command line entry points for connection checks, retrieval, and questions."""

import argparse
import asyncio
import json
import sys
from typing import Any

import httpx

from .agent import answer
from .config import AgentError, ContextSettings, ModelSettings, redact
from .context import connect
from .model import ChatModel


async def run(args: argparse.Namespace) -> dict[str, Any]:
    settings = ContextSettings.from_env()
    model_settings = ModelSettings.from_env() if args.command == "ask" else None
    async with connect(settings) as context:
        if args.command == "inspect":
            initial = await context.call("initial_context", {})
            return {
                "tools": [
                    tool.model_dump(mode="json", exclude_none=True)
                    for tool in context.tools.values()
                ],
                "initial_context": initial,
            }
        if args.command == "call":
            try:
                arguments = json.loads(args.arguments)
            except json.JSONDecodeError as exc:
                raise AgentError("--arguments must be valid JSON.") from exc
            return await context.call(args.tool, arguments)
        assert model_settings is not None
        async with httpx.AsyncClient(follow_redirects=False) as client:
            model = ChatModel(model_settings, client)
            return await answer(context, model, args.question)


def error_text(exc: BaseException) -> str:
    if isinstance(exc, BaseExceptionGroup):
        return "; ".join(error_text(child) for child in exc.exceptions)
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in {401, 403}:
            return f"Sanity HTTP {status}. Check your organization token and Context permissions."
        return f"Sanity HTTP {status}. Check your endpoint and service availability."
    if isinstance(exc, httpx.TimeoutException):
        return "Request timed out. Check connectivity and REQUEST_TIMEOUT_SECONDS."
    return redact(str(exc)) or type(exc).__name__


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("inspect", help="Discover read tools and fetch initial context")
    call = commands.add_parser("call", help="Call one discovered read tool with JSON arguments")
    call.add_argument("tool")
    call.add_argument("--arguments", default="{}")
    ask = commands.add_parser("ask", help="Run a model-driven retrieval loop")
    ask.add_argument("question")
    args = parser.parse_args()
    try:
        result = asyncio.run(run(args))
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except Exception as exc:
        print(f"Error: {error_text(exc)}", file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
