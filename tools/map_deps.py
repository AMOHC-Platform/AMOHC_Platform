"""Static dependency mapper for legacy Fortran, C, C++, and CUDA codebases.

Scans source files strictly read-only, extracts modules/routines with exact
line ranges, maps dependency edges (#include, use, call), and computes a
bottom-up conversion order (leaf routines first).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict, deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

FORTRAN_EXTENSIONS = {".f", ".f90", ".f95", ".f03", ".for"}
C_EXTENSIONS = {".c", ".h"}
CPP_EXTENSIONS = {".cpp", ".cc", ".cxx", ".hpp", ".hh"}
CUDA_EXTENSIONS = {".cu", ".cuh"}
SUPPORTED_EXTENSIONS = FORTRAN_EXTENSIONS | C_EXTENSIONS | CPP_EXTENSIONS | CUDA_EXTENSIONS
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "build", "dist"}

C_CONTROL_KEYWORDS = {
    "if",
    "else",
    "for",
    "while",
    "switch",
    "case",
    "return",
    "sizeof",
    "typeof",
    "catch",
    "do",
}

FORTRAN_UNIT_START_RE = re.compile(
    r"^\s*(?:(?:pure|elemental|recursive|impure|module)\s+)*"
    r"(?:(?:integer|real|double\s+precision|complex|logical|character|type\s*\([^)]*\))\s*(?:\([^)]*\))?\s+)?"
    r"(module|program|subroutine|function)\s+([A-Za-z_][A-Za-z0-9_]*)\b",
    re.IGNORECASE,
)
FORTRAN_END_RE = re.compile(
    r"^\s*end(?:\s+(module|program|subroutine|function))?(?:\s+([A-Za-z_][A-Za-z0-9_]*))?\s*$",
    re.IGNORECASE,
)
FORTRAN_USE_RE = re.compile(
    r"^\s*use(?:\s*,\s*(?:non_)?intrinsic)?(?:\s*::\s*|\s+)([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)
FORTRAN_CALL_RE = re.compile(r"\bcall\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.IGNORECASE)
INCLUDE_LOCAL_RE = re.compile(r'^\s*#\s*include\s*"([^"]+)"')
C_FUNC_SIG_RE = re.compile(
    r"^\s*(?:[A-Za-z_][A-Za-z0-9_*\s]*\s+\*?\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:\{|$)"
)
C_CALL_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")


@dataclass
class RoutineInfo:
    """Metadata and outgoing dependencies for one routine, module, or program."""

    name: str
    kind: str  # module | program | subroutine | function
    file: str
    line_start: int
    line_end: int
    uses: list[str] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)


@dataclass
class FileInfo:
    """Parsed summary of a single source file."""

    path: str
    language: str
    line_count: int
    includes: list[str] = field(default_factory=list)
    uses: list[str] = field(default_factory=list)
    routines: list[RoutineInfo] = field(default_factory=list)


def _detect_language(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in FORTRAN_EXTENSIONS:
        return "fortran"
    if ext in C_EXTENSIONS:
        return "c"
    if ext in CPP_EXTENSIONS:
        return "cpp"
    if ext in CUDA_EXTENSIONS:
        return "cuda"
    return "unknown"


def _strip_fortran_comment(line: str, fixed_form: bool) -> str:
    if fixed_form and line and line[0] in ("c", "C", "*", "!"):
        return ""
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "!" and not in_single and not in_double:
            return line[:idx]
    return line


def _strip_c_comments_preserve_lines(text: str) -> list[str]:
    """Replace C/C++ comments with spaces while preserving line numbers."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_block = False
    in_line = False
    in_str = False
    in_char = False

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""

        if in_block:
            if ch == "*" and nxt == "/":
                in_block = False
                out.extend((" ", " "))
                i += 2
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
        elif in_line:
            if ch == "\n":
                in_line = False
                out.append("\n")
            else:
                out.append(" ")
            i += 1
        elif in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
            else:
                if ch == '"':
                    in_str = False
                i += 1
        elif in_char:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
            else:
                if ch == "'":
                    in_char = False
                i += 1
        else:
            if ch == "/" and nxt == "*":
                in_block = True
                out.extend((" ", " "))
                i += 2
            elif ch == "/" and nxt == "/":
                in_line = True
                out.extend((" ", " "))
                i += 2
            else:
                if ch == '"':
                    in_str = True
                elif ch == "'":
                    in_char = True
                out.append(ch)
                i += 1

    return "".join(out).splitlines()


