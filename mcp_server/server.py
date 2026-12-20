"""AMOHC read-only MCP server supporting local stdio and HTTP transports."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, TextIO
from urllib.parse import parse_qs, urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mcp_server import FRAMEWORK_VERSION, SERVER_NAME  # noqa: E402
from mcp_server.content import get_mcp_url  # noqa: E402
from mcp_server.guardrails import (  # noqa: E402
    DEFAULT_RATE_LIMIT,
    DEFAULT_RATE_WINDOW_SECONDS,
    RateLimiter,
    authenticate_request,
    emit_audit_log,
)
from mcp_server.protocol import TOOL_DEFINITIONS, handle_jsonrpc_request  # noqa: E402

MAX_HTTP_BODY_BYTES = 64 * 1024
MAX_REJECT_DRAIN_BYTES = 256 * 1024

_DEFAULT_LIMITER_LOCK = threading.Lock()
_DEFAULT_LIMITER: RateLimiter | None = None


def _get_default_rate_limiter() -> RateLimiter:
    """Return a lazy process-wide RateLimiter for serverless handlers without a server attribute."""
    global _DEFAULT_LIMITER
    with _DEFAULT_LIMITER_LOCK:
        if _DEFAULT_LIMITER is None:
            max_reqs = int(os.environ.get("AMOHC_MCP_RATE_LIMIT", str(DEFAULT_RATE_LIMIT)))
            window_secs = float(os.environ.get("AMOHC_MCP_RATE_WINDOW", str(DEFAULT_RATE_WINDOW_SECONDS)))
            _DEFAULT_LIMITER = RateLimiter(max_requests=max_reqs, window_seconds=window_secs)
        return _DEFAULT_LIMITER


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

    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        extra_headers: dict[str, str] | None = None,
        *,
        close_conn: bool = False,
    ) -> None:
        raw = json.dumps(payload).encode("utf-8")
        if close_conn:
            self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if close_conn:
            self.send_header("Connection", "close")
        if extra_headers:
            for key, val in extra_headers.items():
                self.send_header(key, val)
        self.end_headers()
        self.wfile.write(raw)
        self.wfile.flush()

    def _resolve_route(self, method: str) -> str:
        """Resolve logical route (/health, /mcp, or /) across local HTTP and Vercel rewrites."""
        parsed = urlparse(self.path)
        query_route = parse_qs(parsed.query).get("route", [""])[0].strip().lower()
        if query_route == "health":
            return "/health"
        if query_route == "mcp":
            return "/mcp"
        if query_route == "root":
            return "/"
        if parsed.path == "/api/mcp":
            return "/mcp" if method == "POST" else "/"
        return parsed.path or "/"

    def _drain_small_body(self, length: int) -> None:
        """Drain bounded request bytes before sending 4xx so Windows sockets do not reset mid-upload."""
        if 0 < length <= MAX_REJECT_DRAIN_BYTES:
            try:
                self.rfile.read(length)
            except OSError:
                pass

    def _client_ip(self) -> str:
        forwarded = self.headers.get("X-Forwarded-For", "").strip()
        if forwarded:
            return forwarded.split(",")[0].strip()
        return self.client_address[0] if self.client_address else "unknown"

    def _enforce_guardrails(self, method: str, path: str, start: float) -> bool:
        ip = self._client_ip()
        authed, auth_err = authenticate_request(self.headers.get("Authorization"))
        if not authed:
            emit_audit_log(
                method=method,
                path=path,
                status=401,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                client_ip=ip,
            )
            self._send_json(401, {"error": auth_err or "Unauthorized"})
            return False

        limiter: RateLimiter | None = getattr(self.server, "rate_limiter", None)
        if limiter is None and not hasattr(self.server, "rate_limiter"):
            limiter = _get_default_rate_limiter()
        if limiter is not None:
            allowed, retry_after = limiter.check(ip)
            if not allowed:
                emit_audit_log(
                    method=method,
                    path=path,
                    status=429,
                    latency_ms=(time.perf_counter() - start) * 1000.0,
                    client_ip=ip,
                )
                self._send_json(
                    429,
                    {"error": "Rate limit exceeded. Try again later.", "retry_after_seconds": retry_after},
                    extra_headers={"Retry-After": str(retry_after)},
                )
                return False
        return True

    def do_GET(self) -> None:  # noqa: N802
        start = time.perf_counter()
        path = self._resolve_route("GET")
        ip = self._client_ip()
        if not self._enforce_guardrails("GET", path, start):
            return

        if path == "/health":
            status = 200
            self._send_json(
                status,
                {
                    "status": "ok",
                    "server": SERVER_NAME,
                    "version": FRAMEWORK_VERSION,
                    "read_only": True,
                },
            )
        elif path == "/":
            status = 200
            self._send_json(
                status,
                {
                    "server": SERVER_NAME,
                    "version": FRAMEWORK_VERSION,
                    "read_only": True,
                    "mcp_url": get_mcp_url(),
                    "endpoint": "/mcp",
                    "tools": [tool["name"] for tool in TOOL_DEFINITIONS],
                },
            )
        else:
            status = 404
            self._send_json(status, {"error": "Not found"})

        emit_audit_log(
            method="GET",
            path=path,
            status=status,
            latency_ms=(time.perf_counter() - start) * 1000.0,
            client_ip=ip,
        )

    def do_POST(self) -> None:  # noqa: N802
        start = time.perf_counter()
        path = self._resolve_route("POST")
        ip = self._client_ip()
        if not self._enforce_guardrails("POST", path, start):
            return

        if path != "/mcp":
            self._send_json(404, {"error": "Not found"})
            emit_audit_log(method="POST", path=path, status=404, latency_ms=(time.perf_counter() - start) * 1000.0, client_ip=ip)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length header"}, close_conn=True)
            emit_audit_log(method="POST", path=path, status=400, latency_ms=(time.perf_counter() - start) * 1000.0, client_ip=ip)
            return

        if length <= 0 or length > MAX_HTTP_BODY_BYTES:
            status = 413 if length > MAX_HTTP_BODY_BYTES else 400
            self._drain_small_body(length)
            self._send_json(
                status,
                {"error": f"Request body must be between 1 and {MAX_HTTP_BODY_BYTES} bytes."},
                close_conn=True,
            )
            emit_audit_log(method="POST", path=path, status=status, latency_ms=(time.perf_counter() - start) * 1000.0, client_ip=ip)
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
            emit_audit_log(method="POST", path=path, status=400, latency_ms=(time.perf_counter() - start) * 1000.0, client_ip=ip)
            return

        tool_name: str | None = None
        if isinstance(payload, dict) and payload.get("method") == "tools/call":
            params = payload.get("params")
            if isinstance(params, dict) and isinstance(params.get("name"), str):
                tool_name = params["name"]

        response = handle_jsonrpc_request(payload)
        if response is None:
            self.send_response(204)
            self.end_headers()
            emit_audit_log(method="POST", path=path, status=204, latency_ms=(time.perf_counter() - start) * 1000.0, client_ip=ip, tool_name=tool_name)
            return

        err = response.get("error")
        status = 400 if isinstance(err, dict) and err.get("code") in (-32600, -32602) else 200
        self._send_json(status, response)
        emit_audit_log(method="POST", path=path, status=status, latency_ms=(time.perf_counter() - start) * 1000.0, client_ip=ip, tool_name=tool_name)


def create_http_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    *,
    rate_limiter: RateLimiter | None = None,
) -> ThreadingHTTPServer:
    """Create a read-only HTTP MCP server bound to host:port with guardrails."""
    httpd = ThreadingHTTPServer((host, port), AMOHCMCPHttpHandler)
    if rate_limiter is None:
        max_reqs = int(os.environ.get("AMOHC_MCP_RATE_LIMIT", str(DEFAULT_RATE_LIMIT)))
        window_secs = float(os.environ.get("AMOHC_MCP_RATE_WINDOW", str(DEFAULT_RATE_WINDOW_SECONDS)))
        rate_limiter = RateLimiter(max_requests=max_reqs, window_seconds=window_secs)
    httpd.rate_limiter = rate_limiter  # type: ignore[attr-defined]
    return httpd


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
