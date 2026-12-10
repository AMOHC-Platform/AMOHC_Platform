"""Fixed-form (F77) and free-form (F90+) Fortran preprocessor with INCLUDE expansion."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional


Dialect = Literal["fixed_f77", "free_f90", "include"]


@dataclass
class LogicalLine:
    line_no: int
    text: str
    label: Optional[str] = None
    is_omp: bool = False
    source_file: str = ""


_INCLUDE_RE = re.compile(r"^\s*INCLUDE\s+['\"]([^'\"]+)['\"]\s*$", re.IGNORECASE)


def detect_dialect(path: str | Path, text: Optional[str] = None) -> Dialect:
    """Detect whether a Fortran file uses fixed-form (F77) or free-form (F90+)."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in {".inc", ".h"}:
        return "include"
    if ext in {".f90", ".f95", ".f03", ".f08"}:
        return "free_f90"
    if ext in {".f", ".f77", ".for", ".ftn"}:
        if text:
            lines = text.splitlines()
            free_hits = sum(
                1
                for ln in lines[:40]
                if ln.lstrip().startswith("!") and not ln.lstrip().upper().startswith("!$")
                or ln.rstrip().endswith("&")
                or "::" in ln
            )
            fixed_hits = sum(
                1
                for ln in lines[:40]
                if (len(ln) > 0 and ln[0] in ("C", "c", "*"))
                or (len(ln) >= 6 and ln[:5].strip().isdigit() is False and ln[5] not in (" ", "\t", "0") and ln[:5] == "     ")
            )
            if free_hits > fixed_hits + 2 and fixed_hits == 0:
                return "free_f90"
        return "fixed_f77"
    return "free_f90"


def _strip_inline_comment(line: str) -> str:
    """Strip inline `!` comments outside single/double-quoted Fortran string literals."""
    in_single = False
    in_double = False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "'" and not in_double:
            if in_single and i + 1 < len(line) and line[i + 1] == "'":
                i += 2
                continue
            in_single = not in_single
        elif ch == '"' and not in_single:
            if in_double and i + 1 < len(line) and line[i + 1] == '"':
                i += 2
                continue
            in_double = not in_double
        elif ch == "!" and not in_single and not in_double:
            return line[:i]
        i += 1
    return line


def _split_semicolons(text: str) -> list[str]:
    """Split `;`-separated statements outside string literals."""
    parts: list[str] = []
    cur: list[str] = []
    in_single = False
    in_double = False
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ";" and not in_single and not in_double:
            seg = "".join(cur).strip()
            if seg:
                parts.append(seg)
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def _expand_tabs_fixed(raw_line: str) -> str:
    """Expand initial tab in legacy fixed-form lines using common gfortran/DEC rules."""
    if "\t" not in raw_line:
        return raw_line
    # Common tab format: <tab> + digit (continuation) or <tab> + statement (col 7)
    idx = raw_line.find("\t")
    if idx <= 5:
        before = raw_line[:idx]
        after = raw_line[idx + 1 :]
        if after and after[0].isdigit() and after[0] != "0":
            return before.ljust(5) + after[0] + after[1:]
        return before.ljust(6) + after
    return raw_line.replace("\t", " ")


def _preprocess_fixed(text: str, source_file: str) -> list[LogicalLine]:
    result: list[LogicalLine] = []
    cur_text = ""
    cur_line = 0
    cur_label: Optional[str] = None

    def flush() -> None:
        nonlocal cur_text, cur_line, cur_label
        cleaned = cur_text.strip()
        if cleaned:
            for seg in _split_semicolons(cleaned):
                result.append(
                    LogicalLine(
                        line_no=cur_line,
                        text=seg,
                        label=cur_label,
                        is_omp=False,
                        source_file=source_file,
                    )
                )
        cur_text = ""
        cur_line = 0
        cur_label = None

    for idx, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.lstrip()
        if not stripped:
            continue
        upper_stripped = stripped.upper()
        if upper_stripped.startswith("!$OMP") or upper_stripped.startswith("C$OMP") or upper_stripped.startswith("*$OMP"):
            flush()
            result.append(
                LogicalLine(
                    line_no=idx,
                    text="!$OMP" + stripped[5:].strip(),
                    label=None,
                    is_omp=True,
                    source_file=source_file,
                )
            )
            continue

        if raw[0] in ("C", "c", "*", "!"):
            continue

        expanded = _expand_tabs_fixed(raw)
        # Fixed form columns 1-72 (ignore col 73+ sequence numbers if clearly padding,
        # but be forgiving up to line length when lines exceed 72 in modernized F77).
        col1_5 = expanded[:5].strip() if len(expanded) >= 5 else expanded.strip()
        col6 = expanded[5] if len(expanded) >= 6 else " "
        code_part = _strip_inline_comment(expanded[6:] if len(expanded) > 6 else "")

        if col6 not in (" ", "\t", "0") and cur_text:
            cur_text = cur_text.rstrip() + " " + code_part.strip()
            continue

        flush()
        if code_part.strip() or col1_5:
            cur_line = idx
            cur_label = col1_5 if col1_5.isdigit() else None
            cur_text = code_part.strip()

    flush()
    return result


