"""API, localhost-security, and persistence tests for tools/mme_server.py and tools/mme_ui/."""

from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.check_knowledge import validate_knowledge  # noqa: E402
from tools.mme_board import BOARD_COLUMNS, main as mme_board_main, validate_board  # noqa: E402
from tools.mme_server import UI_DIR, create_server, main as mme_server_main  # noqa: E402


def _seed_workspace(
    work_dir: Path,
    *,
    project_name: str = "demo_solver",
    human_confirmed: bool = True,
    open_questions: list | None = None,
) -> tuple[Path, Path]:
    work_dir.mkdir(parents=True, exist_ok=True)
    initial_status = "Needs User Review" if human_confirmed and not open_questions else "Backlog"
    initial_agent = "porter" if initial_status == "Needs User Review" else "extractor"

    board = {
        "schema_version": "1.0",
        "project": project_name,
        "connector_path": f"connectors/{project_name}/connector.yaml",
        "columns": list(BOARD_COLUMNS),
        "tickets": [
            {
                "id": "T-01",
                "title": "Port step_kernel (solver.f90:L10-L30)",
                "type": "port",
                "status": initial_status,
                "routine": "step_kernel",
                "routine_id": "solver.f90::step_kernel",
                "file": "legacy/solver.f90",
                "source_lines": "L10-L30",
                "assigned_agent": initial_agent,
                "depends_on": [],
                "approved_by_human": False,
                "notes": "Pending engineer review.",
            }
        ],
    }
    board_path = work_dir / "board.json"
    board_path.write_text(json.dumps(board, indent=2), encoding="utf-8")

    knowledge = {
        "project": project_name,
        "legacy_language": "fortran",
        "routines": [
            {
                "routine_id": "solver.f90::step_kernel",
                "file": "legacy/solver.f90",
                "line_start": 10,
                "line_end": 30,
                "purpose": "Advance 1D field by one explicit step.",
                "inputs": [{"name": "u", "type": "real(8)", "shape": "(n)", "units": "K"}],
                "outputs": [{"name": "u_next", "type": "real(8)", "shape": "(n)", "units": "K"}],
                "equations": ["u_next(i) = u(i) + r * (u(i-1) - 2*u(i) + u(i+1))"],
                "risks": ["Requires 1-based to 0-based index translation."],
                "open_questions": open_questions if open_questions is not None else [],
                "human_confirmed": human_confirmed,
            }
        ],
    }
    knowledge_path = work_dir / "knowledge.json"
    knowledge_path.write_text(json.dumps(knowledge, indent=2), encoding="utf-8")
    return board_path, knowledge_path


def _http_get(url: str) -> tuple[int, bytes]:
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.status, resp.read()


def _http_post_json(url: str, payload: dict) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def test_server_enforces_localhost_only_and_offline_ui(tmp_path: Path) -> None:
    """Server must bind strictly to localhost, reject 0.0.0.0, and ship 100% offline UI assets."""
    work_dir = tmp_path / "work" / "demo_solver"
    _seed_workspace(work_dir)

    assert mme_server_main([str(work_dir), "--host", "0.0.0.0"]) == 1

    server = create_server(work_dir, host="127.0.0.1", port=0)
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()

    for asset in ("index.html", "styles.css", "app.js"):
        asset_path = UI_DIR / asset
        assert asset_path.is_file()
        text = asset_path.read_text(encoding="utf-8")
        assert "http://" not in text and "https://" not in text

    html_text = (UI_DIR / "index.html").read_text(encoding="utf-8")
    js_text = (UI_DIR / "app.js").read_text(encoding="utf-8")
    assert 'id="ticketModal"' in html_text
    assert 'id="contextDrawer"' not in html_text
    assert "closeModalOnBackdrop" in js_text
    assert "event.target === dialogEl" in js_text
    assert "renderGateBox" in js_text
    assert "dep-chip" in js_text


