"""Unit tests for AMOHC MCP Central Brain tools (search_lessons and get_lesson)."""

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
from mcp_server.guardrails import MAX_PARAM_LENGTH  # noqa: E402
from mcp_server.protocol import handle_jsonrpc_request  # noqa: E402


def test_search_lessons_filters_by_language_topic_and_limit() -> None:
    """search_lessons must filter by language/topic and respect limit."""
    all_res = content.search_lessons()
    assert all_res["total"] >= 3
    assert all(item["reviewed"] is True for item in all_res["lessons"])

    fortran_res = content.search_lessons(language="fortran")
    fortran_ids = {item["id"] for item in fortran_res["lessons"]}
    assert "fortran-one-based-column-major" in fortran_ids
    assert "yaml-scientific-notation-float" not in fortran_ids

    nan_res = content.search_lessons(topic="nan")
    assert any(item["id"] == "non-finite-nan-inf-guard" for item in nan_res["lessons"])

    limited = content.search_lessons(limit=1)
    assert len(limited["lessons"]) == 1
    assert limited["limit"] == 1

    with pytest.raises(ValueError, match="limit"):
        content.search_lessons(limit=0)
    with pytest.raises(ValueError, match="limit"):
        content.search_lessons(limit=True)  # type: ignore[arg-type]


def test_get_lesson_returns_full_card_and_blocks_traversal() -> None:
    """get_lesson must return full Lesson Card fields and reject unknown IDs or traversal."""
    card = content.get_lesson("fortran-one-based-column-major")
    assert card["id"] == "fortran-one-based-column-major"
    assert card["reviewed"] is True
    for field in ("symptom", "root_cause", "rule", "regression_check"):
        assert isinstance(card[field], str) and card[field].strip()

    with pytest.raises(FileNotFoundError):
        content.get_lesson("does-not-exist")

    for bad_id in ("../AGENTS.md", "../../etc/passwd", "a/b", ""):
        res = handle_jsonrpc_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "get_lesson", "arguments": {"id": bad_id}},
            }
        )
        assert res is not None and res["result"]["isError"] is True


def test_unreviewed_lessons_are_never_served(monkeypatch) -> None:
    """Only reviewed lessons merged on main may be returned by search_lessons or get_lesson."""
    monkeypatch.setattr(
        content,
        "_load_reviewed_lesson_index",
        lambda: [],
    )
    assert content.search_lessons()["lessons"] == []
    with pytest.raises(FileNotFoundError):
        content.get_lesson("fortran-one-based-column-major")


def test_stdio_and_http_transports_serve_lesson_tools_with_caps() -> None:
    """Both stdio and HTTP transports must serve search_lessons & get_lesson and enforce input caps."""
    stdio_in = io.StringIO(
        "\n".join(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": "search_lessons", "arguments": {"language": "yaml"}},
                    }
                ),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": "get_lesson", "arguments": {"id": "non-finite-nan-inf-guard"}},
                    }
                ),
            ]
        )
        + "\n"
    )
    stdio_out = io.StringIO()
    assert server.run_stdio(stdin=stdio_in, stdout=stdio_out) == 0
    responses = [json.loads(line) for line in stdio_out.getvalue().splitlines() if line.strip()]
    search_payload = json.loads(responses[0]["result"]["content"][0]["text"])
    assert any(item["id"] == "yaml-scientific-notation-float" for item in search_payload["lessons"])
    card_payload = json.loads(responses[1]["result"]["content"][0]["text"])
    assert card_payload["id"] == "non-finite-nan-inf-guard"

    httpd = server.create_http_server(host="127.0.0.1", port=0)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/mcp",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {"name": "search_lessons", "arguments": {"language": "fortran", "limit": 5}},
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            rpc = json.loads(resp.read().decode("utf-8"))
            data = json.loads(rpc["result"]["content"][0]["text"])
            assert any(item["id"] == "fortran-one-based-column-major" for item in data["lessons"])

        # Oversized topic argument must be rejected with HTTP 400.
        bad_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/mcp",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {"name": "search_lessons", "arguments": {"topic": "z" * (MAX_PARAM_LENGTH + 5)}},
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_400:
            urllib.request.urlopen(bad_req, timeout=5)
        assert exc_400.value.code == 400
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)
