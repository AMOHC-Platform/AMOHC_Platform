"""Local MME Kanban board generator, validator, and human-approval gate (board.json)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    print("FAIL: Missing PyYAML. Install dev dependencies with: pip install -r requirements-dev.txt")
    sys.exit(1)

BOARD_COLUMNS = (
    "Backlog",
    "Needs User Review",
    "Approved",
    "In Progress",
    "Verified",
    "Retired",
)
PENDING_STATUSES = frozenset({"Backlog", "Needs User Review", "Approved", "In Progress"})
AGENT_ROLES = ("manager", "mapper", "extractor", "porter", "structurer", "verifier", "optimizer")
TICKET_TYPES = ("port", "test", "verify", "extract", "optimize", "structure", "tool_request")
REQUIRED_TICKET_FIELDS = (
    "id",
    "title",
    "type",
    "status",
    "routine",
    "source_lines",
    "assigned_agent",
    "depends_on",
    "approved_by_human",
    "notes",
)


def _load_json(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"{label} file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"{label} must contain a JSON object: {path}")
    return data


def _has_unanswered_questions(open_questions: Any) -> bool:
    if not isinstance(open_questions, list):
        return True
    for item in open_questions:
        if isinstance(item, str) and item.strip():
            return True
        if isinstance(item, dict) and item.get("answered") is not True:
            return True
    return False


def _index_knowledge(knowledge: dict[str, Any]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for entry in knowledge.get("routines", []):
        if not isinstance(entry, dict):
            continue
        rid = str(entry.get("routine_id", "")).strip()
        file_ref = str(entry.get("file", "")).strip()
        if rid:
            index[rid] = entry
        if file_ref and rid and "::" not in rid:
            index[f"{file_ref}::{rid}"] = entry
    return index


def _index_routines(dep_graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    routines: dict[str, dict[str, Any]] = {}
    for file_entry in dep_graph.get("files", []):
        for routine in file_entry.get("routines", []):
            node_id = f"{routine['file']}::{routine['name']}"
            routines[node_id] = routine
    return routines


def generate_board(
    connector_path: Path,
    dep_graph_path: Path,
    knowledge_path: Path,
) -> dict[str, Any]:
    """Generate an initial MME Kanban board dictionary from connector, dependency, and knowledge files."""
    if not connector_path.is_file():
        raise FileNotFoundError(f"Connector file not found: {connector_path}")
    connector = yaml.safe_load(connector_path.read_text(encoding="utf-8"))
    if not isinstance(connector, dict) or not isinstance(connector.get("project"), dict):
        raise ValueError(f"Invalid connector.yaml structure: {connector_path}")

    dep_graph = _load_json(dep_graph_path, "Dependency graph")
    knowledge = _load_json(knowledge_path, "Knowledge base")

    project = connector["project"]
    project_name = str(project.get("name", "")).strip() or str(knowledge.get("project", "")).strip() or "project"
    routines_by_id = _index_routines(dep_graph)
    knowledge_by_id = _index_knowledge(knowledge)

    port_order: list[str] = list(dep_graph.get("port_order") or routines_by_id.keys())
    edges: list[dict[str, Any]] = list(dep_graph.get("edges", []))

    node_to_ticket_id: dict[str, str] = {}
    for idx, node_id in enumerate(port_order, start=1):
        node_to_ticket_id[node_id] = f"T-{idx:02d}"

    tickets: list[dict[str, Any]] = []
    port_ticket_ids: list[str] = []

    for node_id in port_order:
        tid = node_to_ticket_id[node_id]
        port_ticket_ids.append(tid)
        routine_meta = routines_by_id.get(node_id, {})
        short_name = routine_meta.get("name") or node_id.split("::")[-1]
        file_ref = routine_meta.get("file") or (node_id.split("::")[0] if "::" in node_id else "")

        k_entry = knowledge_by_id.get(node_id) or knowledge_by_id.get(short_name, {})
        line_start = k_entry.get("line_start") or routine_meta.get("line_start") or 1
        line_end = k_entry.get("line_end") or routine_meta.get("line_end") or line_start
        source_lines = f"L{line_start}-L{line_end}"

        deps = sorted(
            {
                node_to_ticket_id[edge["to"]]
                for edge in edges
                if edge.get("from") == node_id and edge.get("to") in node_to_ticket_id and edge["to"] != node_id
            }
        )

        needs_extraction = (
            not k_entry
            or k_entry.get("human_confirmed") is not True
            or _has_unanswered_questions(k_entry.get("open_questions", []))
        )
        status = "Backlog" if needs_extraction else "Needs User Review"
        assigned_agent = "extractor" if needs_extraction else "porter"
        notes = (
            "Knowledge confirmation or open-question resolution required before porting."
            if needs_extraction
            else "Ready for human review and approval before porting."
        )

        short_file = Path(file_ref).name if file_ref else "source"
        tickets.append(
            {
                "id": tid,
                "title": f"Port {short_name} ({short_file}:{source_lines})",
                "type": "port",
                "status": status,
                "routine": short_name,
                "routine_id": node_id,
                "file": file_ref,
                "source_lines": source_lines,
                "assigned_agent": assigned_agent,
                "depends_on": deps,
                "approved_by_human": False,
                "notes": notes,
            }
        )

    next_num = len(tickets) + 1
    test_tid = f"T-{next_num:02d}"
    tickets.append(
        {
            "id": test_tid,
            "title": f"Add standalone unit tests for {project_name}",
            "type": "test",
            "status": "Backlog",
            "routine": f"{project_name}_tests",
            "routine_id": f"{project_name}::tests",
            "file": "",
            "source_lines": "N/A",
            "assigned_agent": "porter",
            "depends_on": list(port_ticket_ids),
            "approved_by_human": False,
            "notes": "Verify unit tests after all routine ports pass.",
        }
    )

    verify_tid = f"T-{next_num + 1:02d}"
    tickets.append(
        {
            "id": verify_tid,
            "title": f"Verify full {project_name} against golden baseline & benchmark speed",
            "type": "verify",
            "status": "Backlog",
            "routine": f"{project_name}_verify",
            "routine_id": f"{project_name}::verify",
            "file": "",
            "source_lines": "N/A",
            "assigned_agent": "verifier",
            "depends_on": [*port_ticket_ids, test_tid],
            "approved_by_human": False,
            "notes": "Must pass tools/verify.py with zero NaN/Inf/timeouts.",
        }
    )

    return {
        "schema_version": "1.0",
        "project": project_name,
        "connector_path": connector_path.as_posix(),
        "columns": list(BOARD_COLUMNS),
        "tickets": tickets,
    }


def validate_board(board: dict[str, Any]) -> list[str]:
    """Validate MME ``board.json`` schema, statuses, roles, and dependency links."""
    errors: list[str] = []
    if not isinstance(board, dict):
        return ["Board must be a JSON object."]

    if not isinstance(board.get("project"), str) or not board["project"].strip():
        errors.append("`project` must be a non-empty string.")

    columns = board.get("columns")
    if columns != list(BOARD_COLUMNS):
        errors.append(f"`columns` must exactly match {list(BOARD_COLUMNS)}.")

    tickets = board.get("tickets")
    if not isinstance(tickets, list):
        errors.append("`tickets` must be a JSON list.")
        return errors

    seen_ids: set[str] = set()
    for idx, ticket in enumerate(tickets):
        if not isinstance(ticket, dict):
            errors.append(f"tickets[{idx}] must be a JSON object.")
            continue
        tid = ticket.get("id")
        prefix = f"Ticket `{tid}`" if isinstance(tid, str) and tid.strip() else f"tickets[{idx}]"
        for req_key in REQUIRED_TICKET_FIELDS:
            if req_key not in ticket:
                errors.append(f"{prefix}: missing required field `{req_key}`.")

        if isinstance(tid, str) and tid.strip():
            if tid in seen_ids:
                errors.append(f"Duplicate ticket id: `{tid}`.")
            seen_ids.add(tid)
        else:
            errors.append(f"tickets[{idx}]: `id` must be a non-empty string.")

        if ticket.get("status") not in BOARD_COLUMNS:
            errors.append(f"{prefix}: invalid `status` {ticket.get('status')!r}.")
        if ticket.get("type") not in TICKET_TYPES:
            errors.append(f"{prefix}: invalid `type` {ticket.get('type')!r}.")
        if ticket.get("assigned_agent") not in AGENT_ROLES:
            errors.append(f"{prefix}: invalid `assigned_agent` {ticket.get('assigned_agent')!r}.")
        if not isinstance(ticket.get("approved_by_human"), bool):
            errors.append(f"{prefix}: `approved_by_human` must be a boolean.")
        if not isinstance(ticket.get("depends_on"), list):
            errors.append(f"{prefix}: `depends_on` must be a list of ticket IDs.")

    adj: dict[str, list[str]] = {}
    for ticket in tickets:
        if not isinstance(ticket, dict) or not isinstance(ticket.get("depends_on"), list):
            continue
        tid = ticket.get("id", "<unknown>")
        valid_deps: list[str] = []
        for dep_id in ticket["depends_on"]:
            if dep_id == tid:
                errors.append(f"Ticket `{tid}` cannot depend on itself.")
            elif dep_id not in seen_ids:
                errors.append(f"Ticket `{tid}` references unknown dependency `{dep_id}`.")
            else:
                valid_deps.append(dep_id)
        if isinstance(tid, str) and tid.strip():
            adj[tid] = valid_deps

    # Detect circular dependencies across tickets via 3-color DFS (0=unvisited, 1=visiting, 2=done).
    visit_state: dict[str, int] = {}

    def _has_cycle(node: str) -> bool:
        state = visit_state.get(node, 0)
        if state == 1:
            return True
        if state == 2:
            return False
        visit_state[node] = 1
        for dep in adj.get(node, []):
            if _has_cycle(dep):
                return True
        visit_state[node] = 2
        return False

    for tid in adj:
        if visit_state.get(tid, 0) == 0 and _has_cycle(tid):
            errors.append(f"Circular dependency detected involving ticket `{tid}`.")
            break

    return errors


def check_ticket_approved(board: dict[str, Any], ticket_id: str) -> tuple[bool, list[str]]:
    """Return ``(True, [])`` iff ``ticket_id`` is human-approved and all ``depends_on`` are ``Verified``."""
    schema_errors = validate_board(board)
    if schema_errors:
        return False, schema_errors

    tickets_by_id = {t["id"]: t for t in board["tickets"]}
    ticket = tickets_by_id.get(ticket_id)
    if ticket is None:
        return False, [f"Ticket `{ticket_id}` not found on board."]

    errors: list[str] = []
    if ticket["status"] == "Retired":
        errors.append(f"Ticket `{ticket_id}` is `Retired` and cannot be executed.")

    if ticket.get("approved_by_human") is not True:
        errors.append(
            f"Ticket `{ticket_id}` lacks human approval (`approved_by_human` is {ticket.get('approved_by_human')!r})."
        )

    for dep_id in ticket.get("depends_on", []):
        dep_ticket = tickets_by_id[dep_id]
        if dep_ticket.get("status") != "Verified":
            errors.append(
                f"Dependency `{dep_id}` ({dep_ticket.get('routine')}) has status `{dep_ticket.get('status')}`, "
                "must be `Verified` before proceeding."
            )

    return not errors, errors


def approve_ticket(board: dict[str, Any], ticket_id: str, *, notes: str | None = None) -> dict[str, Any]:
    """Mark ``ticket_id`` as human-approved and advance unstarted columns to ``Approved``."""
    tickets_by_id = {t["id"]: t for t in board.get("tickets", []) if isinstance(t, dict) and "id" in t}
    ticket = tickets_by_id.get(ticket_id)
    if ticket is None:
        raise KeyError(f"Ticket `{ticket_id}` not found on board.")
    if ticket.get("status") == "Retired":
        raise ValueError(f"Cannot approve Retired ticket `{ticket_id}`.")

    ticket["approved_by_human"] = True
    if ticket["status"] in ("Backlog", "Needs User Review"):
        ticket["status"] = "Approved"
    if notes is not None:
        ticket["notes"] = notes
    return ticket


def move_ticket(
    board: dict[str, Any],
    ticket_id: str,
    target_status: str,
    *,
    assigned_agent: str | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    """Transition ``ticket_id`` cleanly across MME columns while enforcing the approval gate."""
    if target_status not in BOARD_COLUMNS:
        raise ValueError(f"Invalid target status `{target_status}`. Must be one of {BOARD_COLUMNS}.")
    if assigned_agent is not None and assigned_agent not in AGENT_ROLES:
        raise ValueError(f"Invalid agent role `{assigned_agent}`. Must be one of {AGENT_ROLES}.")

    tickets_by_id = {t["id"]: t for t in board.get("tickets", []) if isinstance(t, dict) and "id" in t}
    ticket = tickets_by_id.get(ticket_id)
    if ticket is None:
        raise KeyError(f"Ticket `{ticket_id}` not found on board.")

    if target_status == "In Progress" and ticket.get("type") in ("port", "test", "optimize", "structure", "verify"):
        ok, gate_errors = check_ticket_approved(board, ticket_id)
        if not ok:
            raise PermissionError("; ".join(gate_errors))

    ticket["status"] = target_status
    if assigned_agent is not None:
        ticket["assigned_agent"] = assigned_agent
    if notes is not None:
        ticket["notes"] = notes
    return ticket


def _save_board(board: dict[str, Any], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(board, indent=2) + "\n", encoding="utf-8")


def _ticket_identity(ticket: dict[str, Any]) -> str:
    rid = str(ticket.get("routine_id", "")).strip()
    if rid:
        return rid
    return f"{ticket.get('type', '')}::{ticket.get('routine', '')}"


def _next_ticket_number(tickets: list[dict[str, Any]]) -> int:
    highest = 0
    for ticket in tickets:
        tid = str(ticket.get("id", ""))
        if tid.startswith("T-") and tid[2:].isdigit():
            highest = max(highest, int(tid[2:]))
    return highest + 1


def merge_boards(existing: dict[str, Any], generated: dict[str, Any]) -> dict[str, Any]:
    """Merge newly generated routines into an existing board while preserving ticket state and approvals."""
    if existing.get("project") != generated.get("project"):
        raise ValueError(
            f"Cannot merge boards for different projects: existing=`{existing.get('project')}` "
            f"vs generated=`{generated.get('project')}`."
        )

    merged_tickets: list[dict[str, Any]] = [dict(t) for t in existing.get("tickets", [])]
    by_identity: dict[str, dict[str, Any]] = {_ticket_identity(t): t for t in merged_tickets}
    gen_id_to_final_id: dict[str, str] = {}
    next_num = _next_ticket_number(merged_tickets)

    for g_ticket in generated.get("tickets", []):
        ident = _ticket_identity(g_ticket)
        if ident in by_identity:
            kept = by_identity[ident]
            gen_id_to_final_id[g_ticket["id"]] = kept["id"]
            # Preserve status, approvals, agent, and notes; update source location metadata if shifted.
            kept["source_lines"] = g_ticket.get("source_lines", kept.get("source_lines", ""))
            if "file" in g_ticket:
                kept["file"] = g_ticket["file"]
        else:
            new_ticket = dict(g_ticket)
            new_id = f"T-{next_num:02d}"
            next_num += 1
            gen_id_to_final_id[g_ticket["id"]] = new_id
            new_ticket["id"] = new_id
            merged_tickets.append(new_ticket)
            by_identity[ident] = new_ticket

    # Remap depends_on references for newly added tickets and extend test/verify dependencies cleanly.
    existing_ids = {t["id"] for t in existing.get("tickets", [])}
    all_port_ids = [t["id"] for t in merged_tickets if t.get("type") == "port"]
    for ticket in merged_tickets:
        if ticket["id"] not in existing_ids:
            ticket["depends_on"] = [gen_id_to_final_id.get(dep, dep) for dep in ticket.get("depends_on", [])]
        elif ticket.get("type") in ("test", "verify"):
            combined = list(dict.fromkeys([*ticket.get("depends_on", []), *all_port_ids]))
            if ticket.get("type") == "verify":
                test_ids = [t["id"] for t in merged_tickets if t.get("type") == "test" and t["id"] != ticket["id"]]
                combined = list(dict.fromkeys([*combined, *test_ids]))
            ticket["depends_on"] = combined

    return {
        "schema_version": existing.get("schema_version", "1.0"),
        "project": existing["project"],
        "connector_path": generated.get("connector_path", existing.get("connector_path", "")),
        "columns": list(BOARD_COLUMNS),
        "tickets": merged_tickets,
    }


def prepare_board_output(
    out_path: Path,
    generated: dict[str, Any],
    *,
    merge: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Guard against accidentally overwriting existing pending/different-project boards."""
    if not out_path.exists():
        return generated

    existing = _load_json(out_path, "Existing board")
    existing_project = existing.get("project", "<unknown>")
    new_project = generated["project"]

    if existing_project != new_project:
        if not force:
            raise FileExistsError(
                f"Refusing to overwrite `{out_path}` belonging to project `{existing_project}` "
                f"while generating `{new_project}`. Keep each project in its own `work/<project>/board.json` "
                "(or pass `--force` to replace intentionally)."
            )
        return generated

    if merge:
        return merge_boards(existing, generated)

    if not force:
        tickets = existing.get("tickets", [])
        pending = sum(1 for t in tickets if isinstance(t, dict) and t.get("status") in PENDING_STATUSES)
        verified = sum(1 for t in tickets if isinstance(t, dict) and t.get("status") == "Verified")
        raise FileExistsError(
            f"Refusing to overwrite existing board `{out_path}` for `{new_project}` "
            f"({pending} pending, {verified} Verified ticket(s)). "
            "Pass `--merge` to preserve existing approvals/statuses and append new routines, "
            "or `--force` to overwrite."
        )

    return generated


