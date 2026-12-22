"""Lightweight 100% local MME Kanban web server bound strictly to localhost (127.0.0.1)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import mimetypes
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.mme_board import (  # noqa: E402
    BOARD_COLUMNS,
    _next_ticket_number,
    _save_board,
    approve_ticket,
    check_ticket_approved,
    find_pending_boards,
    validate_board,
)

UI_DIR = Path(__file__).resolve().parent / "mme_ui"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def _ensure_loopback_host(host: str) -> str:
    cleaned = host.strip().lower()
    if cleaned not in LOOPBACK_HOSTS:
        raise ValueError(
            f"Refusing to bind to non-localhost host `{host}`. "
            "MME keeps lab code 100% local and only binds to 127.0.0.1 / localhost / ::1."
        )
    return host.strip()


def _resolve_knowledge_path(project_dir: Path) -> Path | None:
    for candidate in (
        project_dir / "knowledge.json",
        project_dir / "knowledge" / "knowledge.json",
    ):
        if candidate.is_file():
            return candidate
    return None


def _discover_project_boards(work_dir: Path) -> dict[str, Path]:
    """Discover project ``board.json`` files from a project folder or multi-project work root."""
    if not work_dir.exists():
        raise FileNotFoundError(f"Work path not found: {work_dir}")
    if work_dir.is_file() and work_dir.name == "board.json":
        data = json.loads(work_dir.read_text(encoding="utf-8"))
        name = str(data.get("project") or work_dir.parent.name)
        return {name: work_dir}

    direct_board = work_dir / "board.json"
    if direct_board.is_file():
        data = json.loads(direct_board.read_text(encoding="utf-8"))
        name = str(data.get("project") or work_dir.name)
        return {name: direct_board}

    boards: dict[str, Path] = {}
    for board_file in sorted(work_dir.glob("*/board.json")):
        try:
            data = json.loads(board_file.read_text(encoding="utf-8"))
            name = str(data.get("project") or board_file.parent.name)
            boards[name] = board_file
        except (OSError, json.JSONDecodeError):
            continue
    if not boards:
        raise FileNotFoundError(
            f"No board.json found in {work_dir} or {work_dir}/*/board.json. "
            "Generate one first with: python tools/mme_board.py generate ..."
        )
    return boards


class MMEWorkspaceState:
    """Thread-safe JSON persistence coordinator for the local MME server."""

    def __init__(self, work_dir: Path) -> None:
        self.work_dir = work_dir.resolve()
        self.lock = threading.Lock()
        self._boards = _discover_project_boards(self.work_dir)

    def _select_board_path(self, project_name: str | None = None) -> tuple[str, Path]:
        self._boards = _discover_project_boards(self.work_dir)
        if project_name and project_name in self._boards:
            return project_name, self._boards[project_name]
        first_name = next(iter(self._boards))
        return first_name, self._boards[first_name]

    @staticmethod
    def _read_json_optional(path: Path | None, default: Any) -> Any:
        if path is None or not path.is_file():
            return default
        return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def _annotate_tickets(board: dict[str, Any]) -> dict[str, Any]:
        enriched_board = dict(board)
        enriched_tickets: list[dict[str, Any]] = []
        for ticket in board.get("tickets", []):
            copy_t = dict(ticket)
            ok, gate_errors = check_ticket_approved(board, copy_t["id"])
            copy_t["gate_ready"] = ok
            copy_t["gate_errors"] = gate_errors
            enriched_tickets.append(copy_t)
        enriched_board["tickets"] = enriched_tickets
        return enriched_board

    def get_state(self, project_name: str | None = None) -> dict[str, Any]:
        with self.lock:
            active_name, board_path = self._select_board_path(project_name)
            board = json.loads(board_path.read_text(encoding="utf-8"))
            project_dir = board_path.parent
            knowledge_path = _resolve_knowledge_path(project_dir)
            knowledge = self._read_json_optional(
                knowledge_path,
                {"project": active_name, "legacy_language": "", "routines": []},
            )
            tool_requests = self._read_json_optional(project_dir / "tool_requests.json", [])
            benchmark_report = self._read_json_optional(project_dir / "benchmark_report.json", None)

            if project_dir != self.work_dir:
                work_root = self.work_dir
            elif project_dir.parent.name == "work":
                work_root = project_dir.parent
            else:
                work_root = None
            pending_siblings = find_pending_boards(work_root, exclude_path=board_path) if work_root else []

            return {
                "project": board.get("project", active_name),
                "projects": sorted(self._boards.keys()),
                "pending_projects": pending_siblings,
                "board_path": board_path.as_posix(),
                "knowledge_path": knowledge_path.as_posix() if knowledge_path else None,
                "columns": list(BOARD_COLUMNS),
                "board": self._annotate_tickets(board),
                "knowledge": knowledge,
                "tool_requests": tool_requests,
                "benchmark_report": benchmark_report,
            }

    def approve(self, ticket_id: str, *, project_name: str | None = None, notes: str | None = None) -> dict[str, Any]:
        with self.lock:
            _, board_path = self._select_board_path(project_name)
            board = json.loads(board_path.read_text(encoding="utf-8"))
            ticket = approve_ticket(board, ticket_id, notes=notes)
            errors = validate_board(board)
            if errors:
                raise ValueError("; ".join(errors))
            _save_board(board, board_path)
            ok, gate_errors = check_ticket_approved(board, ticket_id)
            return {"ticket": ticket, "gate_ready": ok, "gate_errors": gate_errors, "board": self._annotate_tickets(board)}

    def reject(
        self,
        ticket_id: str,
        *,
        status: str = "Needs User Review",
        project_name: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        if status not in ("Backlog", "Needs User Review", "Retired"):
            raise ValueError("Reject/return status must be `Backlog`, `Needs User Review`, or `Retired`.")
        with self.lock:
            _, board_path = self._select_board_path(project_name)
            board = json.loads(board_path.read_text(encoding="utf-8"))
            tickets_by_id = {t["id"]: t for t in board.get("tickets", [])}
            if ticket_id not in tickets_by_id:
                raise KeyError(f"Ticket `{ticket_id}` not found on board.")
            ticket = tickets_by_id[ticket_id]
            ticket["approved_by_human"] = False
            ticket["status"] = status
            if notes is not None:
                ticket["notes"] = notes
            errors = validate_board(board)
            if errors:
                raise ValueError("; ".join(errors))
            _save_board(board, board_path)
            return {"ticket": ticket, "board": self._annotate_tickets(board)}

    def update_notes(self, ticket_id: str, notes: str, *, project_name: str | None = None) -> dict[str, Any]:
        with self.lock:
            _, board_path = self._select_board_path(project_name)
            board = json.loads(board_path.read_text(encoding="utf-8"))
            tickets_by_id = {t["id"]: t for t in board.get("tickets", [])}
            if ticket_id not in tickets_by_id:
                raise KeyError(f"Ticket `{ticket_id}` not found on board.")
            tickets_by_id[ticket_id]["notes"] = notes
            _save_board(board, board_path)
            return {"ticket": tickets_by_id[ticket_id], "board": self._annotate_tickets(board)}

    def answer_knowledge_question(
        self,
        routine_id: str,
        *,
        question_index: int | None = None,
        answer: str | None = None,
        human_confirmed: bool | None = None,
        project_name: str | None = None,
    ) -> dict[str, Any]:
        with self.lock:
            _, board_path = self._select_board_path(project_name)
            project_dir = board_path.parent
            knowledge_path = _resolve_knowledge_path(project_dir)
            if knowledge_path is None:
                raise FileNotFoundError(f"knowledge.json not found in {project_dir}")
            knowledge = json.loads(knowledge_path.read_text(encoding="utf-8"))

            target = None
            for entry in knowledge.get("routines", []):
                if entry.get("routine_id") == routine_id or (
                    f"{entry.get('file', '')}::{entry.get('routine_id', '')}" == routine_id
                ):
                    target = entry
                    break
            if target is None:
                raise KeyError(f"Routine `{routine_id}` not found in knowledge.json.")

            questions = target.setdefault("open_questions", [])
            if question_index is not None:
                if question_index < 0 or question_index >= len(questions):
                    raise IndexError(f"open_questions index {question_index} out of range.")
                clean_answer = (answer or "").strip()
                if not clean_answer:
                    raise ValueError("Answer must not be empty.")
                current = questions[question_index]
                if isinstance(current, str):
                    questions[question_index] = {"question": current, "answer": clean_answer, "answered": True}
                elif isinstance(current, dict):
                    current["answer"] = clean_answer
                    current["answered"] = True

            if human_confirmed is not None:
                target["human_confirmed"] = bool(human_confirmed)

            knowledge_path.write_text(json.dumps(knowledge, indent=2) + "\n", encoding="utf-8")

            # Advance matching Backlog/extractor ticket to Needs User Review/porter once confirmed & answered.
            all_answered = all(isinstance(q, dict) and q.get("answered") is True for q in questions)
            if target.get("human_confirmed") is True and all_answered:
                board = json.loads(board_path.read_text(encoding="utf-8"))
                changed = False
                for ticket in board.get("tickets", []):
                    if (
                        ticket.get("status") == "Backlog"
                        and ticket.get("assigned_agent") == "extractor"
                        and (
                            ticket.get("routine_id") in (routine_id, target.get("routine_id"))
                            or ticket.get("routine") in (routine_id, target.get("routine_id"))
                        )
                    ):
                        ticket["status"] = "Needs User Review"
                        ticket["assigned_agent"] = "porter"
                        ticket["notes"] = "Knowledge confirmed; ready for human approval."
                        changed = True
                if changed:
                    _save_board(board, board_path)

            return {"routine": target, "knowledge": knowledge}

    def request_missing_tool(
        self,
        tool_name: str,
        purpose: str,
        *,
        scope: str = "reusable_auto_pr",
        project_name: str | None = None,
    ) -> dict[str, Any]:
        clean_name = tool_name.strip()
        clean_purpose = purpose.strip()
        if not clean_name or not clean_purpose:
            raise ValueError("Both `tool_name` and `purpose` are required.")
        if scope not in ("reusable_auto_pr", "lab_local"):
            raise ValueError("`scope` must be `reusable_auto_pr` or `lab_local`.")

        with self.lock:
            _, board_path = self._select_board_path(project_name)
            project_dir = board_path.parent
            board = json.loads(board_path.read_text(encoding="utf-8"))
            next_num = _next_ticket_number(board.get("tickets", []))
            tid = f"T-{next_num:02d}"
            pr_hint = "create-tool auto-PR (reusable)" if scope == "reusable_auto_pr" else "lab-local adapter helper"

            ticket = {
                "id": tid,
                "title": f"Create missing tool: {clean_name} ({pr_hint})",
                "type": "tool_request",
                "status": "Approved",
                "routine": clean_name,
                "routine_id": f"tool::{clean_name}",
                "file": "",
                "source_lines": "N/A",
                "assigned_agent": "manager",
                "depends_on": [],
                "approved_by_human": True,
                "notes": f"[{scope}] {clean_purpose}",
            }
            board.setdefault("tickets", []).append(ticket)
            errors = validate_board(board)
            if errors:
                raise ValueError("; ".join(errors))
            _save_board(board, board_path)

            req_path = project_dir / "tool_requests.json"
            existing_reqs = self._read_json_optional(req_path, [])
            record = {
                "ticket_id": tid,
                "tool_name": clean_name,
                "scope": scope,
                "purpose": clean_purpose,
                "approved_by_human": True,
                "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            }
            existing_reqs.append(record)
            req_path.write_text(json.dumps(existing_reqs, indent=2) + "\n", encoding="utf-8")
            return {"ticket": ticket, "request": record, "board": self._annotate_tickets(board)}


def make_handler(state: MMEWorkspaceState) -> type[BaseHTTPRequestHandler]:
    """Create a request handler bound to ``state`` serving local UI assets and JSON endpoints."""

    class MMEHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_static(self, rel_path: str) -> None:
            ui_root = UI_DIR.resolve()
            candidate = (ui_root / rel_path.lstrip("/")).resolve()
            try:
                candidate.relative_to(ui_root)
            except ValueError:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden path"})
                return
            if not candidate.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Asset not found"})
                return
            ctype, _ = mimetypes.guess_type(str(candidate))
            body = candidate.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON request body must be an object.")
            return data

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/":
                self._send_static("index.html")
                return
            if parsed.path in ("/styles.css", "/app.js"):
                self._send_static(parsed.path.lstrip("/"))
                return
            if parsed.path == "/api/health":
                self._send_json(HTTPStatus.OK, {"status": "ok", "local_only": True})
                return
            if parsed.path == "/api/state":
                qs = parse_qs(parsed.query)
                project = qs.get("project", [None])[0]
                try:
                    self._send_json(HTTPStatus.OK, state.get_state(project))
                except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {parsed.path}"})

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            try:
                body = self._read_json_body()
                project = body.get("project")
                if parsed.path == "/api/tickets/approve":
                    res = state.approve(str(body["ticket_id"]), project_name=project, notes=body.get("notes"))
                    self._send_json(HTTPStatus.OK, res)
                    return
                if parsed.path == "/api/tickets/reject":
                    res = state.reject(
                        str(body["ticket_id"]),
                        status=str(body.get("status", "Needs User Review")),
                        project_name=project,
                        notes=body.get("notes"),
                    )
                    self._send_json(HTTPStatus.OK, res)
                    return
                if parsed.path == "/api/tickets/notes":
                    res = state.update_notes(str(body["ticket_id"]), str(body.get("notes", "")), project_name=project)
                    self._send_json(HTTPStatus.OK, res)
                    return
                if parsed.path == "/api/knowledge/answer":
                    q_idx = body.get("question_index")
                    res = state.answer_knowledge_question(
                        str(body["routine_id"]),
                        question_index=int(q_idx) if q_idx is not None else None,
                        answer=body.get("answer"),
                        human_confirmed=body.get("human_confirmed"),
                        project_name=project,
                    )
                    self._send_json(HTTPStatus.OK, res)
                    return
                if parsed.path == "/api/tool-requests":
                    res = state.request_missing_tool(
                        str(body.get("tool_name", "")),
                        str(body.get("purpose", "")),
                        scope=str(body.get("scope", "reusable_auto_pr")),
                        project_name=project,
                    )
                    self._send_json(HTTPStatus.OK, res)
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown route: {parsed.path}"})
            except (KeyError, FileNotFoundError) as exc:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
            except (ValueError, IndexError, json.JSONDecodeError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    return MMEHandler


def create_server(work_dir: Path, *, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    """Instantiate a localhost-only ``ThreadingHTTPServer`` serving the MME UI and API."""
    safe_host = _ensure_loopback_host(host)
    state = MMEWorkspaceState(work_dir)
    return ThreadingHTTPServer((safe_host, int(port)), make_handler(state))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mme_server.py",
        description="Launch AMOHC's 100% local MME Kanban web UI on http://127.0.0.1:<port>.",
    )
    parser.add_argument("work_dir", type=Path, help="Project work directory containing board.json (or parent work/ dir).")
    parser.add_argument("--host", default=DEFAULT_HOST, help="Loopback bind host (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Port number (default: {DEFAULT_PORT}; 0 picks free port).")
    parser.add_argument("--open", action="store_true", help="Open the local Kanban board in the default browser.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        server = create_server(args.work_dir, host=args.host, port=args.port)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    bound_host, bound_port = server.server_address[:2]
    url = f"http://{bound_host}:{bound_port}"
    print(f"AMOHC MME Kanban server running locally at {url} (Ctrl+C to stop)")
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping AMOHC MME server.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