def _append_unique(target: list[str], value: str) -> None:
    if value not in target:
        target.append(value)


def _parse_fortran_file(path: Path, rel_path: str) -> FileInfo:
    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    fixed_form = path.suffix.lower() in {".f", ".for"}
    info = FileInfo(path=rel_path, language="fortran", line_count=len(raw_lines))

    stack: list[RoutineInfo] = []

    for lineno, raw_line in enumerate(raw_lines, start=1):
        inc_match = INCLUDE_LOCAL_RE.match(raw_line)
        if inc_match:
            _append_unique(info.includes, inc_match.group(1))

        clean = _strip_fortran_comment(raw_line, fixed_form).strip()
        if not clean:
            continue

        # Skip Fortran `module procedure foo` declarations inside interfaces.
        if re.match(r"^\s*module\s+procedure\b", clean, re.IGNORECASE):
            continue

        use_match = FORTRAN_USE_RE.match(clean)
        if use_match:
            mod_name = use_match.group(1).lower()
            _append_unique(info.uses, mod_name)
            for active in stack:
                _append_unique(active.uses, mod_name)
            continue

        start_match = FORTRAN_UNIT_START_RE.match(clean)
        if start_match:
            kind = start_match.group(1).lower()
            name = start_match.group(2).lower()
            unit = RoutineInfo(
                name=name,
                kind=kind,
                file=rel_path,
                line_start=lineno,
                line_end=lineno,
            )
            stack.append(unit)
            continue

        end_match = FORTRAN_END_RE.match(clean)
        if end_match and stack:
            end_kind = end_match.group(1).lower() if end_match.group(1) else None
            if end_kind is None or stack[-1].kind == end_kind:
                finished = stack.pop()
                finished.line_end = lineno
                info.routines.append(finished)
                continue

        for call_match in FORTRAN_CALL_RE.finditer(clean):
            callee = call_match.group(1).lower()
            if stack:
                _append_unique(stack[-1].calls, callee)

    while stack:
        unclosed = stack.pop()
        unclosed.line_end = len(raw_lines)
        info.routines.append(unclosed)

    info.routines.sort(key=lambda r: r.line_start)
    return info


def _parse_c_like_file(path: Path, rel_path: str, language: str) -> FileInfo:
    raw_text = path.read_text(encoding="utf-8", errors="replace")
    raw_lines = raw_text.splitlines()
    clean_lines = _strip_c_comments_preserve_lines(raw_text)
    info = FileInfo(path=rel_path, language=language, line_count=len(raw_lines))

    for raw_line in raw_lines:
        inc_match = INCLUDE_LOCAL_RE.match(raw_line)
        if inc_match:
            _append_unique(info.includes, inc_match.group(1))

    brace_depth = 0
    active_fn: RoutineInfo | None = None
    active_calls_raw: list[str] = []
    pending_sig: tuple[str, int] | None = None

    for lineno, line in enumerate(clean_lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            brace_depth += line.count("{") - line.count("}")
            if active_fn is not None and brace_depth <= 0:
                active_fn.line_end = lineno
                active_fn.calls = active_calls_raw
                info.routines.append(active_fn)
                active_fn = None
                active_calls_raw = []
                brace_depth = 0
            continue

        if brace_depth == 0 and active_fn is None:
            sig_match = C_FUNC_SIG_RE.match(stripped)
            if sig_match:
                fn_name = sig_match.group(1)
                if fn_name not in C_CONTROL_KEYWORDS and not stripped.endswith(";"):
                    if "{" in line:
                        active_fn = RoutineInfo(
                            name=fn_name,
                            kind="program" if fn_name == "main" else "function",
                            file=rel_path,
                            line_start=lineno,
                            line_end=lineno,
                        )
                        active_calls_raw = []
                        brace_depth = line.count("{") - line.count("}")
                        if brace_depth <= 0:
                            active_fn.line_end = lineno
                            info.routines.append(active_fn)
                            active_fn = None
                            brace_depth = 0
                        continue
                    pending_sig = (fn_name, lineno)
                    continue

            if pending_sig is not None:
                if "{" in line:
                    fn_name, start_ln = pending_sig
                    pending_sig = None
                    active_fn = RoutineInfo(
                        name=fn_name,
                        kind="program" if fn_name == "main" else "function",
                        file=rel_path,
                        line_start=start_ln,
                        line_end=lineno,
                    )
                    active_calls_raw = []
                    brace_depth = line.count("{") - line.count("}")
                    if brace_depth <= 0:
                        active_fn.line_end = lineno
                        info.routines.append(active_fn)
                        active_fn = None
                        brace_depth = 0
                    continue
                if ";" in line:
                    pending_sig = None
                continue

        if active_fn is not None:
            for call_match in C_CALL_RE.finditer(line):
                callee = call_match.group(1)
                if callee not in C_CONTROL_KEYWORDS and callee != active_fn.name:
                    _append_unique(active_calls_raw, callee)

            brace_depth += line.count("{") - line.count("}")
            if brace_depth <= 0:
                active_fn.line_end = lineno
                active_fn.calls = active_calls_raw
                info.routines.append(active_fn)
                active_fn = None
                active_calls_raw = []
                brace_depth = 0

    return info


def _collect_source_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target] if target.suffix.lower() in SUPPORTED_EXTENSIONS else []

    files: list[Path] = []
    for item in sorted(target.rglob("*")):
        if any(part in SKIP_DIRS for part in item.parts):
            continue
        if item.is_file() and item.suffix.lower() in SUPPORTED_EXTENSIONS:
            files.append(item)
    return files


