"""Local synthetic MCP fixture. It never connects to Sanity or a model provider."""

import argparse
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

SOURCE_DIR = Path(__file__).parent / "knowledge-base"


def build_server(port: int) -> FastMCP:
    server = FastMCP(
        "Synthetic Context fixture",
        host="127.0.0.1",
        port=port,
        json_response=True,
        stateless_http=True,
    )

    @server.custom_route("/health", methods=["GET"])
    async def health(request: Request) -> JSONResponse:
        return JSONResponse({"fixture": True})

    @server.tool()
    def initial_context() -> dict:
        """Return the synthetic knowledge base outline."""
        return {
            "fixture": True,
            "knowledgeBaseId": "kb-demo",
            "entries": ["policies/returns", "policies/support"],
        }

    @server.tool()
    def knowledge_base_search(query: str) -> dict:
        """Search the fictional handbook by keyword."""
        terms = set(query.lower().split())
        entries = []
        for source in sorted(SOURCE_DIR.glob("*.md")):
            text = source.read_text()
            if any(term in text.lower() for term in terms):
                entries.append({"path": f"policies/{source.stem}", "text": text})
        return {"fixture": True, "knowledgeBaseId": "kb-demo", "entries": entries}

    @server.tool()
    def knowledge_base_read(paths: list[str]) -> dict:
        """Read exact paths from the synthetic outline."""
        allowed = {f"policies/{path.stem}": path for path in SOURCE_DIR.glob("*.md")}
        if not paths or any(path not in allowed for path in paths):
            raise ValueError("Choose paths from initial_context.")
        return {
            "fixture": True,
            "entries": [{"path": path, "text": allowed[path].read_text()} for path in paths],
        }

    @server.tool()
    def publish_documents() -> dict:
        """Deliberately present so tests can prove that write tools are filtered out."""
        raise AssertionError("The client must never invoke this fixture write tool.")

    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    build_server(args.port).run(transport="streamable-http")
