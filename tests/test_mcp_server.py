"""Unit tests for the read-only AMOHC MCP server (stdio + HTTP transports)."""

from __future__ import annotations

import io
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mcp_server import content, server  # noqa: E402
from mcp_server.protocol import handle_jsonrpc_request  # noqa: E402


def test_read_only_tools_return_reviewed_repo_content(monkeypatch) -> None:
    """All 9 read-only MCP tools should return reviewed repo assets and respect AMOHC_MCP_URL."""
    monkeypatch.delenv("AMOHC_MCP_URL", raising=False)
    default_ver = content.get_version()
    assert default_ver["mcp_url"] == "https://amohcmcp.vercel.app"

    monkeypatch.setenv("AMOHC_MCP_URL", "https://internal-hpc.example.org/mcp")
    ver = content.get_version()
    assert ver["read_only"] is True
    assert ver["mcp_url"] == "https://internal-hpc.example.org/mcp"

    skills = content.list_skills()["skills"]
    skill_names = {s["name"] for s in skills}
    assert {"port-routine", "verify-and-benchmark", "mme-manager"}.issubset(skill_names)
    assert "# Skill: Port Routine" in content.get_skill("port-routine")["content"]

    roles = content.list_roles()["roles"]
    role_names = {r["name"] for r in roles}
    assert {"porter", "verifier", "manager"}.issubset(role_names)
    assert "# Role: Porter" in content.get_role("porter")["content"]

    wf = content.get_workflow("modernize-codebase")
    assert "Human Approved: yes" in wf["content"]

    tpl_default = content.get_connector_template("default")
    assert "legacy_path" in tpl_default["connector_yaml"]
    tpl_mpi = content.get_connector_template("mpi")
    assert "mpirun" in tpl_mpi["profile_notes"]

    docs = content.list_docs()["docs"]
    doc_slugs = {d["slug"] for d in docs}
    assert {"overview", "verification", "mcp-tools", "changelog"}.issubset(doc_slugs)
    assert "# Verification" in content.get_doc("verification")["content"]
    assert "# Changelog" in content.get_doc("changelog")["content"]


def test_stdio_transport_handles_initialize_list_and_call() -> None:
    """Local stdio transport must answer initialize, tools/list, and tools/call cleanly."""
    requests = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "list_skills", "arguments": {}},
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "get_connector_template", "arguments": {"profile": "default"}},
                }
            ),
            "{bad json",
        ]
    ) + "\n"

    out = io.StringIO()
    rc = server.run_stdio(stdin=io.StringIO(requests), stdout=out)
    assert rc == 0

    lines = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
    # Notification emits no response, so 5 responses total.
    assert [msg["id"] for msg in lines] == [1, 2, 3, 4, None]
    assert lines[0]["result"]["serverInfo"]["name"] == "amohc-mcp"
    tool_names = {t["name"] for t in lines[1]["result"]["tools"]}
    assert "list_roles" in tool_names and "get_doc" in tool_names

    skills_payload = json.loads(lines[2]["result"]["content"][0]["text"])
    assert any(s["name"] == "port-routine" for s in skills_payload["skills"])
    tpl_payload = json.loads(lines[3]["result"]["content"][0]["text"])
    assert "verification:" in tpl_payload["connector_yaml"]
    assert lines[4]["error"]["code"] == -32700


def test_http_transport_serves_health_and_mcp_jsonrpc() -> None:
    """HTTP transport must serve GET /health, GET /, and POST /mcp JSON-RPC 2.0."""
    httpd = server.create_http_server(host="127.0.0.1", port=0)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
            assert resp.status == 200
            health = json.loads(resp.read().decode("utf-8"))
            assert health["status"] == "ok" and health["read_only"] is True

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/mcp",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {"name": "list_roles", "arguments": {}},
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            rpc = json.loads(resp.read().decode("utf-8"))
            roles_data = json.loads(rpc["result"]["content"][0]["text"])
            assert any(r["name"] == "porter" for r in roles_data["roles"])

        # Oversized body must be rejected with HTTP 413.
        big_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/mcp",
            data=b"{" + b" " * (server.MAX_HTTP_BODY_BYTES + 10) + b"}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(big_req, timeout=5)
        assert exc_info.value.code == 413
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


def test_security_boundaries_block_traversal_extra_args_and_shell_writes() -> None:
    """Server must block path traversal, reject lab-file/extra args, and contain zero shell/write calls."""
    for bad_slug in ("../AGENTS.md", "../../etc/passwd", "a/b", "a\\b", ""):
        res = handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "get_doc", "arguments": {"slug": bad_slug}},
            }
        )
        assert res is not None and res["result"]["isError"] is True

    # Reject unexpected arguments (e.g. attempts to pass lab source code).
    extra_arg_res = handle_jsonrpc_request(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "get_skill",
                "arguments": {"name": "port-routine", "lab_source": "subroutine foo()"},
            },
        }
    )
    assert extra_arg_res is not None and extra_arg_res["result"]["isError"] is True
    assert "Unexpected argument" in extra_arg_res["result"]["content"][0]["text"]

    # Static check: mcp_server/ never imports subprocess or writes files.
    for py_file in (REPO_ROOT / "mcp_server").glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        assert "subprocess" not in src
        assert "os.system" not in src
        assert "write_text" not in src
        assert "write_bytes" not in src


