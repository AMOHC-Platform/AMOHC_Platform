"""Unit tests for MME Kanban board schema (board.json) and tools/mme_board.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.check_knowledge import validate_knowledge  # noqa: E402
from tools.map_deps import map_dependencies  # noqa: E402
from tools.mme_board import (  # noqa: E402
    BOARD_COLUMNS,
    REQUIRED_TICKET_FIELDS,
    check_ticket_approved,
    main,
    validate_board,
)


def _setup_sample_project(tmp_path: Path, *, all_confirmed: bool = True) -> tuple[Path, Path, Path]:
    src_dir = tmp_path / "legacy"
    src_dir.mkdir(parents=True, exist_ok=True)
    math_c = src_dir / "math_ops.c"
    math_c.write_text(
        "double helper_norm(double x) {\n"
        "    return x * x;\n"
        "}\n\n"
        "int main(void) {\n"
        "    double v = helper_norm(2.0);\n"
        "    return (v > 0.0) ? 0 : 1;\n"
        "}\n",
        encoding="utf-8",
    )

    dep_graph = map_dependencies(src_dir)
    dep_path = tmp_path / "dep_graph.json"
    dep_path.write_text(json.dumps(dep_graph, indent=2), encoding="utf-8")

    connector_path = tmp_path / "connector.yaml"
    connector_path.write_text(
        'project:\n  name: "sample_solver"\n  legacy_language: "c"\n  target_language: "python"\n',
        encoding="utf-8",
    )

    knowledge = {
        "project": "sample_solver",
        "legacy_language": "c",
        "routines": [
            {
                "routine_id": "helper_norm",
                "file": math_c.as_posix(),
                "line_start": 1,
                "line_end": 3,
                "purpose": "Square scalar input.",
                "inputs": [{"name": "x", "type": "double"}],
                "outputs": [{"name": "return", "type": "double"}],
                "equations": ["x^2"],
                "risks": [],
                "open_questions": [],
                "human_confirmed": True,
            },
            {
                "routine_id": "main",
                "file": math_c.as_posix(),
                "line_start": 5,
                "line_end": 8,
                "purpose": "Driver calling helper_norm.",
                "inputs": [],
                "outputs": [{"name": "exit_code", "type": "int"}],
                "equations": [],
                "risks": [],
                "open_questions": [] if all_confirmed else ["Confirm threshold 0.0 units."],
                "human_confirmed": all_confirmed,
            },
        ],
    }
    knowledge_path = tmp_path / "knowledge.json"
    knowledge_path.write_text(json.dumps(knowledge, indent=2), encoding="utf-8")
    if all_confirmed:
        assert validate_knowledge(knowledge_path) == []
    return connector_path, dep_path, knowledge_path


def test_board_template_validates_cleanly() -> None:
    """connectors/_template/board.json must match the canonical MME board schema."""
    template_path = REPO_ROOT / "connectors" / "_template" / "board.json"
    assert template_path.is_file()
    board = json.loads(template_path.read_text(encoding="utf-8"))
    assert tuple(board["columns"]) == BOARD_COLUMNS
    assert validate_board(board) == []
    for req_field in REQUIRED_TICKET_FIELDS:
        assert req_field in board["tickets"][0]


def test_generate_board_bottom_up_and_approval_gate_flow(tmp_path: Path) -> None:
    """Generated board orders dependencies bottom-up and blocks unapproved or dependency-blocked tickets."""
    connector_path, dep_path, knowledge_path = _setup_sample_project(tmp_path, all_confirmed=True)
    board_path = tmp_path / "board.json"

    assert main(
        [
            "generate",
            "--connector",
            str(connector_path),
            "--dep-graph",
            str(dep_path),
            "--knowledge",
            str(knowledge_path),
            "--out",
            str(board_path),
        ]
    ) == 0
    assert main(["validate", "--board", str(board_path)]) == 0

    board = json.loads(board_path.read_text(encoding="utf-8"))
    tickets = {t["id"]: t for t in board["tickets"]}
    assert tickets["T-01"]["routine"] == "helper_norm"
    assert tickets["T-01"]["depends_on"] == []
    assert tickets["T-01"]["status"] == "Needs User Review"
    assert tickets["T-01"]["assigned_agent"] == "porter"

    assert tickets["T-02"]["routine"] == "main"
    assert tickets["T-02"]["depends_on"] == ["T-01"]
    assert tickets["T-03"]["type"] == "test"
    assert tickets["T-04"]["type"] == "verify"
    assert tickets["T-04"]["assigned_agent"] == "verifier"

    # Gate blocks unapproved tickets and blocks direct move to In Progress.
    assert main(["check-approved", "T-01", "--board", str(board_path)]) == 1
    assert main(["move", "T-01", "--status", "In Progress", "--board", str(board_path)]) == 1

    # Approve T-01 -> gate passes -> work proceeds -> verify T-01.
    assert main(["approve", "T-01", "--board", str(board_path)]) == 0
    assert main(["check-approved", "T-01", "--board", str(board_path)]) == 0
    assert main(["move", "T-01", "--status", "In Progress", "--board", str(board_path)]) == 0

    # Even if T-02 is human-approved early, gate blocks T-02 until T-01 is Verified.
    assert main(["approve", "T-02", "--board", str(board_path)]) == 0
    assert main(["check-approved", "T-02", "--board", str(board_path)]) == 1

    # Mark T-01 Verified -> T-02 gate now passes!
    assert main(["move", "T-01", "--status", "Verified", "--board", str(board_path)]) == 0
    assert main(["check-approved", "T-02", "--board", str(board_path)]) == 0


def test_unconfirmed_knowledge_stays_in_backlog_for_extractor(tmp_path: Path) -> None:
    """Routines with unanswered open_questions or unconfirmed knowledge start in Backlog assigned to extractor."""
    connector_path, dep_path, knowledge_path = _setup_sample_project(tmp_path, all_confirmed=False)
    board_path = tmp_path / "board.json"

    assert main(
        [
            "generate",
            "--connector",
            str(connector_path),
            "--dep-graph",
            str(dep_path),
            "--knowledge",
            str(knowledge_path),
            "--out",
            str(board_path),
        ]
    ) == 0

    board = json.loads(board_path.read_text(encoding="utf-8"))
    main_ticket = next(t for t in board["tickets"] if t["routine"] == "main")
    assert main_ticket["status"] == "Backlog"
    assert main_ticket["assigned_agent"] == "extractor"
    assert main_ticket["approved_by_human"] is False


def test_retired_missing_and_circular_tickets_are_blocked(tmp_path: Path) -> None:
    """Retired, missing, string-boolean, or circular-dependency boards must strictly FAIL."""
    board = {
        "schema_version": "1.0",
        "project": "demo",
        "columns": list(BOARD_COLUMNS),
        "tickets": [
            {
                "id": "T-01",
                "title": "Port a",
                "type": "port",
                "status": "Retired",
                "routine": "a",
                "source_lines": "L1-L5",
                "assigned_agent": "porter",
                "depends_on": [],
                "approved_by_human": True,
                "notes": "",
            },
            {
                "id": "T-02",
                "title": "Port b",
                "type": "port",
                "status": "Approved",
                "routine": "b",
                "source_lines": "L6-L10",
                "assigned_agent": "porter",
                "depends_on": ["T-03"],
                "approved_by_human": "true",
                "notes": "",
            },
            {
                "id": "T-03",
                "title": "Port c",
                "type": "port",
                "status": "Approved",
                "routine": "c",
                "source_lines": "L11-L15",
                "assigned_agent": "porter",
                "depends_on": ["T-02"],
                "approved_by_human": True,
                "notes": "",
            },
        ],
    }
    ok_missing, _ = check_ticket_approved(board, "T-99")
    assert ok_missing is False

    errors = validate_board(board)
    assert any("boolean" in err for err in errors)
    assert any("Circular dependency" in err for err in errors)

    # Without cycle, Retired ticket is still blocked even if approved_by_human is true.
    board["tickets"] = [board["tickets"][0]]
    ok_retired, retired_errs = check_ticket_approved(board, "T-01")
    assert ok_retired is False
    assert any("Retired" in err for err in retired_errs)


def test_overwrite_protection_merge_and_pending_sibling_warning(tmp_path: Path, capsys) -> None:
    """Protect pending boards from overwrite, support --merge, and warn when sibling projects have pending tickets."""
    connector_a, dep_a, knowledge_a = _setup_sample_project(tmp_path / "proj_a", all_confirmed=True)
    work_root = tmp_path / "work"
    board_a_path = work_root / "sample_solver" / "board.json"

    assert main(
        [
            "generate",
            "--connector",
            str(connector_a),
            "--dep-graph",
            str(dep_a),
            "--knowledge",
            str(knowledge_a),
            "--out",
            str(board_a_path),
        ]
    ) == 0
    assert main(["approve", "T-01", "--board", str(board_a_path), "--notes", "Keep me"]) == 0
    assert main(["move", "T-01", "--status", "Verified", "--board", str(board_a_path)]) == 0
    capsys.readouterr()

    # Re-generating without --merge or --force must FAIL instead of wiping pending/Verified state.
    assert main(
        [
            "generate",
            "--connector",
            str(connector_a),
            "--dep-graph",
            str(dep_a),
            "--knowledge",
            str(knowledge_a),
            "--out",
            str(board_a_path),
        ]
    ) == 1
    assert "Refusing to overwrite existing board" in capsys.readouterr().err

    # Add a brand-new routine and run --merge -> preserves T-01 Verified + appends new ticket.
    legacy_dir = tmp_path / "proj_a" / "legacy"
    extra_c = legacy_dir / "extra_mod.c"
    extra_c.write_text("int extra_helper(int v) { return v + 1; }\n", encoding="utf-8")
    updated_dep = map_dependencies(legacy_dir)
    dep_a.write_text(json.dumps(updated_dep, indent=2), encoding="utf-8")

    assert main(
        [
            "generate",
            "--connector",
            str(connector_a),
            "--dep-graph",
            str(dep_a),
            "--knowledge",
            str(knowledge_a),
            "--out",
            str(board_a_path),
            "--merge",
        ]
    ) == 0
    capsys.readouterr()

    merged_board = json.loads(board_a_path.read_text(encoding="utf-8"))
    by_routine = {t["routine"]: t for t in merged_board["tickets"]}
    assert by_routine["helper_norm"]["status"] == "Verified"
    assert by_routine["helper_norm"]["approved_by_human"] is True
    assert by_routine["helper_norm"]["notes"] == "Keep me"
    assert by_routine["extra_helper"]["id"] == "T-05"
    assert "T-05" in by_routine["sample_solver_verify"]["depends_on"]

    # Starting a second project in its own work folder must warn about sample_solver's pending tickets,
    # while refusing to overwrite sample_solver's board path even with --merge.
    proj_b_root = tmp_path / "proj_b"
    proj_b_root.mkdir()
    connector_b, dep_b, knowledge_b = _setup_sample_project(proj_b_root, all_confirmed=True)
    connector_b.write_text(
        'project:\n  name: "second_solver"\n  legacy_language: "c"\n  target_language: "python"\n',
        encoding="utf-8",
    )

    # Cross-project write to board_a_path must FAIL.
    assert main(
        [
            "generate",
            "--connector",
            str(connector_b),
            "--dep-graph",
            str(dep_b),
            "--knowledge",
            str(knowledge_b),
            "--out",
            str(board_a_path),
        ]
    ) == 1
    capsys.readouterr()

    # Writing second_solver to its own isolated folder succeeds with a clear WARNING about sample_solver.
    board_b_path = work_root / "second_solver" / "board.json"
    assert main(
        [
            "generate",
            "--connector",
            str(connector_b),
            "--dep-graph",
            str(dep_b),
            "--knowledge",
            str(knowledge_b),
            "--out",
            str(board_b_path),
        ]
    ) == 0
    out_text = capsys.readouterr().out
    assert "WARNING: Project `sample_solver` still has" in out_text

    # list-pending summarizes both unfinished projects cleanly.
    assert main(["list-pending", "--work-root", str(work_root)]) == 0
    pending_out = capsys.readouterr().out
    assert "sample_solver" in pending_out and "second_solver" in pending_out


def test_wait_approved_passes_on_approval_and_fails_on_timeout(tmp_path: Path, capsys) -> None:
    """wait-approved must block until human approval arrives, and FAIL cleanly on timeout."""
    import threading
    import time

    connector, dep_graph, knowledge = _setup_sample_project(tmp_path, all_confirmed=True)
    board_path = tmp_path / "board.json"
    assert main(
        [
            "generate",
            "--connector",
            str(connector),
            "--dep-graph",
            str(dep_graph),
            "--knowledge",
            str(knowledge),
            "--out",
            str(board_path),
        ]
    ) == 0
    capsys.readouterr()

    # Without approval, wait-approved must time out and return 1.
    assert main(["wait-approved", "T-01", "--board", str(board_path), "--timeout", "0.15", "--poll-interval", "0.05"]) == 1
    assert "Timed out" in capsys.readouterr().out

    # Simulate human approving in MME UI shortly after listener starts.
    def _approve_later() -> None:
        from tools.mme_board import approve_ticket

        time.sleep(0.1)
        data = json.loads(board_path.read_text(encoding="utf-8"))
        approve_ticket(data, "T-01", notes="Approved from UI")
        board_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    worker = threading.Thread(target=_approve_later, daemon=True)
    worker.start()
    rc = main(["wait-approved", "T-01", "--board", str(board_path), "--timeout", "2.0", "--poll-interval", "0.05"])
    worker.join(timeout=1.0)
    assert rc == 0
    assert "PASS: `T-01`" in capsys.readouterr().out
