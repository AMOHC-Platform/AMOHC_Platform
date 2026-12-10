"""Stage 1 ($0) Source Indexer, Triage Classifier, Dependency Graph, and Wave Builder."""

from __future__ import annotations

from collections import defaultdict, deque
import re
from pathlib import Path
from typing import Any

from f2jax.analyzer.parser import parse_fortran_file
from f2jax.models import DependencyGraph, FileRecord, UnitIR, VarSymbol
from f2jax.storage import file_sha256


FORTRAN_EXTENSIONS = {".f", ".f77", ".for", ".ftn", ".f90", ".f95", ".f03", ".f08"}
INCLUDE_EXTENSIONS = {".inc", ".h"}
C_EXTENSIONS = {".c", ".cc", ".cpp", ".cu"}
DOC_EXTENSIONS = {".md", ".rst", ".txt"}
INPUT_EXTENSIONS = {".in", ".namelist", ".nml", ".cfg", ".yaml", ".yml", ".json"}

_TIMER_PATTERNS = (
    "ftiming",
    "perf2",
    "perfdummy",
    "wctimer",
    "getcpu",
    "papi",
    "resident_set_size",
    "time.c",
    "timings",
)
_EXTERNAL_WRAPPER_PATTERNS = ("mympi", "hdf5io", "mpi_wrapper")


def _classify_file(rel_path: str, path: Path, text_preview: str) -> tuple[str, str, str]:
    """Return `(role, triage_bucket, triage_reason)` using zero-LLM heuristics."""
    rel_low = rel_path.lower()
    name_low = path.name.lower()
    ext = path.suffix.lower()

    if name_low in {"makefile", "cmakelists.txt"} or rel_low.startswith("arch/") or name_low.endswith(".mk"):
        return "build_config", "knowledge_doc", "Build configuration & compiler flags (#ifdef / libs)"

    if name_low.startswith("readme") or ext in DOC_EXTENSIONS or rel_low.startswith("doc/"):
        return "documentation", "knowledge_doc", "Repository documentation / domain specification"

    if ext in INPUT_EXTENSIONS or rel_low.startswith("tutorials/") or rel_low.startswith("tests/"):
        role = "fortran_source" if ext in FORTRAN_EXTENSIONS else "input_or_test"
        if ext in FORTRAN_EXTENSIONS:
            return role, "core_physics", "Fortran test or tutorial source"
        return role, "input_oracle", "Input configuration / tutorial oracle for baseline runs"

    if ext in INCLUDE_EXTENSIONS:
        return "include_header", "core_physics", "Shared Fortran INCLUDE/header definitions"

    if ext in C_EXTENSIONS:
        if any(pat in name_low for pat in _TIMER_PATTERNS):
            return "c_source", "skip_timer_or_plumbing", "Legacy C hardware timer / OS plumbing (retire in modern target)"
        return "c_source", "external_lib_wrapper", "C helper / hardware binding"

    if ext in FORTRAN_EXTENSIONS:
        if any(pat in name_low for pat in _TIMER_PATTERNS):
            return "fortran_source", "skip_timer_or_plumbing", "Legacy Fortran profiling/timing harness (skip unless needed)"
        if any(pat in name_low for pat in _EXTERNAL_WRAPPER_PATTERNS):
            return "fortran_source", "external_lib_wrapper", "Platform I/O or MPI communication wrapper (concept-level replacement)"
        return "fortran_source", "core_physics", "Core computational Fortran kernel/module"

    if ext in {".sh", ".pbs", ".slurm"} or rel_low.startswith("scripts/") or rel_low.startswith(".gitlab"):
        return "other", "skip_timer_or_plumbing", "HPC batch job / CI script"

    return "other", "other", "Auxiliary repository file"


