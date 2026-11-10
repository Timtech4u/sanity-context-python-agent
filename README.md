# Sanity Context Python agent

A Python client and tool-calling agent for retrieving structured content through
Sanity Context MCP. The repository includes a synthetic HTTP MCP server so the
protocol and agent loop can be exercised before connecting a Sanity organization.

## Current verification

The automated tests use real local Streamable HTTP MCP sessions and scripted
model responses. Live Sanity authentication, a deployed Context endpoint, and a
live model response still need verification. The fixture identifies itself in
every response and contains fictional source documents.

## Local setup

Install Python 3.12+ and [uv](https://docs.astral.sh/uv/), then run these commands.

```sh
uv sync --locked
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```

Start the synthetic MCP endpoint in one terminal.

```sh
uv run python examples/fixture_server.py
```

Inspect it from another terminal. This command needs no model account.

```sh
uv run --env-file .env.fixture sanity-agent inspect
uv run --env-file .env.fixture sanity-agent call knowledge_base_search \
  --arguments '{"query":"returns"}'
uv run --env-file .env.fixture sanity-agent call knowledge_base_read \
  --arguments '{"paths":["policies/returns"]}'
```

The read response includes the fictional 30-day return policy and the source
identifier `demo/policies/returns`. The fixture's tool schemas exist for local
testing. The client discovers schemas from whichever endpoint it connects to.

## Connect to Sanity Context

1. Sign in to the Sanity Dashboard and choose an organization with Context access.
2. Create a Knowledge Base in the Context app. The files in
   `examples/knowledge-base/` provide a small, fictional corpus you can upload.
   Build the Knowledge Base and inspect its entries and any reported issues.
3. Create a Context MCP endpoint with that Knowledge Base as a source. A dataset
   source can also be used. Follow the current Sanity requirements for a deployed
   Studio and dataset schema when using a dataset source.
4. Create an **organization** API token with Context Viewer permissions.
5. Copy `.env.example` to `.env` and set `SANITY_CONTEXT_URL` and
   `SANITY_CONTEXT_TOKEN`. The URL has this shape.

```text
https://api.sanity.io/v2026-11-03/context/organizations/ORGANIZATION_ID/mcp/ENDPOINT_NAME
```

Keep `.env` local. The project excludes `.env`, credentials and run artifacts
from Git. Tokens go in HTTP headers and should never be included in endpoint URLs.

Verify the endpoint before configuring the model.

```sh
uv run --env-file .env sanity-agent inspect
```

Inspect prints the available read-tool schemas and `initial_context`. For a
Knowledge Base source, expect `knowledge_base_search` and `knowledge_base_read`.
Dataset sources expose `schema_explorer`, `groq_query`, and `array_field_reader`.
Use the schemas returned by your endpoint when constructing a `call` command.

`https://mcp.sanity.io` is the separate Sanity MCP server for content and project
management. This client expects the organization-specific **Context MCP** endpoint.

## Ask a question

Set `MODEL_BASE_URL`, `MODEL_NAME` and `MODEL_API_KEY` in `.env` for a provider
supporting Chat Completions function calling. `OPENAI_API_KEY` is also accepted
when `MODEL_API_KEY` is absent. The model name is explicitly configured so each
run uses the model you selected. Context retrieval results are sent to that
provider while answering a question.

```sh
uv run --env-file .env sanity-agent ask "What is the return window? Cite the source."
```

The agent fetches initial context, discovers allowed tools and their JSON schemas,
lets the model request retrieval, validates arguments, and returns an answer with
a tool-call trace. Unknown tools and write tools are rejected locally. The model
is instructed to cite returned sources and acknowledge gaps. Successful retrieval
is required before a final answer is accepted, but citation accuracy and factual
grounding still require evaluation with a live model.

`MAX_TOOL_CALLS` includes the initial context call. `MAX_MODEL_ROUNDS` limits model
requests. Tool errors are returned to the model for correction within those
limits. HTTP failures and incomplete model responses exit with an error. There is
no automatic retry of billable model requests.

## Live acceptance

For the fictional corpus, verify that the live agent can answer these questions
with the corresponding returned source identifiers.

- What is the return window, and who pays postage?
- When does email support operate?
- Does the source material specify telephone support?

Also verify a missing or expired Context token, an endpoint without the expected
source, and the configured model/tool-call limits. A passing local fixture suite
establishes protocol behavior. Live Sanity access and model grounding need separate
verification.

## References

- [Sanity Context introduction](https://www.sanity.io/docs/context/introduction)
- [Context MCP endpoint and authentication reference](https://www.sanity.io/docs/context/mcp-reference)
- [Context MCP tools](https://www.sanity.io/docs/context/mcp-tools)
- [Knowledge Bases](https://www.sanity.io/docs/context/knowledge-bases)
- [Sanity management MCP](https://www.sanity.io/docs/ai/mcp-server)
- [Official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [Chat Completions function-calling API](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)

This implementation uses the MCP Python SDK 1.x API, pinned through `uv.lock`.
The development branch of the SDK may document a newer major version.