def _compute_bottom_up_order(
    routines: list[RoutineInfo],
    edges: list[dict[str, str]],
) -> list[str]:
    """Order routines leaf-first (callees/dependencies before callers)."""
    nodes = [f"{r.file}::{r.name}" for r in routines]
    node_set = set(nodes)
    dependents: dict[str, list[str]] = defaultdict(list)
    in_degree: dict[str, int] = {node: 0 for node in nodes}

    for edge in edges:
        src = edge["from"]
        dst = edge["to"]
        if src in node_set and dst in node_set and src != dst:
            if src not in dependents[dst]:
                dependents[dst].append(src)
                in_degree[src] += 1

    queue = deque(sorted(node for node, deg in in_degree.items() if deg == 0))
    order: list[str] = []

    while queue:
        current = queue.popleft()
        order.append(current)
        for parent in sorted(dependents[current]):
            in_degree[parent] -= 1
            if in_degree[parent] == 0:
                queue.append(parent)

    # Append any cyclic nodes deterministically so every routine appears once.
    for node in nodes:
        if node not in order:
            order.append(node)
    return order


def map_dependencies(target_path: Path) -> dict[str, Any]:
    """Scan a legacy file or directory read-only and return the dependency graph dict."""
    if not target_path.exists():
        raise FileNotFoundError(f"Target path not found: {target_path}")

    base_root = target_path.parent if target_path.is_file() else target_path
    source_files = _collect_source_files(target_path)
    if not source_files:
        raise ValueError(f"No supported Fortran/C/C++/CUDA files found in: {target_path}")

    parsed_files: list[FileInfo] = []
    for src in source_files:
        rel_path = src.relative_to(base_root).as_posix()
        lang = _detect_language(src)
        if lang == "fortran":
            parsed_files.append(_parse_fortran_file(src, rel_path))
        else:
            parsed_files.append(_parse_c_like_file(src, rel_path, lang))

    all_routines = [routine for f in parsed_files for routine in f.routines]
    by_name: dict[str, list[str]] = defaultdict(list)
    for routine in all_routines:
        by_name[routine.name].append(f"{routine.file}::{routine.name}")

    edges: list[dict[str, str]] = []
    seen_edges: set[tuple[str, str, str]] = set()

    for routine in all_routines:
        src_id = f"{routine.file}::{routine.name}"
        for mod in routine.uses:
            for dst_id in by_name.get(mod, []):
                key = (src_id, dst_id, "use")
                if key not in seen_edges:
                    seen_edges.add(key)
                    edges.append({"from": src_id, "to": dst_id, "type": "use"})
        for callee in routine.calls:
            for dst_id in by_name.get(callee, []):
                key = (src_id, dst_id, "call")
                if key not in seen_edges:
                    seen_edges.add(key)
                    edges.append({"from": src_id, "to": dst_id, "type": "call"})

    file_edges: list[dict[str, str]] = []
    seen_file_edges: set[tuple[str, str, str]] = set()
    file_names = {Path(f.path).name: f.path for f in parsed_files}
    module_owner = {
        r.name: f.path
        for f in parsed_files
        for r in f.routines
        if r.kind == "module"
    }

    for f in parsed_files:
        for inc in f.includes:
            inc_name = Path(inc).name
            if inc_name in file_names and file_names[inc_name] != f.path:
                key = (f.path, file_names[inc_name], "include")
                if key not in seen_file_edges:
                    seen_file_edges.add(key)
                    file_edges.append({"from": f.path, "to": file_names[inc_name], "type": "include"})
        for mod in f.uses:
            if mod in module_owner and module_owner[mod] != f.path:
                key = (f.path, module_owner[mod], "use")
                if key not in seen_file_edges:
                    seen_file_edges.add(key)
                    file_edges.append({"from": f.path, "to": module_owner[mod], "type": "use"})

    port_order = _compute_bottom_up_order(all_routines, edges)
    leaf_routines = [
        f"{r.file}::{r.name}"
        for r in all_routines
        if not any(e["from"] == f"{r.file}::{r.name}" for e in edges)
    ]

    return {
        "target": target_path.as_posix(),
        "summary": {
            "file_count": len(parsed_files),
            "routine_count": len(all_routines),
            "edge_count": len(edges),
            "leaf_count": len(leaf_routines),
        },
        "files": [asdict(f) for f in parsed_files],
        "edges": edges,
        "file_edges": file_edges,
        "leaf_routines": leaf_routines,
        "port_order": port_order,
    }