def _preprocess_free(text: str, source_file: str) -> list[LogicalLine]:
    result: list[LogicalLine] = []
    cur_text = ""
    cur_line = 0
    continuing = False

    def flush() -> None:
        nonlocal cur_text, cur_line, continuing
        cleaned = cur_text.strip()
        if cleaned:
            for seg in _split_semicolons(cleaned):
                lbl: Optional[str] = None
                stmt = seg
                m = re.match(r"^(\d+)\s+(.+)$", seg)
                if m:
                    lbl = m.group(1)
                    stmt = m.group(2).strip()
                result.append(
                    LogicalLine(
                        line_no=cur_line,
                        text=stmt,
                        label=lbl,
                        is_omp=False,
                        source_file=source_file,
                    )
                )
        cur_text = ""
        cur_line = 0
        continuing = False

    for idx, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.upper().startswith("!$OMP"):
            flush()
            result.append(
                LogicalLine(
                    line_no=idx,
                    text=stripped,
                    label=None,
                    is_omp=True,
                    source_file=source_file,
                )
            )
            continue

        code = _strip_inline_comment(raw).strip()
        if not code:
            continue

        if continuing and code.startswith("&"):
            code = code[1:].strip()

        has_trailing_amp = False
        if code.endswith("&"):
            has_trailing_amp = True
            code = code[:-1].rstrip()

        if continuing:
            cur_text = cur_text.rstrip() + " " + code
        else:
            flush()
            cur_line = idx
            cur_text = code

        continuing = has_trailing_amp
        if not continuing:
            flush()

    flush()
    return result


def preprocess_source(
    text: str,
    source_path: str | Path,
    dialect: Optional[Dialect] = None,
    include_dirs: Optional[list[Path]] = None,
    _seen_includes: Optional[set[Path]] = None,
) -> tuple[Dialect, list[LogicalLine], list[str]]:
    """Preprocess Fortran source into LogicalLines and resolve INCLUDE files."""
    src_path = Path(source_path)
    effective_dialect = dialect or detect_dialect(src_path, text)
    if effective_dialect == "include":
        # Inspect content to pick fixed vs free
        effective_dialect = "free_f90" if any(ln.lstrip().startswith("!") or "::" in ln for ln in text.splitlines()[:20]) else "fixed_f77"

    raw_lines = (
        _preprocess_fixed(text, str(src_path))
        if effective_dialect == "fixed_f77"
        else _preprocess_free(text, str(src_path))
    )

    seen = _seen_includes if _seen_includes is not None else set()
    search_dirs = [src_path.parent] + (include_dirs or [])
    expanded: list[LogicalLine] = []
    includes_found: list[str] = []

    for ln in raw_lines:
        m = _INCLUDE_RE.match(ln.text)
        if m:
            inc_name = m.group(1)
            includes_found.append(inc_name)
            inc_file: Optional[Path] = None
            for d in search_dirs:
                candidate = (d / inc_name).resolve()
                if candidate.exists() and candidate.is_file():
                    inc_file = candidate
                    break
            if inc_file is not None and inc_file not in seen:
                inc_text = inc_file.read_text(encoding="utf-8", errors="replace")
                _, inc_lines, sub_incs = preprocess_source(
                    inc_text,
                    inc_file,
                    dialect=effective_dialect,
                    include_dirs=search_dirs,
                    _seen_includes=seen | {inc_file},
                )
                expanded.extend(inc_lines)
                includes_found.extend(sub_incs)
            continue
        expanded.append(ln)

    return effective_dialect, expanded, list(dict.fromkeys(includes_found))
