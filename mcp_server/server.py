"""AMOHC read-only MCP server supporting local stdio and HTTP transports."""

from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, TextIO

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mcp_server import FRAMEWORK_VERSION, SERVER_NAME  # noqa: E402
from mcp_server.content import get_mcp_url  # noqa: E402
from mcp_server.protocol import TOOL_DEFINITIONS, handle_jsonrpc_request  # noqa: E402

MAX_HTTP_BODY_BYTES = 64 * 1024


def run_stdio(stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    """Run the MCP JSON-RPC 2.0 server over newline-delimited stdio."""
    in_stream = stdin if stdin is not None else sys.stdin
    out_stream = stdout if stdout is not None else sys.stdout

    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            resp: dict[str, Any] | None = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
        else:
            resp = handle_jsonrpc_request(payload)

        if resp is not None:
            out_stream.write(json.dumps(resp) + "\n")
            out_stream.flush()
    return 0


class AMOHCMCPHttpHandler(BaseHTTPRequestHandler):
    """Read-only HTTP handler for MCP JSON-RPC (/mcp) and health checks (/health)."""

    server_version = f"{SERVER_NAME}/{FRAMEWORK_VERSION}"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        # Never log request payloads or user data.
        return

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "server": SERVER_NAME,
                    "version": FRAMEWORK_VERSION,
                    "read_only": True,
                },
            )
            return

        if path == "/":
            self._send_json(
                200,
                {
                    "server": SERVER_NAME,
                    "version": FRAMEWORK_VERSION,
                    "read_only": True,
                    "mcp_url": get_mcp_url(),
                    "endpoint": "/mcp",
                    "tools": [tool["name"] for tool in TOOL_DEFINITIONS],
                },
            )
            return

        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path != "/mcp":
            self._send_json(404, {"error": "Not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length header"})
            return

        if length <= 0 or length > MAX_HTTP_BODY_BYTES:
            self._send_json(
                413 if length > MAX_HTTP_BODY_BYTES else 400,
                {"error": f"Request body must be between 1 and {MAX_HTTP_BODY_BYTES} bytes."},
            )
            return

        raw_body = self.rfile.read(length)
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send_json(
                400,
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                },
            )
            return

        response = handle_jsonrpc_request(payload)
        if response is None:
            self.send_response(204)
            self.end_headers()
            return
        self._send_json(200, response)


def create_http_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    """Create a read-only HTTP MCP server bound to host:port."""
    return ThreadingHTTPServer((host, port), AMOHCMCPHttpHandler)


def run_http(host: str = "127.0.0.1", port: int = 8765) -> int:
    """Start the HTTP MCP server and serve until interrupted."""
    server = create_http_server(host=host, port=port)
    actual_host, actual_port = server.server_address[:2]
    print(f"AMOHC MCP HTTP server (read-only) listening at http://{actual_host}:{actual_port}/mcp", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AMOHC read-only MCP server (stdio or HTTP).")
    parser.add_argument(
        "--transport",
        choices=("stdio", "http"),
        default="stdio",
        help="Transport mode: 'stdio' for local/air-gapped clusters or 'http' for network mode.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="HTTP bind port (default: 8765)")
    args = parser.parse_args(argv)

    if args.transport == "stdio":
        return run_stdio()
    return run_http(host=args.host, port=args.port)


if __name__ == "__main__":
    sys.exit(main())