def find_pending_boards(work_root: Path, *, exclude_path: Path | None = None) -> list[dict[str, Any]]:
    """Return summary records for sibling ``work/*/board.json`` files that still have pending tickets."""
    if not work_root.is_dir():
        return []

    excluded = exclude_path.resolve() if exclude_path is not None else None
    results: list[dict[str, Any]] = []
    for board_file in sorted(work_root.glob("*/board.json")):
        if excluded is not None and board_file.resolve() == excluded:
            continue
        try:
            data = json.loads(board_file.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        tickets = data.get("tickets")
        if not isinstance(data, dict) or not isinstance(tickets, list):
            continue

        pending = [t for t in tickets if isinstance(t, dict) and t.get("status") in PENDING_STATUSES]
        if pending:
            results.append(
                {
                    "project": str(data.get("project") or board_file.parent.name),
                    "board_path": board_file.as_posix(),
                    "pending_count": len(pending),
                    "in_progress_count": sum(1 for t in pending if t.get("status") == "In Progress"),
                    "needs_review_count": sum(1 for t in pending if t.get("status") == "Needs User Review"),
                }
            )
    return results


def wait_for_ticket_approval(
    board_path: Path,
    ticket_id: str,
    *,
    timeout_seconds: float = 300.0,
    poll_interval: float = 0.5,
) -> tuple[bool, list[str]]:
    """Poll board_path until ticket_id passes check_ticket_approved or timeout_seconds elapses."""
    deadline = time.monotonic() + timeout_seconds
    last_errors: list[str] = []

    while True:
        try:
            board = _load_json(board_path, "Board")
            ok, errors = check_ticket_approved(board, ticket_id)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            ok, errors = False, [str(exc)]

        if ok:
            return True, []

        last_errors = errors
        if any("not found in board" in err.lower() for err in errors):
            return False, last_errors

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False, last_errors + [
                f"Timed out after {timeout_seconds:g}s waiting for `{ticket_id}` human approval."
            ]
        time.sleep(min(poll_interval, remaining))


def _resolve_generate_out_path(connector_path: Path, explicit_out: Path | None) -> Path:
    if explicit_out is not None:
        return explicit_out
    if not connector_path.is_file():
        raise FileNotFoundError(f"Connector file not found: {connector_path}")
    connector = yaml.safe_load(connector_path.read_text(encoding="utf-8"))
    project = connector.get("project", {}) if isinstance(connector, dict) else {}
    project_name = str(project.get("name", "")).strip() or "project"
    return Path("work") / project_name / "board.json"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mme_board.py",
        description="Manage AMOHC local MME Kanban boards (board.json) and enforce human approval gates.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="Generate initial board.json from connector, dep_graph, and knowledge.")
    gen.add_argument("--connector", type=Path, required=True, help="Path to connector.yaml")
    gen.add_argument("--dep-graph", type=Path, required=True, help="Path to dep_graph.json (from map_deps.py)")
    gen.add_argument("--knowledge", type=Path, required=True, help="Path to knowledge.json")
    gen.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output path for board.json (defaults to work/<project.name>/board.json)",
    )
    gen.add_argument(
        "--work-root",
        type=Path,
        default=None,
        help="Root directory containing project work folders to scan for pending sibling boards.",
    )
    mode_group = gen.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--merge",
        action="store_true",
        help="Preserve existing ticket statuses/approvals and append new routines.",
    )
    mode_group.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing board.json even if it contains pending or Verified tickets.",
    )

    pending_cmd = sub.add_parser("list-pending", help="List all projects under work_root with unfinished tickets.")
    pending_cmd.add_argument("--work-root", type=Path, default=Path("work"), help="Work root directory (default: work)")

    val = sub.add_parser("validate", help="Validate board.json schema and dependency integrity.")
    val.add_argument("--board", type=Path, default=Path("board.json"), help="Path to board.json")

    gate = sub.add_parser("check-approved", help="Verify ticket has human approval and Verified dependencies.")
    gate.add_argument("ticket_id", help="Ticket ID (e.g., T-01)")
    gate.add_argument("--board", type=Path, default=Path("board.json"), help="Path to board.json")

    wait_cmd = sub.add_parser("wait-approved", help="Poll board.json until a ticket is human-approved or timeout expires.")
    wait_cmd.add_argument("ticket_id", help="Ticket ID (e.g., T-01)")
    wait_cmd.add_argument("--board", type=Path, default=Path("board.json"), help="Path to board.json")
    wait_cmd.add_argument("--timeout", type=float, default=300.0, help="Max seconds to wait (default: 300)")
    wait_cmd.add_argument("--poll-interval", type=float, default=0.5, help="Polling interval in seconds (default: 0.5)")

    app = sub.add_parser("approve", help="Record human engineer approval for a ticket.")
    app.add_argument("ticket_id", help="Ticket ID (e.g., T-01)")
    app.add_argument("--board", type=Path, default=Path("board.json"), help="Path to board.json")
    app.add_argument("--notes", default=None, help="Optional approval notes")

    mv = sub.add_parser("move", help="Move a ticket to a new Kanban column.")
    mv.add_argument("ticket_id", help="Ticket ID (e.g., T-01)")
    mv.add_argument("--status", required=True, choices=BOARD_COLUMNS, help="Target Kanban column")
    mv.add_argument("--board", type=Path, default=Path("board.json"), help="Path to board.json")
    mv.add_argument("--agent", default=None, choices=AGENT_ROLES, help="Optional updated assigned_agent")
    mv.add_argument("--notes", default=None, help="Optional transition notes")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "generate":
            board = generate_board(args.connector, args.dep_graph, args.knowledge)
            out_path = _resolve_generate_out_path(args.connector, args.out)
            final_board = prepare_board_output(out_path, board, merge=args.merge, force=args.force)
            errors = validate_board(final_board)
            if errors:
                print("FAIL: Generated board failed validation:")
                for err in errors:
                    print(f"  - {err}")
                return 1
            _save_board(final_board, out_path)

            work_root = args.work_root
            if work_root is None and out_path.parent.name == final_board["project"]:
                work_root = out_path.parent.parent
            if work_root is not None:
                for sibling in find_pending_boards(work_root, exclude_path=out_path):
                    print(
                        f"WARNING: Project `{sibling['project']}` still has {sibling['pending_count']} pending "
                        f"ticket(s) ({sibling['in_progress_count']} In Progress, "
                        f"{sibling['needs_review_count']} Needs User Review) at {sibling['board_path']}."
                    )

            print(
                f"PASS: Generated board for `{final_board['project']}` "
                f"with {len(final_board['tickets'])} ticket(s) -> {out_path}"
            )
            return 0

        if args.command == "list-pending":
            pending_boards = find_pending_boards(args.work_root)
            if not pending_boards:
                print(f"No pending tickets found under {args.work_root}.")
                return 0
            for item in pending_boards:
                print(
                    f"PENDING: `{item['project']}` has {item['pending_count']} pending ticket(s) "
                    f"({item['in_progress_count']} In Progress, {item['needs_review_count']} Needs User Review) "
                    f"-> {item['board_path']}"
                )
            return 0

        if args.command == "wait-approved":
            if args.timeout < 0 or args.poll_interval <= 0:
                print("FAIL: --timeout must be >= 0 and --poll-interval must be > 0.", file=sys.stderr)
                return 1
            ok, errors = wait_for_ticket_approval(
                args.board,
                args.ticket_id,
                timeout_seconds=args.timeout,
                poll_interval=args.poll_interval,
            )
            if not ok:
                print(f"FAIL: Gate blocked `{args.ticket_id}`:")
                for err in errors:
                    print(f"  - {err}")
                return 1
            latest_board = _load_json(args.board, "Board")
            ticket = next(t for t in latest_board["tickets"] if t["id"] == args.ticket_id)
            print(
                f"PASS: `{args.ticket_id}` ({ticket['routine']}) is human-approved "
                f"with {len(ticket['depends_on'])} Verified dependency(ies)."
            )
            return 0

        board = _load_json(args.board, "Board")
        if args.command == "validate":
            errors = validate_board(board)
            if errors:
                print(f"FAIL: Board validation failed ({len(errors)} issue(s)):")
                for err in errors:
                    print(f"  - {err}")
                return 1
            print(f"PASS: Board `{board['project']}` is valid ({len(board['tickets'])} ticket(s)).")
            return 0

        if args.command == "check-approved":
            ok, errors = check_ticket_approved(board, args.ticket_id)
            if not ok:
                print(f"FAIL: Gate blocked `{args.ticket_id}`:")
                for err in errors:
                    print(f"  - {err}")
                return 1
            ticket = next(t for t in board["tickets"] if t["id"] == args.ticket_id)
            print(
                f"PASS: `{args.ticket_id}` ({ticket['routine']}) is human-approved "
                f"with {len(ticket['depends_on'])} Verified dependency(ies)."
            )
            return 0

        if args.command == "approve":
            ticket = approve_ticket(board, args.ticket_id, notes=args.notes)
            _save_board(board, args.board)
            print(f"PASS: Approved `{ticket['id']}` (status={ticket['status']}).")
            return 0

        if args.command == "move":
            ticket = move_ticket(board, args.ticket_id, args.status, assigned_agent=args.agent, notes=args.notes)
            _save_board(board, args.board)
            print(f"PASS: Moved `{ticket['id']}` -> `{ticket['status']}` (agent={ticket['assigned_agent']}).")
            return 0
    except (OSError, ValueError, KeyError, PermissionError, json.JSONDecodeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
