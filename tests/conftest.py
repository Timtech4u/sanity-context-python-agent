import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def fixture_url(tmp_path_factory):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    log = tmp_path_factory.mktemp("fixture") / "server.log"
    with log.open("w") as output:
        process = subprocess.Popen(
            [sys.executable, "examples/fixture_server.py", "--port", str(port)],
            cwd=ROOT,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    pytest.fail(f"Fixture failed to start: {log.read_text()}")
                try:
                    response = httpx.get(f"http://127.0.0.1:{port}/health", timeout=0.5)
                    if response.status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.05)
            else:
                pytest.fail(f"Fixture startup timed out: {log.read_text()}")
            yield f"http://127.0.0.1:{port}/mcp"
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


@pytest.fixture
def clean_env(monkeypatch):
    for name in list(os.environ):
        if name.startswith(("SANITY_CONTEXT_", "MODEL_")) or name in {
            "OPENAI_API_KEY",
            "MAX_TOOL_CALLS",
            "MAX_MODEL_ROUNDS",
            "REQUEST_TIMEOUT_SECONDS",
        }:
            monkeypatch.delenv(name)


@pytest.fixture
def model_url():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(request)
            tool_results = [m for m in request["messages"] if m["role"] == "tool"]
            if tool_results:
                assert "30 days" in tool_results[-1]["content"]
                message = {
                    "role": "assistant",
                    "content": "The return window is 30 days [demo/policies/returns].",
                }
            else:
                message = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "fixture-read-1",
                            "type": "function",
                            "function": {
                                "name": "knowledge_base_read",
                                "arguments": json.dumps({"paths": ["policies/returns"]}),
                            },
                        }
                    ],
                }
            payload = json.dumps(
                {
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": message,
                        }
                    ]
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