def render_markdown(graph: dict[str, Any]) -> str:
    """Format a dependency graph dictionary into a beginner-friendly Markdown + Mermaid summary."""
    summary = graph["summary"]
    lines = [
        f"# Dependency Map: `{graph['target']}`",
        "",
        f"- **Files:** {summary['file_count']} | **Routines/Modules:** {summary['routine_count']} "
        f"| **Routine Edges:** {summary['edge_count']} | **Leaf Routines:** {summary['leaf_count']}",
        "",
        "## Routines & Line Ranges",
        "",
        "| File | Language | Kind | Name | Lines | Uses / Calls |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for file_entry in graph["files"]:
        lang = file_entry["language"]
        if not file_entry["routines"]:
            includes = ", ".join(file_entry["includes"]) or "-"
            lines.append(f"| `{file_entry['path']}` | `{lang}` | `file` | `-` | `L1-L{file_entry['line_count']}` | includes: {includes} |")
            continue
        for r in file_entry["routines"]:
            deps = r["uses"] + r["calls"]
            dep_str = ", ".join(f"`{d}`" for d in deps) if deps else "-"
            lines.append(
                f"| `{r['file']}` | `{lang}` | `{r['kind']}` | `{r['name']}` "
                f"| `L{r['line_start']}-L{r['line_end']}` | {dep_str} |"
            )

    lines.extend(["", "## Suggested Bottom-Up Port Order (Leaf Routines First)", ""])
    for idx, node in enumerate(graph["port_order"], start=1):
        tag = " *(leaf)*" if node in graph["leaf_routines"] else ""
        lines.append(f"{idx}. `{node}`{tag}")

    if graph["edges"]:
        lines.extend(["", "## Dependency Graph (Mermaid)", "", "```mermaid", "flowchart TD"])
        id_map: dict[str, str] = {}
        for idx, edge in enumerate(graph["edges"]):
            for endpoint in (edge["from"], edge["to"]):
                if endpoint not in id_map:
                    id_map[endpoint] = f"N{len(id_map) + 1}"
            src_id = id_map[edge["from"]]
            dst_id = id_map[edge["to"]]
            lines.append(f'    {src_id}["{edge["from"]}"] -->|{edge["type"]}| {dst_id}["{edge["to"]}"]')
        lines.append("```")

    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="map_deps.py",
        description="Scan legacy Fortran/C/C++ files read-only and build a dependency graph.",
    )
    parser.add_argument("target", help="Path to legacy source directory or file")
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format printed to stdout (default: markdown)",
    )
    parser.add_argument("--json-out", default=None, help="Optional path to write dep_graph.json")
    parser.add_argument("--md-out", default=None, help="Optional path to write Markdown summary")
    args = parser.parse_args(argv)

    try:
        graph = map_dependencies(Path(args.target))
    except (FileNotFoundError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    if args.json_out:
        out_json = Path(args.json_out)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(graph, indent=2) + "\n", encoding="utf-8")

    md_text = render_markdown(graph)
    if args.md_out:
        out_md = Path(args.md_out)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(md_text, encoding="utf-8")

    if args.format == "json":
        print(json.dumps(graph, indent=2))
    else:
        print(md_text, end="")

    return 0


if __name__ == "__main__":
    sys.exit(main())