def _extract_build_clues(source_root: Path, files: list[FileRecord]) -> dict[str, Any]:
    """Extract Makefile/CMake/README clues without LLM calls."""
    clues: dict[str, Any] = {
        "build_files": [],
        "makefile_vars": {},
        "makefile_sources": [],
        "readme_excerpt": "",
        "input_files": [],
    }
    for fr in files:
        p = Path(fr.abs_path)
        if fr.role == "build_config":
            clues["build_files"].append(fr.rel_path)
            if p.name.lower() == "makefile":
                txt = p.read_text(encoding="utf-8", errors="replace")
                for m in re.finditer(r"^([A-Z0-9_]+)\s*\??=\s*(.+)$", txt, flags=re.MULTILINE):
                    clues["makefile_vars"][m.group(1)] = m.group(2).strip()
                m_src = re.search(r"FSOURCES\s*=\s*(.*?)(?:\n\n|\n[A-Z_]+\s*=)", txt, flags=re.DOTALL)
                if m_src:
                    joined = m_src.group(1).replace("\\\n", " ").replace("\\", " ")
                    clues["makefile_sources"] = [tok for tok in joined.split() if tok.endswith(".f90") or tok.endswith(".f") or tok.startswith("$(")]
        elif Path(fr.abs_path).name.lower().startswith("readme") and (
            not clues["readme_excerpt"] or "/" not in fr.rel_path
        ):
            clues["readme_excerpt"] = p.read_text(encoding="utf-8", errors="replace")[:2500]
        elif fr.triage_bucket == "input_oracle":
            clues["input_files"].append(fr.rel_path)
    return clues


def compute_migration_waves(units: list[UnitIR], call_graph: dict[str, list[str]]) -> list[list[str]]:
    """Compute bottom-up topological waves (callees before callers)."""
    unit_ids = [u.unit_id for u in units]
    id_set = set(unit_ids)

    deps: dict[str, set[str]] = {
        uid: {c for c in call_graph.get(uid, []) if c in id_set and c != uid}
        for uid in unit_ids
    }
    reverse_deps: dict[str, set[str]] = defaultdict(set)
    in_degree: dict[str, int] = {}

    for uid, dset in deps.items():
        in_degree[uid] = len(dset)
        for callee in dset:
            reverse_deps[callee].add(uid)

    waves: list[list[str]] = []
    ready = deque(sorted(uid for uid, deg in in_degree.items() if deg == 0))
    visited: set[str] = set()

    while ready:
        wave = list(ready)
        ready.clear()
        waves.append(wave)
        next_candidates: list[str] = []
        for uid in wave:
            visited.add(uid)
            for caller in reverse_deps.get(uid, ()):
                in_degree[caller] -= 1
                if in_degree[caller] == 0:
                    next_candidates.append(caller)
        for cand in sorted(next_candidates):
            ready.append(cand)

    remaining = sorted(uid for uid in unit_ids if uid not in visited)
    if remaining:
        waves.append(remaining)
    return waves


