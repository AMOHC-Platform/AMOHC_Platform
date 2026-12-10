"""Deep Fortran 77/90 parser producing structured UnitIR with symbols, loops, and AST body."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

from f2jax.analyzer.preprocess import Dialect, LogicalLine, preprocess_source
from f2jax.models import LoopInfo, UnitIR, VarSymbol


FORTRAN_INTRINSICS = {
    "ABS", "DABS", "IABS", "CABS",
    "SQRT", "DSQRT", "CSQRT",
    "EXP", "DEXP", "CEXP",
    "LOG", "ALOG", "DLOG", "LOG10", "DLOG10",
    "SIN", "DSIN", "COS", "DCOS", "TAN", "DTAN",
    "ASIN", "DACOS", "ACOS", "ATAN", "DATAN", "ATAN2", "DATAN2",
    "SINH", "COSH", "TANH",
    "MAX", "AMAX1", "DMAX1", "MAX0", "MIN", "AMIN1", "DMIN1", "MIN0",
    "MOD", "AMOD", "DMOD", "MODULO",
    "SIGN", "DSIGN", "ISIGN",
    "INT", "IFIX", "IDINT", "NINT", "IDNINT", "FLOOR", "CEILING",
    "REAL", "FLOAT", "SNGL", "DBLE", "CMPLX", "DCMPLX", "CONJG", "AIMAG",
    "DOT_PRODUCT", "MATMUL", "SUM", "PRODUCT", "MAXVAL", "MINVAL",
    "ALL", "ANY", "COUNT", "TRANSPOSE", "RESHAPE", "MERGE", "PACK", "UNPACK",
    "SIZE", "SHAPE", "LBOUND", "UBOUND", "ALLOCATED", "PRESENT",
    "HUGE", "TINY", "EPSILON",
}

_UNIT_START_RE = re.compile(
    r"^(?:(?:RECURSIVE|PURE|ELEMENTAL)\s+)*"
    r"(SUBROUTINE|PROGRAM|MODULE)\s+([A-Za-z_]\w*)(?:\s*\(([^)]*)\))?",
    re.IGNORECASE,
)
_FUNC_START_RE = re.compile(
    r"^(?:(?:INTEGER|REAL(?:\s*\*\s*\d+|\s*\([^)]+\))?|DOUBLE\s+PRECISION|LOGICAL|COMPLEX|CHARACTER(?:\s*\*?\s*\d+|\([^)]+\))?|PURE|RECURSIVE|ELEMENTAL)\s+)*"
    r"FUNCTION\s+([A-Za-z_]\w*)\s*\(([^)]*)\)(?:\s*RESULT\s*\(([^)]+)\))?",
    re.IGNORECASE,
)
_END_UNIT_RE = re.compile(
    r"^END(?:\s+(SUBROUTINE|FUNCTION|PROGRAM|MODULE)(?:\s+[A-Za-z_]\w*)?)?$",
    re.IGNORECASE,
)
_TYPE_DECL_RE = re.compile(
    r"^(DOUBLE\s+PRECISION|DOUBLE\s+COMPLEX|INTEGER|REAL|LOGICAL|COMPLEX|CHARACTER)"
    r"(?:\s*\*\s*(\d+)|\s*\(\s*(?:KIND\s*=\s*)?(\d+)\s*\))?"
    r"(?:\s*,([^:]+))?\s*(?:::\s*)?(.+)$",
    re.IGNORECASE,
)
_IMPLICIT_RE = re.compile(r"^IMPLICIT\s+(.+)$", re.IGNORECASE)
_COMMON_RE = re.compile(r"^COMMON\s*(?:/\s*([A-Za-z_]\w*)\s*/)?\s*(.+)$", re.IGNORECASE)
_PARAMETER_RE = re.compile(r"^PARAMETER\s*\((.+)\)$", re.IGNORECASE)
_DATA_RE = re.compile(r"^DATA\s+(.+?)\s*/\s*(.+?)\s*/\s*$", re.IGNORECASE)
_SAVE_RE = re.compile(r"^SAVE(?:\s+(.+))?$", re.IGNORECASE)
_DIMENSION_RE = re.compile(r"^DIMENSION\s+(.+)$", re.IGNORECASE)
_USE_RE = re.compile(r"^USE\s+([A-Za-z_]\w*)", re.IGNORECASE)
_DO_LABEL_RE = re.compile(
    r"^DO\s+(\d+)\s+([A-Za-z_]\w*)\s*=\s*(.+)$",
    re.IGNORECASE,
)
_DO_VAR_RE = re.compile(
    r"^DO(?:\s+CONCURRENT)?\s*\(?\s*([A-Za-z_]\w*)\s*=\s*(.+?)\s*\)?$",
    re.IGNORECASE,
)
_DO_WHILE_RE = re.compile(r"^DO\s+WHILE\s*\((.+)\)$", re.IGNORECASE)


def split_top_level_commas(expr: str) -> list[str]:
    """Split a string on commas not enclosed inside parentheses or quotes."""
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    in_sq = False
    in_dq = False
    for ch in expr:
        if ch == "'" and not in_dq:
            in_sq = not in_sq
        elif ch == '"' and not in_sq:
            in_dq = not in_dq
        elif not in_sq and not in_dq:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                part = "".join(cur).strip()
                if part:
                    parts.append(part)
                cur = []
                continue
        cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_type_spec(type_kw: str, star_or_kind: Optional[str]) -> tuple[str, int]:
    kw = re.sub(r"\s+", "_", type_kw.strip().lower())
    if kw == "double_precision":
        return "double_precision", 64
    if kw == "double_complex":
        return "complex", 128
    if star_or_kind and star_or_kind.isdigit():
        k = int(star_or_kind)
        if k <= 16:
            return kw, k * 8
        return kw, k
    if kw == "complex":
        return "complex", 64
    return kw, 32


def _parse_dim_entry(dim_str: str) -> tuple[str, str]:
    """Return (lower_bound, size_or_ub) for a Fortran dimension spec."""
    d = dim_str.strip()
    if ":" in d:
        lb, ub = d.split(":", 1)
        lb_s = lb.strip() or "1"
        ub_s = ub.strip() or "*"
        if ub_s == "*":
            return lb_s, "*"
        if lb_s == "1":
            return "1", ub_s
        return lb_s, f"(({ub_s}) - ({lb_s}) + 1)"
    return "1", d


def _parse_declarator(item: str) -> tuple[str, list[str], list[str], Optional[str]]:
    """Parse `NAME(D1, D2) = INIT` or `NAME = INIT`."""
    init_val: Optional[str] = None
    head = item.strip()
    # Split top-level `=`
    depth = 0
    for idx, ch in enumerate(head):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "=" and depth == 0:
            init_val = head[idx + 1 :].strip()
            head = head[:idx].strip()
            break

    m = re.match(r"^([A-Za-z_]\w*)\s*\((.+)\)$", head)
    if m:
        name = m.group(1).upper()
        raw_dims = split_top_level_commas(m.group(2))
        lbs: list[str] = []
        dims: list[str] = []
        for rd in raw_dims:
            lb, sz = _parse_dim_entry(rd)
            lbs.append(lb)
            dims.append(sz)
        return name, dims, lbs, init_val
    return head.upper(), [], [], init_val


def _default_implicit_map() -> dict[str, tuple[str, int]]:
    mapping: dict[str, tuple[str, int]] = {}
    for code in range(ord("A"), ord("Z") + 1):
        ch = chr(code)
        if ch in {"I", "J", "K", "L", "M", "N"}:
            mapping[ch] = ("integer", 32)
        else:
            mapping[ch] = ("real", 32)
    return mapping


def _apply_implicit_rule(mapping: dict[str, tuple[str, int]], clause: str) -> Optional[bool]:
    """Update implicit letter map. Returns False if IMPLICIT NONE."""
    c = clause.strip()
    if c.upper() == "NONE":
        return False
    m = re.match(
        r"^(DOUBLE\s+PRECISION|INTEGER|REAL(?:\s*\*\s*\d+|\s*\(\s*\d+\s*\))?|LOGICAL|COMPLEX)\s*\(([^)]+)\)$",
        c,
        re.IGNORECASE,
    )
    if not m:
        return True
    raw_t = m.group(1)
    letters = m.group(2)
    star = re.search(r"(\d+)", raw_t)
    base_kw = re.sub(r"[\*\(\)\d]", "", raw_t).strip()
    ftype, kbits = _parse_type_spec(base_kw, star.group(1) if star else None)
    for part in letters.split(","):
        p = part.strip().upper()
        if "-" in p:
            a, b = [x.strip() for x in p.split("-", 1)]
            for code in range(ord(a[0]), ord(b[0]) + 1):
                mapping[chr(code)] = (ftype, kbits)
        elif p:
            mapping[p[0]] = (ftype, kbits)
    return True


def _extract_identifiers(expr: str) -> list[str]:
    cleaned = re.sub(r"'[^']*'|\"[^\"]*\"", " ", expr)
    cleaned = re.sub(r"\.[A-Za-z]+\.", " ", cleaned)
    # Strip scientific notation exponent letters like 1.0D0, 1.0E-5
    cleaned = re.sub(r"\b\d+(?:\.\d*)?[DEde][+-]?\d+\b", " ", cleaned)
    return [tok.upper() for tok in re.findall(r"\b[A-Za-z_]\w*\b", cleaned)]


def _split_if_then(text: str) -> Optional[tuple[str, str]]:
    """Split `IF (cond) tail` cleanly by matching parentheses."""
    m = re.match(r"^IF\s*\(", text, re.IGNORECASE)
    if not m:
        return None
    start = m.end() - 1
    depth = 0
    in_sq = False
    in_dq = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if ch == "'" and not in_dq:
            in_sq = not in_sq
        elif ch == '"' and not in_sq:
            in_dq = not in_dq
        elif not in_sq and not in_dq:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    cond = text[start + 1 : idx].strip()
                    tail = text[idx + 1 :].strip()
                    return cond, tail
    return None


def _split_assignment(text: str) -> Optional[tuple[str, str]]:
    """Split `lhs = rhs` outside parentheses and quotes (avoiding ==, /=, <=, >=)."""
    depth = 0
    in_sq = False
    in_dq = False
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "'" and not in_dq:
            in_sq = not in_sq
        elif ch == '"' and not in_sq:
            in_dq = not in_dq
        elif not in_sq and not in_dq:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "=" and depth == 0:
                prev_ch = text[i - 1] if i > 0 else ""
                next_ch = text[i + 1] if i + 1 < len(text) else ""
                if prev_ch not in {"<", ">", "/", "=", "!"} and next_ch != "=":
                    lhs = text[:i].strip()
                    rhs = text[i + 1 :].strip()
                    if lhs and rhs:
                        return lhs, rhs
        i += 1
    return None


def _parse_lhs_target(lhs: str) -> tuple[str, list[str]]:
    m = re.match(r"^([A-Za-z_]\w*)\s*\((.+)\)$", lhs.strip())
    if m:
        return m.group(1).upper(), split_top_level_commas(m.group(2))
    return lhs.strip().upper(), []


class _UnitBuilder:
    def __init__(
        self,
        name: str,
        kind: str,
        module_name: Optional[str],
        file_path: str,
        dialect: Dialect,
        start_line: int,
        args: list[str],
        return_var: Optional[str],
        includes: list[str],
    ) -> None:
        self.name = name
        self.kind = kind
        self.module_name = module_name
        self.file_path = file_path
        self.dialect = dialect
        self.start_line = start_line
        self.end_line = start_line
        self.args = [a.upper() for a in args if a.strip()]
        self.return_var = return_var.upper() if return_var else None
        self.includes = includes
        self.lines: list[LogicalLine] = []
        self.implicit_enabled = True
        self.implicit_map = _default_implicit_map()
        self.symbols: dict[str, VarSymbol] = {}
        self.common_blocks: dict[str, list[str]] = {}
        self.save_vars: list[str] = []
        self.uses: list[str] = []
        self.calls: list[str] = []
        self.loops: list[LoopInfo] = []
        self.intrinsics: set[str] = set()
        self.has_goto = False
        self.has_equivalence = False
        self.has_io = False
        self.has_openmp = False
        self.has_double_precision = False
        self.has_early_exit = False
        self.warnings: list[str] = []
        self.body_statements: list[dict[str, Any]] = []

    def ensure_symbol(self, name: str) -> VarSymbol:
        u = name.upper()
        if u not in self.symbols:
            ftype, kbits = self.implicit_map.get(u[0], ("real", 32))
            self.symbols[u] = VarSymbol(
                name=u,
                fortran_type=ftype,
                kind_bits=kbits,
                intent="inout" if u in self.args else "local",
                is_implicit=True,
            )
            if ftype == "double_precision" or kbits >= 64:
                self.has_double_precision = True
        return self.symbols[u]

    def build(self, raw_lines: list[str]) -> UnitIR:
        self._parse_declarations_and_body()
        stem = Path(self.file_path).stem
        prefix = self.module_name or stem
        unit_id = f"{prefix}::{self.name}"
        raw_src = "\n".join(
            raw_lines[max(0, self.start_line - 1) : min(len(raw_lines), self.end_line)]
        )
        # Detect C-preprocessor flags, derived types, and external HPC library usage
        pp_flags = sorted(
            flag
            for flag in (
                {
                    m.group(1).upper()
                    for m in re.finditer(
                        r"^\s*#(?:ifdef|ifndef|elif)\s+([A-Za-z_]\w*)",
                        raw_src,
                        flags=re.MULTILINE,
                    )
                }
                | {
                    m.group(1).upper()
                    for m in re.finditer(r"defined\s*\(\s*([A-Za-z_]\w*)\s*\)", raw_src)
                }
            )
            if flag != "DEFINED"
        )
        derived_types = sorted(
            {
                m.group(1).upper()
                for m in re.finditer(r"\bTYPE\s*\(\s*([A-Za-z_]\w*)\s*\)", raw_src, flags=re.IGNORECASE)
            }
        )
        ext_libs: list[str] = []
        upper_src = raw_src.upper()
        if "MPI_" in upper_src or "MPI" in self.uses:
            ext_libs.append("MPI")
        if "DFFTW_" in upper_src or "FFTW3" in upper_src:
            ext_libs.append("FFTW3")
        if any(k in upper_src for k in ("DGBTRF", "DGBTRS", "DGETRF", "DGETRI", "DGEMV", "DGBMV")):
            ext_libs.append("BLAS/LAPACK")
        if self.has_openmp or "!$OMP" in upper_src:
            ext_libs.append("OpenMP")
        if "HDF5" in upper_src or "H5F" in upper_src or "H5D" in upper_src:
            ext_libs.append("HDF5")
        if any(k in upper_src for k in ("PERFON", "PAPI", "LIKWID")):
            ext_libs.append("Profiling(PAPI/LIKWID)")

        return UnitIR(
            unit_id=unit_id,
            name=self.name,
            kind=self.kind,  # type: ignore[arg-type]
            module_name=self.module_name,
            file_path=self.file_path,
            dialect=self.dialect,
            start_line=self.start_line,
            end_line=self.end_line,
            raw_source=raw_src,
            args=self.args,
            return_var=self.return_var,
            symbols=self.symbols,
            common_blocks=self.common_blocks,
            save_vars=list(dict.fromkeys(self.save_vars)),
            includes=self.includes,
            uses=list(dict.fromkeys(self.uses)),
            calls=list(dict.fromkeys(self.calls)),
            loops=self.loops,
            intrinsics_used=sorted(self.intrinsics),
            preprocessor_flags=pp_flags,
            external_libs=ext_libs,
            derived_types_used=derived_types,
            has_goto=self.has_goto,
            has_equivalence=self.has_equivalence,
            has_io=self.has_io,
            has_openmp=self.has_openmp,
            has_double_precision=self.has_double_precision,
            has_early_exit=self.has_early_exit,
            warnings=list(dict.fromkeys(self.warnings)),
            body_statements=self.body_statements,
        )

    def _parse_declarations_and_body(self) -> None:
        # Stack of AST containers: list of (kind, node_dict, target_label_or_None)
        root_stmts: list[dict[str, Any]] = []
        container_stack: list[tuple[str, dict[str, Any], Optional[str]]] = []
        pending_omp: Optional[str] = None
        loop_counter = 0
        lhs_written_vars: set[str] = set()
        rhs_read_vars: set[str] = set()
        in_decl_zone = True

        def current_list() -> list[dict[str, Any]]:
            if not container_stack:
                return root_stmts
            top_kind, top_node, _ = container_stack[-1]
            if top_kind == "if":
                branch = top_node.get("_active_branch", "then")
                return top_node[branch]
            return top_node["body"]

        def close_labeled_loops(lbl: Optional[str]) -> None:
            if not lbl:
                return
            while container_stack and container_stack[-1][2] == lbl:
                _, closed_node, _ = container_stack.pop()
                # Finalize loop info
                self._finalize_loop_node(closed_node)

        for ln in self.lines:
            txt = ln.text.strip()
            if not txt:
                continue

            if ln.is_omp:
                self.has_openmp = True
                upper_omp = txt.upper()
                if "END PARALLEL" in upper_omp:
                    pending_omp = None
                elif "PARALLEL DO" in upper_omp:
                    pending_omp = txt
                current_list().append({"type": "omp", "directive": txt, "line": ln.line_no})
                continue

            upper = txt.upper()
            if upper == "CONTAINS":
                continue

            # Declaration statements (can appear at top or after INCLUDE)
            if in_decl_zone:
                m_imp = _IMPLICIT_RE.match(txt)
                if m_imp:
                    res = _apply_implicit_rule(self.implicit_map, m_imp.group(1))
                    if res is False:
                        self.implicit_enabled = False
                    continue

                m_use = _USE_RE.match(txt)
                if m_use:
                    self.uses.append(m_use.group(1).upper())
                    continue

                m_com = _COMMON_RE.match(txt)
                if m_com:
                    blk = (m_com.group(1) or "BLANK").upper()
                    items = split_top_level_commas(m_com.group(2))
                    blk_vars = self.common_blocks.setdefault(blk, [])
                    for it in items:
                        vname, dims, lbs, _ = _parse_declarator(it)
                        sym = self.ensure_symbol(vname)
                        sym.common_block = blk
                        sym.intent = "common"
                        if dims:
                            sym.is_array = True
                            sym.dims = dims
                            sym.lower_bounds = lbs
                        if vname not in blk_vars:
                            blk_vars.append(vname)
                    continue

                m_param = _PARAMETER_RE.match(txt)
                if m_param:
                    for it in split_top_level_commas(m_param.group(1)):
                        if "=" in it:
                            lhs, rhs = it.split("=", 1)
                            vname = lhs.strip().upper()
                            sym = self.ensure_symbol(vname)
                            sym.intent = "parameter"
                            sym.initial_value = rhs.strip()
                    continue

                m_data = _DATA_RE.match(txt)
                if m_data:
                    vnames = split_top_level_commas(m_data.group(1))
                    vals = split_top_level_commas(m_data.group(2))
                    if len(vnames) == 1:
                        vname = re.sub(r"\(.*\)", "", vnames[0]).strip().upper()
                        sym = self.ensure_symbol(vname)
                        sym.initial_value = ", ".join(vals) if len(vals) > 1 else vals[0]
                    else:
                        for vn, vl in zip(vnames, vals):
                            vname = re.sub(r"\(.*\)", "", vn).strip().upper()
                            sym = self.ensure_symbol(vname)
                            sym.initial_value = vl.strip()
                    continue

                m_save = _SAVE_RE.match(txt)
                if m_save:
                    if m_save.group(1):
                        for it in split_top_level_commas(m_save.group(1)):
                            vn = it.strip("/ ").upper()
                            if vn:
                                self.save_vars.append(vn)
                                sym = self.ensure_symbol(vn)
                                sym.is_save = True
                                if sym.intent == "local":
                                    sym.intent = "save"
                    else:
                        self.warnings.append("Blank SAVE statement: all local variables persist across calls.")
                    continue

                m_dim = _DIMENSION_RE.match(txt)
                if m_dim:
                    for it in split_top_level_commas(m_dim.group(1)):
                        vn, dims, lbs, _ = _parse_declarator(it)
                        sym = self.ensure_symbol(vn)
                        sym.is_array = bool(dims)
                        sym.dims = dims
                        sym.lower_bounds = lbs
                    continue

                if upper.startswith("EQUIVALENCE"):
                    self.has_equivalence = True
                    self.warnings.append(
                        f"Line {ln.line_no}: EQUIVALENCE memory aliasing detected; requires explicit review."
                    )
                    continue

                m_decl = _TYPE_DECL_RE.match(txt)
                if m_decl:
                    ftype, kbits = _parse_type_spec(
                        m_decl.group(1), m_decl.group(2) or m_decl.group(3)
                    )
                    attrs_raw = (m_decl.group(4) or "").upper()
                    decls_raw = m_decl.group(5)
                    intent_attr: Optional[str] = None
                    if "INTENT" in attrs_raw:
                        im = re.search(r"INTENT\s*\(\s*(INOUT|OUT|IN)\s*\)", attrs_raw)
                        if im:
                            intent_attr = im.group(1).lower()
                    is_param = "PARAMETER" in attrs_raw
                    is_save_attr = "SAVE" in attrs_raw
                    dim_attr_dims: list[str] = []
                    dim_attr_lbs: list[str] = []
                    dm = re.search(r"DIMENSION\s*\(([^)]+)\)", attrs_raw)
                    if dm:
                        for rd in split_top_level_commas(dm.group(1)):
                            lb, sz = _parse_dim_entry(rd)
                            dim_attr_lbs.append(lb)
                            dim_attr_dims.append(sz)

                    for item in split_top_level_commas(decls_raw):
                        vn, dims, lbs, init_v = _parse_declarator(item)
                        use_dims = dims or dim_attr_dims
                        use_lbs = lbs or dim_attr_lbs
                        existing = self.symbols.get(vn)
                        sym = VarSymbol(
                            name=vn,
                            fortran_type=ftype,
                            kind_bits=kbits,
                            is_array=bool(use_dims) or (existing.is_array if existing else False),
                            dims=use_dims or (existing.dims if existing else []),
                            lower_bounds=use_lbs or (existing.lower_bounds if existing else []),
                            intent=(
                                "parameter"
                                if is_param
                                else (
                                    intent_attr
                                    or (
                                        existing.intent
                                        if existing and existing.intent in {"common", "save", "parameter"}
                                        else ("inout" if vn in self.args else "local")
                                    )
                                )
                            ),
                            common_block=existing.common_block if existing else None,
                            is_save=is_save_attr or (existing.is_save if existing else False),
                            initial_value=init_v if init_v is not None else (existing.initial_value if existing else None),
                            is_implicit=False,
                        )
                        self.symbols[vn] = sym
                        if is_save_attr and vn not in self.save_vars:
                            self.save_vars.append(vn)
                        if ftype == "double_precision" or (ftype in {"real", "complex"} and kbits >= 64):
                            self.has_double_precision = True
                    continue

            # Executable statements start here
            in_decl_zone = False

            if ln.label:
                current_list().append({"type": "label", "label": ln.label, "line": ln.line_no})

            # Labeled DO loop
            m_dol = _DO_LABEL_RE.match(txt)
            if m_dol:
                lbl_end, var_name, range_expr = m_dol.group(1), m_dol.group(2).upper(), m_dol.group(3)
                parts = split_top_level_commas(range_expr)
                start_e = parts[0] if len(parts) >= 1 else "1"
                end_e = parts[1] if len(parts) >= 2 else "1"
                step_e = parts[2] if len(parts) >= 3 else "1"
                self.ensure_symbol(var_name)
                loop_counter += 1
                loop_id = f"loop_{loop_counter}"
                node = {
                    "type": "do_loop",
                    "loop_id": loop_id,
                    "var": var_name,
                    "start": start_e,
                    "end": end_e,
                    "step": step_e,
                    "kind": "omp_parallel_do" if pending_omp else "do",
                    "is_omp_parallel": bool(pending_omp),
                    "line": ln.line_no,
                    "depth": sum(1 for k, _, _ in container_stack if k == "loop") + 1,
                    "body": [],
                }
                pending_omp = None
                current_list().append(node)
                container_stack.append(("loop", node, lbl_end))
                continue

            # DO WHILE
            m_dow = _DO_WHILE_RE.match(txt)
            if m_dow:
                cond_e = m_dow.group(1).strip()
                loop_counter += 1
                loop_id = f"loop_{loop_counter}"
                node = {
                    "type": "do_while",
                    "loop_id": loop_id,
                    "cond": cond_e,
                    "kind": "do_while",
                    "is_omp_parallel": False,
                    "line": ln.line_no,
                    "depth": sum(1 for k, _, _ in container_stack if k == "loop") + 1,
                    "body": [],
                }
                current_list().append(node)
                container_stack.append(("loop", node, None))
                for tok in _extract_identifiers(cond_e):
                    if tok in FORTRAN_INTRINSICS:
                        self.intrinsics.add(tok)
                    else:
                        rhs_read_vars.add(tok)
                continue

            # Unlabeled F90 DO / DO CONCURRENT
            m_dov = _DO_VAR_RE.match(txt)
            if m_dov:
                var_name, range_expr = m_dov.group(1).upper(), m_dov.group(2)
                parts = split_top_level_commas(range_expr)
                start_e = parts[0] if len(parts) >= 1 else "1"
                end_e = parts[1] if len(parts) >= 2 else "1"
                step_e = parts[2] if len(parts) >= 3 else "1"
                self.ensure_symbol(var_name)
                loop_counter += 1
                loop_id = f"loop_{loop_counter}"
                is_conc = "CONCURRENT" in upper.split("(")[0]
                node = {
                    "type": "do_loop",
                    "loop_id": loop_id,
                    "var": var_name,
                    "start": start_e,
                    "end": end_e,
                    "step": step_e,
                    "kind": "do_concurrent" if is_conc else ("omp_parallel_do" if pending_omp else "do"),
                    "is_omp_parallel": bool(pending_omp) or is_conc,
                    "line": ln.line_no,
                    "depth": sum(1 for k, _, _ in container_stack if k == "loop") + 1,
                    "body": [],
                }
                pending_omp = None
                current_list().append(node)
                container_stack.append(("loop", node, None))
                continue

            if re.match(r"^END\s*DO$", upper):
                for idx in range(len(container_stack) - 1, -1, -1):
                    if container_stack[idx][0] == "loop":
                        _, closed_node, _ = container_stack.pop(idx)
                        self._finalize_loop_node(closed_node)
                        break
                continue

            # IF / ELSE IF / ELSE / END IF
            if re.match(r"^END\s*IF$", upper):
                for idx in range(len(container_stack) - 1, -1, -1):
                    if container_stack[idx][0] == "if":
                        closed = container_stack.pop(idx)[1]
                        closed.pop("_active_branch", None)
                        break
                continue

            if upper == "ELSE":
                for idx in range(len(container_stack) - 1, -1, -1):
                    if container_stack[idx][0] == "if":
                        container_stack[idx][1]["_active_branch"] = "else"
                        break
                continue

            m_elif = re.match(r"^ELSE\s*IF\s*\((.+)\)\s*THEN$", txt, re.IGNORECASE)
            if m_elif:
                cond_e = m_elif.group(1).strip()
                for idx in range(len(container_stack) - 1, -1, -1):
                    if container_stack[idx][0] == "if":
                        if_node = container_stack[idx][1]
                        if_node.pop("_active_branch", None)
                        # Nested elif chain inside `else`
                        elif_node: dict[str, Any] = {
                            "type": "if",
                            "cond": cond_e,
                            "line": ln.line_no,
                            "then": [],
                            "else": [],
                            "_active_branch": "then",
                        }
                        if_node["else"].append(elif_node)
                        container_stack[idx] = ("if", elif_node, None)
                        break
                continue

            if_parts = _split_if_then(txt)
            if if_parts:
                cond_e, tail = if_parts
                for tok in _extract_identifiers(cond_e):
                    if tok in FORTRAN_INTRINSICS:
                        self.intrinsics.add(tok)
                    else:
                        rhs_read_vars.add(tok)
                if tail.upper() == "THEN":
                    node = {
                        "type": "if",
                        "cond": cond_e,
                        "line": ln.line_no,
                        "then": [],
                        "else": [],
                        "_active_branch": "then",
                    }
                    current_list().append(node)
                    container_stack.append(("if", node, None))
                else:
                    # Single-line IF (cond) stmt
                    inner_stmt = self._parse_simple_stmt(
                        tail, ln.line_no, lhs_written_vars, rhs_read_vars
                    )
                    current_list().append(
                        {
                            "type": "if",
                            "cond": cond_e,
                            "line": ln.line_no,
                            "then": [inner_stmt],
                            "else": [],
                        }
                    )
                if ln.label:
                    close_labeled_loops(ln.label)
                continue

            if upper == "CONTINUE":
                current_list().append({"type": "continue", "label": ln.label, "line": ln.line_no})
                close_labeled_loops(ln.label)
                continue

            stmt = self._parse_simple_stmt(txt, ln.line_no, lhs_written_vars, rhs_read_vars)
            current_list().append(stmt)
            if ln.label:
                close_labeled_loops(ln.label)

        # Close any unclosed containers cleanly
        while container_stack:
            kind, node, _ = container_stack.pop()
            if kind == "loop":
                self._finalize_loop_node(node)
            elif kind == "if":
                node.pop("_active_branch", None)

        self.body_statements = root_stmts

        # Refine parameter intents when not explicitly annotated via INTENT(...)
        # Track top-level unconditional whole-variable initialization before first read.
        uncond_init_before_read: set[str] = set()
        seen_read_top: set[str] = set()
        for st in root_stmts:
            stype = st.get("type")
            if stype == "assign" and not st.get("indices"):
                tgt = st["target"].upper()
                for tok in _extract_identifiers(st["rhs"]):
                    if tok not in FORTRAN_INTRINSICS:
                        seen_read_top.add(tok)
                if tgt not in seen_read_top:
                    uncond_init_before_read.add(tgt)
            elif stype == "assign" and st.get("indices"):
                for idx_e in st["indices"]:
                    for tok in _extract_identifiers(idx_e):
                        if tok not in FORTRAN_INTRINSICS:
                            seen_read_top.add(tok)
                for tok in _extract_identifiers(st["rhs"]):
                    if tok not in FORTRAN_INTRINSICS:
                        seen_read_top.add(tok)
            elif stype == "call":
                for a in st.get("args", []):
                    for tok in _extract_identifiers(a):
                        if tok not in FORTRAN_INTRINSICS:
                            seen_read_top.add(tok)
            elif stype in {"do_loop", "do_while", "if"}:
                # Conservatively record reads inside compound blocks
                def mark_reads(sub_stmts: list[dict[str, Any]]) -> None:
                    for sst in sub_stmts:
                        if sst.get("type") == "assign":
                            for tok in _extract_identifiers(sst["rhs"]):
                                seen_read_top.add(tok)
                        elif sst.get("type") in {"do_loop", "do_while"}:
                            mark_reads(sst.get("body", []))
                        elif sst.get("type") == "if":
                            mark_reads(sst.get("then", []))
                            mark_reads(sst.get("else", []))
                if stype == "if":
                    mark_reads(st.get("then", []) + st.get("else", []))
                else:
                    mark_reads(st.get("body", []))

        for arg in self.args:
            sym = self.ensure_symbol(arg)
            if sym.intent == "inout" or sym.is_implicit:
                is_written = arg in lhs_written_vars
                is_read = arg in rhs_read_vars
                if is_written and (not is_read or arg in uncond_init_before_read):
                    sym.intent = "out"
                elif is_written and is_read:
                    sym.intent = "inout"
                elif not is_written:
                    sym.intent = "in"

    def _parse_simple_stmt(
        self,
        txt: str,
        line_no: int,
        lhs_written_vars: set[str],
        rhs_read_vars: set[str],
    ) -> dict[str, Any]:
        upper = txt.upper().strip()

        if upper in {"RETURN", "EXIT", "CYCLE"}:
            if upper == "EXIT":
                self.has_early_exit = True
            return {"type": upper.lower(), "line": line_no}

        if upper.startswith("STOP") or upper.startswith("PAUSE"):
            self.has_early_exit = True
            return {"type": "stop", "text": txt, "line": line_no}

        m_goto = re.match(r"^GO\s*TO\s+(\d+)$", upper)
        if m_goto:
            self.has_goto = True
            self.has_early_exit = True
            return {"type": "goto", "target": m_goto.group(1), "line": line_no}

        m_cgoto = re.match(r"^GO\s*TO\s*\(([^)]+)\)\s*,?\s*(.+)$", txt, re.IGNORECASE)
        if m_cgoto:
            self.has_goto = True
            self.has_early_exit = True
            self.warnings.append(f"Line {line_no}: Computed GOTO detected; will lower to switch/cond.")
            return {
                "type": "computed_goto",
                "targets": [t.strip() for t in m_cgoto.group(1).split(",")],
                "expr": m_cgoto.group(2).strip(),
                "line": line_no,
            }

        m_call = re.match(r"^CALL\s+([A-Za-z_]\w*)(?:\s*\((.*)\))?$", txt, re.IGNORECASE)
        if m_call:
            callee = m_call.group(1).upper()
            self.calls.append(callee)
            raw_args = split_top_level_commas(m_call.group(2) or "")
            for a in raw_args:
                for tok in _extract_identifiers(a):
                    if tok in FORTRAN_INTRINSICS:
                        self.intrinsics.add(tok)
                    else:
                        rhs_read_vars.add(tok)
                        # Conservatively mark bare array/scalar call arguments as potentially mutated
                        if re.fullmatch(r"[A-Za-z_]\w*", a.strip()):
                            lhs_written_vars.add(a.strip().upper())
            return {"type": "call", "callee": callee, "args": raw_args, "line": line_no}

        if re.match(r"^(READ|WRITE|PRINT|OPEN|CLOSE|REWIND|INQUIRE)\b", upper):
            self.has_io = True
            self.warnings.append(f"Line {line_no}: Fortran I/O statement `{txt[:40]}` detected; moved outside @jax.jit boundary.")
            return {"type": "io", "text": txt, "line": line_no}

        assign = _split_assignment(txt)
        if assign:
            lhs, rhs = assign
            target, indices = _parse_lhs_target(lhs)
            self.ensure_symbol(target)
            lhs_written_vars.add(target)
            for idx_expr in indices:
                for tok in _extract_identifiers(idx_expr):
                    if tok in FORTRAN_INTRINSICS:
                        self.intrinsics.add(tok)
                    else:
                        rhs_read_vars.add(tok)
            for tok in _extract_identifiers(rhs):
                if tok in FORTRAN_INTRINSICS:
                    self.intrinsics.add(tok)
                else:
                    rhs_read_vars.add(tok)
                    if tok == target and not indices:
                        # Scalar accumulation like PE = PE + ...
                        pass
            if "D0" in rhs.upper() or "D-" in rhs.upper() or "D+" in rhs.upper():
                self.has_double_precision = True
            return {
                "type": "assign",
                "target": target,
                "indices": indices,
                "rhs": rhs,
                "line": line_no,
            }

        return {"type": "raw", "text": txt, "line": line_no}

    def _finalize_loop_node(self, node: dict[str, Any]) -> None:
        has_call = False
        has_exit = False
        reads: set[str] = set()
        writes: set[str] = set()
        scalar_accum = False

        def walk(stmts: list[dict[str, Any]]) -> None:
            nonlocal has_call, has_exit, scalar_accum
            for st in stmts:
                stype = st.get("type")
                if stype == "call":
                    has_call = True
                elif stype in {"exit", "goto", "stop"}:
                    has_exit = True
                elif stype == "assign":
                    tgt = st["target"]
                    if st.get("indices"):
                        writes.add(tgt)
                    else:
                        rhs_ids = _extract_identifiers(st["rhs"])
                        if tgt in rhs_ids:
                            scalar_accum = True
                    for tok in _extract_identifiers(st["rhs"]):
                        if tok in self.symbols and self.symbols[tok].is_array:
                            reads.add(tok)
                elif stype in {"do_loop", "do_while"}:
                    walk(st.get("body", []))
                elif stype == "if":
                    walk(st.get("then", []))
                    walk(st.get("else", []))

        walk(node.get("body", []))
        self.loops.append(
            LoopInfo(
                loop_id=node["loop_id"],
                var=node.get("var"),
                start=node.get("start"),
                end=node.get("end"),
                step=node.get("step"),
                kind=node.get("kind", "do"),
                line=node.get("line", 0),
                depth=node.get("depth", 1),
                has_call=has_call,
                has_early_exit=has_exit,
                is_reduction=scalar_accum,
                is_omp_parallel=bool(node.get("is_omp_parallel", False)),
                reads_arrays=sorted(reads),
                writes_arrays=sorted(writes),
            )
        )


def parse_fortran_source(
    text: str,
    file_path: str | Path,
    dialect: Optional[Dialect] = None,
    include_dirs: Optional[list[Path]] = None,
) -> tuple[Dialect, list[UnitIR]]:
    """Parse preprocessed Fortran source into one or more UnitIR models."""
    src_path = str(Path(file_path))
    raw_lines = text.splitlines()
    eff_dialect, lines, includes = preprocess_source(
        text, source_path=file_path, dialect=dialect, include_dirs=include_dirs
    )

    units: list[UnitIR] = []
    current_module: Optional[str] = None
    module_uses: list[str] = []
    module_symbols: dict[str, VarSymbol] = {}
    builder: Optional[_UnitBuilder] = None

    for ln in lines:
        txt = ln.text.strip()
        upper = txt.upper()

        m_unit = _UNIT_START_RE.match(txt)
        m_func = _FUNC_START_RE.match(txt)

        if m_unit:
            kind = m_unit.group(1).lower()
            name = m_unit.group(2).upper()
            args = [a.strip() for a in (m_unit.group(3) or "").split(",") if a.strip()]
            if kind == "module":
                current_module = name
                module_uses = []
                module_symbols = {}
                continue
            if builder is not None:
                builder.end_line = max(builder.start_line, ln.line_no - 1)
                units.append(builder.build(raw_lines))
            builder = _UnitBuilder(
                name=name,
                kind=kind,
                module_name=current_module,
                file_path=src_path,
                dialect=eff_dialect,
                start_line=ln.line_no,
                args=args,
                return_var=None,
                includes=list(includes),
            )
            builder.uses.extend(module_uses)
            builder.symbols.update({k: v.model_copy() for k, v in module_symbols.items()})
            continue

        if m_func and builder is None:
            name = m_func.group(1).upper()
            args = [a.strip() for a in (m_func.group(2) or "").split(",") if a.strip()]
            res_var = (m_func.group(3) or name).strip().upper()
            builder = _UnitBuilder(
                name=name,
                kind="function",
                module_name=current_module,
                file_path=src_path,
                dialect=eff_dialect,
                start_line=ln.line_no,
                args=args,
                return_var=res_var,
                includes=list(includes),
            )
            builder.uses.extend(module_uses)
            builder.symbols.update({k: v.model_copy() for k, v in module_symbols.items()})
            continue

        m_end = _END_UNIT_RE.match(upper)
        if m_end:
            end_kind = (m_end.group(1) or "").lower()
            if end_kind == "module":
                if builder is not None:
                    builder.end_line = ln.line_no
                    units.append(builder.build(raw_lines))
                    builder = None
                current_module = None
                continue
            if builder is not None:
                builder.end_line = ln.line_no
                units.append(builder.build(raw_lines))
                builder = None
                continue

        if builder is not None:
            builder.lines.append(ln)
            builder.end_line = ln.line_no
        elif current_module is not None:
            m_use = _USE_RE.match(txt)
            if m_use:
                module_uses.append(m_use.group(1).upper())
            m_decl = _TYPE_DECL_RE.match(txt)
            if m_decl:
                ftype, kbits = _parse_type_spec(
                    m_decl.group(1), m_decl.group(2) or m_decl.group(3)
                )
                for item in split_top_level_commas(m_decl.group(5)):
                    vn, dims, lbs, init_v = _parse_declarator(item)
                    module_symbols[vn] = VarSymbol(
                        name=vn,
                        fortran_type=ftype,
                        kind_bits=kbits,
                        is_array=bool(dims),
                        dims=dims,
                        lower_bounds=lbs,
                        intent="common",
                        initial_value=init_v,
                        is_implicit=False,
                    )

    if builder is not None:
        units.append(builder.build(raw_lines))

    return eff_dialect, units


def parse_fortran_file(
    file_path: str | Path,
    include_dirs: Optional[list[Path]] = None,
) -> tuple[Dialect, list[UnitIR]]:
    """Read and parse a single Fortran source file."""
    p = Path(file_path)
    text = p.read_text(encoding="utf-8", errors="replace")
    return parse_fortran_source(text, file_path=p, include_dirs=include_dirs)