def test_http_rate_limit_429_and_oversized_input_400(caplog) -> None:
    """HTTP server must reject rate-limit bursts with 429 and oversized params with 400 without logging payloads."""
    from mcp_server.guardrails import MAX_PARAM_LENGTH, RateLimiter

    limiter = RateLimiter(max_requests=2, window_seconds=60.0)
    httpd = server.create_http_server(host="127.0.0.1", port=0, rate_limiter=limiter)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    secret_marker = "DO_NOT_LOG_THIS_PAYLOAD_TOKEN"
    try:
        with caplog.at_level("INFO", logger="amohc.mcp.audit"):
            # 1st request: oversized parameter -> HTTP 400.
            oversized_slug = "x" * (MAX_PARAM_LENGTH + 5) + secret_marker
            bad_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/mcp",
                data=json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": "get_doc", "arguments": {"slug": oversized_slug}},
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with pytest.raises(urllib.error.HTTPError) as exc_400:
                urllib.request.urlopen(bad_req, timeout=5)
            assert exc_400.value.code == 400

            # 2nd request: valid /health -> HTTP 200.
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
                assert resp.status == 200

            # 3rd request from same IP exceeds max_requests=2 -> HTTP 429.
            with pytest.raises(urllib.error.HTTPError) as exc_429:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5)
            assert exc_429.value.code == 429
            assert exc_429.value.headers.get("Retry-After") is not None

        # Verify structured audit logs contain metadata only, never request arguments/payloads.
        assert len(caplog.records) == 3
        for rec in caplog.records:
            assert secret_marker not in rec.message
            parsed = json.loads(rec.message)
            assert {"timestamp", "method", "path", "tool", "status", "latency_ms", "client_hash"}.issubset(parsed.keys())
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


def test_http_optional_auth_hook_enforces_bearer_token_when_configured(monkeypatch) -> None:
    """When AMOHC_MCP_API_KEY is set, requests must provide a matching Bearer token."""
    monkeypatch.setenv("AMOHC_MCP_API_KEY", "test-secret-key-123")
    httpd = server.create_http_server(host="127.0.0.1", port=0)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        with pytest.raises(urllib.error.HTTPError) as exc_401:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5)
        assert exc_401.value.code == 401

        authed_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/health",
            headers={"Authorization": "Bearer test-secret-key-123"},
        )
        with urllib.request.urlopen(authed_req, timeout=5) as resp:
            assert resp.status == 200
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


def test_vercel_config_entrypoint_rewrites_and_mcp_url(monkeypatch) -> None:
    """Vercel api/mcp.py handler, vercel.json rewrites, requirements.txt, and AMOHC_MCP_URL must work together."""
    from http.server import ThreadingHTTPServer

    from api.mcp import handler as vercel_handler

    vercel_cfg_path = REPO_ROOT / "vercel.json"
    assert vercel_cfg_path.is_file()
    vercel_cfg = json.loads(vercel_cfg_path.read_text(encoding="utf-8"))
    rewrites = {entry["source"]: entry["destination"] for entry in vercel_cfg["rewrites"]}
    assert rewrites["/"] == "/api/mcp?route=root"
    assert rewrites["/health"] == "/api/mcp?route=health"
    assert rewrites["/mcp"] == "/api/mcp?route=mcp"

    include_glob = vercel_cfg["functions"]["api/mcp.py"]["includeFiles"]
    for req_dir in ("mcp_server/**", ".agents/**", "connectors/_template/**", "docs/**", "CHANGELOG.md"):
        assert req_dir in include_glob

    req_txt = (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "pyyaml" in req_txt
    assert "numpy" not in req_txt and "pytest" not in req_txt

    api_src = (REPO_ROOT / "api" / "mcp.py").read_text(encoding="utf-8")
    assert "subprocess" not in api_src and "write_text" not in api_src

    monkeypatch.setenv("AMOHC_MCP_URL", "https://custom-lab-mcp.example.org")
    # Reset module-level fallback limiter cleanly for an isolated serverless test.
    monkeypatch.setattr(server, "_DEFAULT_LIMITER", None)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), vercel_handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/mcp?route=health", timeout=5) as resp:
            assert resp.status == 200
            assert json.loads(resp.read().decode("utf-8"))["status"] == "ok"

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/mcp?route=root", timeout=5) as resp:
            assert resp.status == 200
            root_info = json.loads(resp.read().decode("utf-8"))
            assert root_info["mcp_url"] == "https://custom-lab-mcp.example.org"
            assert {"list_skills", "list_roles", "get_connector_template"}.issubset(root_info["tools"])

        for tool_name in ("list_skills", "list_roles", "get_connector_template"):
            rpc_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/mcp?route=mcp",
                data=json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": tool_name,
                        "method": "tools/call",
                        "params": {"name": tool_name, "arguments": {}},
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(rpc_req, timeout=5) as resp:
                assert resp.status == 200
                body = json.loads(resp.read().decode("utf-8"))
                assert body["result"]["isError"] is False
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)