def test_ui_state_and_approve_updates_board_for_gate(tmp_path: Path) -> None:
    """GET /api/state serves board+knowledge and POST /api/tickets/approve enables mme_board check-approved PASS."""
    work_dir = tmp_path / "work" / "demo_solver"
    board_path, _ = _seed_workspace(work_dir)

    server = create_server(work_dir, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"

    try:
        status, html_bytes = _http_get(f"{base_url}/")
        assert status == 200
        assert b"AMOHC Migration Management Environment" in html_bytes
        assert b"Missing Tool? Request via MME" in html_bytes

        # Pre-approval check-approved fails.
        assert mme_board_main(["check-approved", "T-01", "--board", str(board_path)]) == 1

        st_code, state = _http_get(f"{base_url}/api/state")
        assert st_code == 200
        state_json = json.loads(state.decode("utf-8"))
        assert state_json["project"] == "demo_solver"
        assert state_json["board"]["tickets"][0]["id"] == "T-01"
        assert state_json["knowledge"]["routines"][0]["line_start"] == 10

        app_code, app_res = _http_post_json(
            f"{base_url}/api/tickets/approve",
            {"ticket_id": "T-01", "notes": "Reviewed stencil and BCs."},
        )
        assert app_code == 200
        assert app_res["ticket"]["approved_by_human"] is True
        assert app_res["ticket"]["status"] == "Approved"
        assert app_res["gate_ready"] is True

        # CLI gate now passes!
        assert mme_board_main(["check-approved", "T-01", "--board", str(board_path)]) == 0

        # Reject returns ticket to Needs User Review and clears approval.
        rej_code, rej_res = _http_post_json(
            f"{base_url}/api/tickets/reject",
            {"ticket_id": "T-01", "status": "Needs User Review", "notes": "Recheck units."},
        )
        assert rej_code == 200
        assert rej_res["ticket"]["approved_by_human"] is False
        assert mme_board_main(["check-approved", "T-01", "--board", str(board_path)]) == 1
    finally:
        server.shutdown()
        server.server_close()


def test_answer_open_question_and_request_missing_tool(tmp_path: Path) -> None:
    """Answering open questions updates knowledge.json cleanly and tool requests log valid approved tickets."""
    work_dir = tmp_path / "work" / "demo_solver"
    board_path, knowledge_path = _seed_workspace(
        work_dir,
        human_confirmed=False,
        open_questions=["Confirm grid boundary condition."],
    )

    server = create_server(work_dir, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"

    try:
        # Answer Q1 and confirm routine knowledge -> knowledge.json becomes valid and T-01 advances.
        code, res = _http_post_json(
            f"{base_url}/api/knowledge/answer",
            {
                "routine_id": "solver.f90::step_kernel",
                "question_index": 0,
                "answer": "Fixed zero Dirichlet boundaries.",
                "human_confirmed": True,
            },
        )
        assert code == 200
        assert res["routine"]["human_confirmed"] is True
        assert validate_knowledge(knowledge_path) == []

        updated_board = json.loads(board_path.read_text(encoding="utf-8"))
        assert updated_board["tickets"][0]["status"] == "Needs User Review"
        assert updated_board["tickets"][0]["assigned_agent"] == "porter"

        # Log missing tool request via MME -> creates approved tool_request ticket + tool_requests.json.
        req_code, req_res = _http_post_json(
            f"{base_url}/api/tool-requests",
            {
                "tool_name": "hdf5_field_extract",
                "scope": "reusable_auto_pr",
                "purpose": "Extract datasets cleanly for verify.py.",
            },
        )
        assert req_code == 200
        new_ticket = req_res["ticket"]
        assert new_ticket["type"] == "tool_request"
        assert new_ticket["status"] == "Approved"
        assert new_ticket["approved_by_human"] is True
        assert (work_dir / "tool_requests.json").is_file()

        full_board = json.loads(board_path.read_text(encoding="utf-8"))
        assert validate_board(full_board) == []
        assert mme_board_main(["check-approved", new_ticket["id"], "--board", str(board_path)]) == 0
    finally:
        server.shutdown()
        server.server_close()


def test_multi_project_work_root_lists_pending_siblings(tmp_path: Path) -> None:
    """Serving a root work/ folder exposes project switching and pending sibling alerts."""
    work_root = tmp_path / "work"
    _seed_workspace(work_root / "proj_a", project_name="proj_a")
    _seed_workspace(work_root / "proj_b", project_name="proj_b")

    server = create_server(work_root, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}"

    try:
        status, raw = _http_get(f"{base_url}/api/state?project=proj_b")
        assert status == 200
        data = json.loads(raw.decode("utf-8"))
        assert data["project"] == "proj_b"
        assert data["projects"] == ["proj_a", "proj_b"]
        assert len(data["pending_projects"]) == 1
        assert data["pending_projects"][0]["project"] == "proj_a"
    finally:
        server.shutdown()
        server.server_close()


def test_mme_server_exposes_benchmark_report_and_ui_renders_pct_error(tmp_path: Path) -> None:
    """/api/state includes benchmark_report.json and static MME UI includes benchmark + % error rendering."""
    work_dir = tmp_path / "work" / "bench_proj"
    _seed_workspace(work_dir, project_name="bench_proj")
    (work_dir / "benchmark_report.json").write_text(
        json.dumps(
            {
                "passed": False,
                "status": "FAIL",
                "legacy_avg_seconds": 0.4,
                "modern_avg_seconds": 0.2,
                "speedup": 2.0,
                "max_diff": 0.5,
                "max_pct_error": 25.0,
                "mean_pct_error": 12.5,
                "matched_values": 1,
                "total_values": 2,
                "error_detail": "FAIL: Value mismatch at index 1",
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    server = create_server(work_dir, host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, raw = _http_get(f"http://127.0.0.1:{port}/api/state")
        assert status == 200
        payload = json.loads(raw.decode("utf-8"))
        assert payload["benchmark_report"]["max_pct_error"] == 25.0
        assert payload["benchmark_report"]["speedup"] == 2.0

        html = (UI_DIR / "index.html").read_text(encoding="utf-8")
        js = (UI_DIR / "app.js").read_text(encoding="utf-8")
        assert "benchmarkBanner" in html
        assert "renderBenchmarkSummary" in js
        assert "Max % Error" in js
    finally:
        server.shutdown()
        server.server_close()