def build_dependency_graph(source_root: str | Path, job_id: str = "") -> DependencyGraph:
    """Scan a stored source directory and build the complete Stage 1 DependencyGraph ($0)."""
    root = Path(source_root).resolve()
    skip_dirs = {".git", "__pycache__", ".venv", "venv", "node_modules"}

    all_paths: list[Path] = []
    inc_dirs: set[Path] = {root}
    for p in sorted(root.rglob("*")):
        if any(part in skip_dirs for part in p.parts):
            continue
        if p.is_file():
            all_paths.append(p)
            if p.suffix.lower() in FORTRAN_EXTENSIONS | INCLUDE_EXTENSIONS:
                inc_dirs.add(p.parent)

    files: list[FileRecord] = []
    units: list[UnitIR] = []
    global_commons: dict[str, dict[str, VarSymbol]] = defaultdict(dict)
    all_pp_flags: set[str] = set()
    all_ext_libs: set[str] = set()

    for p in all_paths:
        rel = p.name if root.is_file() else str(p.relative_to(root)).replace("\\", "/")
        ext = p.suffix.lower()
        is_text_like = ext in FORTRAN_EXTENSIONS | INCLUDE_EXTENSIONS | C_EXTENSIONS | DOC_EXTENSIONS | INPUT_EXTENSIONS or p.name.lower() in {"makefile", "cmakelists.txt"}
        text_preview = p.read_text(encoding="utf-8", errors="replace")[:1000] if is_text_like else ""
        line_count = len(p.read_text(encoding="utf-8", errors="replace").splitlines()) if is_text_like else 0

        role, bucket, reason = _classify_file(rel, p, text_preview)
        unit_names: list[str] = []

        if ext in FORTRAN_EXTENSIONS:
            _, file_units = parse_fortran_file(p, include_dirs=sorted(inc_dirs))
            for u in file_units:
                u.rel_path = rel
                units.append(u)
                unit_names.append(u.unit_id)
                all_pp_flags.update(u.preprocessor_flags)
                all_ext_libs.update(u.external_libs)
                for blk, vlist in u.common_blocks.items():
                    for vn in vlist:
                        if vn in u.symbols and vn not in global_commons[blk]:
                            global_commons[blk][vn] = u.symbols[vn].model_copy()

        files.append(
            FileRecord(
                rel_path=rel,
                abs_path=str(p),
                size_bytes=p.stat().st_size,
                line_count=line_count,
                sha256=file_sha256(p),
                role=role,  # type: ignore[arg-type]
                triage_bucket=bucket,  # type: ignore[arg-type]
                triage_reason=reason,
                unit_names=unit_names,
            )
        )

    # Resolve call graph + module dependencies across units
    by_name: dict[str, list[UnitIR]] = defaultdict(list)
    mod_to_units: dict[str, list[str]] = defaultdict(list)
    for u in units:
        by_name[u.name.upper()].append(u)
        if u.module_name:
            mod_to_units[u.module_name.upper()].append(u.unit_id)

    call_graph: dict[str, list[str]] = {}
    reverse_call_graph: dict[str, list[str]] = {u.unit_id: [] for u in units}
    module_edges: dict[str, list[str]] = {}

    for u in units:
        resolved: list[str] = []
        for cname in u.calls:
            matches = by_name.get(cname.upper(), [])
            if not matches:
                continue
            same_file = [m for m in matches if m.file_path == u.file_path]
            chosen = same_file[0] if same_file else matches[0]
            if chosen.unit_id not in resolved:
                resolved.append(chosen.unit_id)
        call_graph[u.unit_id] = resolved
        for callee_id in resolved:
            if u.unit_id not in reverse_call_graph[callee_id]:
                reverse_call_graph[callee_id].append(u.unit_id)
        module_edges[u.unit_id] = list(dict.fromkeys(u.uses + u.external_libs))

    waves = compute_migration_waves(units, call_graph)

    # Triage summary grouping file rel_paths
    triage_summary: dict[str, list[str]] = defaultdict(list)
    for fr in files:
        triage_summary[fr.triage_bucket].append(fr.rel_path)

    build_clues = _extract_build_clues(root, files)
    metrics = {
        "total_files": len(files),
        "fortran_files": sum(1 for f in files if f.role == "fortran_source"),
        "core_physics_files": len(triage_summary.get("core_physics", [])),
        "skipped_plumbing_files": len(triage_summary.get("skip_timer_or_plumbing", [])),
        "core_lines": sum(f.line_count for f in files if f.triage_bucket == "core_physics"),
        "skipped_lines": sum(f.line_count for f in files if f.triage_bucket == "skip_timer_or_plumbing"),
        "unit_count": len(units),
        "common_block_count": len(global_commons),
        "total_loops": sum(len(u.loops) for u in units),
        "wave_count": len(waves),
    }

    return DependencyGraph(
        job_id=job_id,
        source_root=str(root),
        files=files,
        units=units,
        common_blocks={k: list(v.values()) for k, v in global_commons.items()},
        call_graph=call_graph,
        reverse_call_graph=reverse_call_graph,
        module_edges=module_edges,
        preprocessor_flags=sorted(all_pp_flags),
        external_libraries=sorted(all_ext_libs),
        migration_waves=waves,
        triage_summary=dict(triage_summary),
        build_clues=build_clues,
        metrics=metrics,
    )


def analyze_project(source_root: str | Path) -> DependencyGraph:
    """Alias for `build_dependency_graph`."""
    return build_dependency_graph(source_root)
