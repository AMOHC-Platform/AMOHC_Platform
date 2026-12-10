"""Builds compact, wave-guided context packets combining DependencyGraph + docs + callee KnowledgeCards."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from f2jax.models import DependencyGraph, KnowledgeCard, UnitIR


def select_extraction_units(dep_graph: DependencyGraph) -> tuple[list[UnitIR], list[str]]:
    """Filter out skipped timer/plumbing files; return active units and skipped rel_paths."""
    file_bucket = {f.rel_path: f.triage_bucket for f in dep_graph.files}
    active: list[UnitIR] = []
    skipped_files = list(dep_graph.triage_summary.get("skip_timer_or_plumbing", []))
    for u in dep_graph.units:
        bucket = file_bucket.get(u.rel_path, "core_physics")
        if bucket == "skip_timer_or_plumbing":
            continue
        active.append(u)
    return active, skipped_files


def load_attached_docs(docs_dir: Path | None, max_chars_per_doc: int = 1500) -> dict[str, str]:
    """Read user-attached docs (blogs, papers, build notes) inside job storage."""
    if docs_dir is None or not docs_dir.exists():
        return {}
    out: dict[str, str] = {}
    for p in sorted(docs_dir.iterdir()):
        if p.is_file():
            out[p.name] = p.read_text(encoding="utf-8", errors="replace")[:max_chars_per_doc]
    return out


def build_unit_extraction_context(
    unit: UnitIR,
    wave_index: int,
    dep_graph: DependencyGraph,
    extracted_cards: dict[str, KnowledgeCard],
    attached_docs: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Construct the exact bounded context packet fed to the Extractor Agent for one unit."""
    file_bucket = {f.rel_path: f.triage_bucket for f in dep_graph.files}
    callees = dep_graph.call_graph.get(unit.unit_id, [])
    callers = dep_graph.reverse_call_graph.get(unit.unit_id, [])

    callee_summaries = []
    for cid in callees:
        card = extracted_cards.get(cid)
        if card:
            callee_summaries.append(
                {
                    "unit_id": cid,
                    "purpose": card.purpose_plain_english,
                    "shared_state_mutations": card.shared_state_mutations,
                }
            )
        else:
            callee_summaries.append({"unit_id": cid, "purpose": "External or sibling unit"})

    common_context = {
        blk: [sym.name for sym in syms]
        for blk, syms in dep_graph.common_blocks.items()
        if blk in unit.common_blocks
    }

    symbol_brief = [
        {
            "name": s.name,
            "type": f"{s.fortran_type}({s.kind_bits})",
            "dims": s.dims or ["scalar"],
            "intent": s.intent,
            "common": s.common_block,
            "save": s.is_save,
        }
        for s in list(unit.symbols.values())[:40]
    ]

    loop_brief = [
        {
            "loop_id": lp.loop_id,
            "kind": lp.kind,
            "var": lp.var,
            "bounds": f"{lp.start}..{lp.end}",
            "openmp": lp.is_omp_parallel,
            "early_exit": lp.has_early_exit,
        }
        for lp in unit.loops[:20]
    ]

    docs_used = list((attached_docs or {}).keys())
    readme_snip = (dep_graph.build_clues.get("readme_excerpt") or "")[:900]
    makefile_vars = dep_graph.build_clues.get("makefile_vars", {})

    return {
        "unit_id": unit.unit_id,
        "name": unit.name,
        "kind": unit.kind,
        "dialect": unit.dialect,
        "rel_path": unit.rel_path,
        "triage_bucket": file_bucket.get(unit.rel_path, "core_physics"),
        "wave_index": wave_index,
        "dependency_neighbors": {
            "callees": callees,
            "callers": callers,
            "uses_modules": unit.uses,
            "external_libs": unit.external_libs,
        },
        "callee_knowledge": callee_summaries,
        "preprocessor_flags": unit.preprocessor_flags,
        "derived_types_used": unit.derived_types_used,
        "common_blocks": common_context,
        "save_vars": unit.save_vars,
        "symbols": symbol_brief,
        "loops": loop_brief,
        "intrinsics": unit.intrinsics_used,
        "flags": {
            "has_goto": unit.has_goto,
            "has_openmp": unit.has_openmp,
            "has_double_precision": unit.has_double_precision,
            "has_io": unit.has_io,
            "has_equivalence": unit.has_equivalence,
        },
        "other_repo_info": {
            "readme_excerpt": readme_snip,
            "makefile_vars": makefile_vars,
            "input_oracles": dep_graph.build_clues.get("input_files", [])[:10],
            "attached_docs": attached_docs or {},
        },
        "docs_used": docs_used,
        "raw_source_slice": unit.raw_source[:4500],
    }
