"""Wave-guided Knowledge Extractor Agent (with optional LLM backend + deterministic fallback)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Optional

from f2jax.analyzer import build_dependency_graph
from f2jax.extractor.context_builder import (
    build_unit_extraction_context,
    load_attached_docs,
    select_extraction_units,
)
from f2jax.models import (
    DependencyGraph,
    KnowledgeCard,
    ProjectKnowledge,
    Step1JobState,
    UnitIR,
    utc_now_iso,
)
from f2jax.storage import SourceStorage


def _extract_leading_comments(raw_source: str, max_lines: int = 8) -> list[str]:
    """Pull descriptive comments from inside or right below the unit header."""
    notes: list[str] = []
    for ln in raw_source.splitlines()[:35]:
        s = ln.strip()
        if not s:
            continue
        if s.startswith("!") and not s.startswith("!$") and not set(s) <= {"!", "-"}:
            txt = s.lstrip("! ").strip()
            if txt and "copyright" not in txt.lower() and "gnu general public" not in txt.lower():
                notes.append(txt)
        elif len(ln) > 0 and ln[0] in ("C", "c", "*") and not set(s) <= {"C", "c", "*", "-"}:
            txt = s[1:].strip()
            if txt:
                notes.append(txt)
        if len(notes) >= max_lines:
            break
    return notes


class KnowledgeExtractorAgent:
    """Walks the DependencyGraph wave-by-wave + other info (Makefile/README/docs) to extract Knowledge."""

    def __init__(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
    ) -> None:
        self.provider = (provider or os.getenv("F2JAX_LLM_PROVIDER") or "").strip().lower()
        self.model = model or os.getenv("F2JAX_LLM_MODEL")
        self.api_key = api_key
        self.base_url = base_url or os.getenv("OPENAI_BASE_URL")
        self._client = self._init_client()

    @property
    def is_llm_active(self) -> bool:
        return self._client is not None

    def _init_client(self) -> Any:
        openai_key = self.api_key or os.getenv("OPENAI_API_KEY")
        groq_key = self.api_key or os.getenv("GROQ_API_KEY")
        try:
            if (self.provider == "groq" or (not self.provider and groq_key and not openai_key)) and groq_key:
                from langchain_groq import ChatGroq

                return ChatGroq(api_key=groq_key, model=self.model or "llama-3.3-70b-versatile", temperature=0.0)
            if self.provider in {"", "openai", "custom"} and openai_key:
                from langchain_openai import ChatOpenAI

                kwargs: dict[str, Any] = {
                    "api_key": openai_key,
                    "model": self.model or "gpt-4o-mini",
                    "temperature": 0.0,
                }
                if self.base_url:
                    kwargs["base_url"] = self.base_url
                return ChatOpenAI(**kwargs)
        except Exception:
            return None
        return None

    def extract_unit_knowledge(
        self,
        unit: UnitIR,
        ctx: dict[str, Any],
    ) -> KnowledgeCard:
        """Extract a KnowledgeCard from one unit's wave-context packet."""
        if self._client is not None:
            llm_card = self._extract_unit_with_llm(unit, ctx)
            if llm_card is not None:
                return llm_card
        return self._extract_unit_deterministic(unit, ctx)

    def _extract_unit_with_llm(self, unit: UnitIR, ctx: dict[str, Any]) -> Optional[KnowledgeCard]:
        prompt = (
            "You are a Step-1 Code Knowledge Extractor Agent for legacy HPC code.\n"
            "Given the unit's position in the Dependency Graph, already-extracted callee summaries, "
            "build flags, attached docs, and the unit's source slice, output ONLY valid JSON with keys:\n"
            '{"purpose_plain_english": str, "math_and_physics": str, '
            '"edge_cases_and_special_modes": [str], "invariants_and_test_ideas": [str]}.\n\n'
            f"Context Packet:\n{json.dumps(ctx, indent=2)[:8000]}"
        )
        try:
            resp = self._client.invoke(prompt)
            raw = getattr(resp, "content", str(resp))
            m = re.search(r"\{.*\}", raw, flags=re.DOTALL)
            if m:
                data = json.loads(m.group(0))
                base = self._extract_unit_deterministic(unit, ctx)
                return base.model_copy(
                    update={
                        "purpose_plain_english": data.get("purpose_plain_english") or base.purpose_plain_english,
                        "math_and_physics": data.get("math_and_physics") or base.math_and_physics,
                        "edge_cases_and_special_modes": data.get("edge_cases_and_special_modes") or base.edge_cases_and_special_modes,
                        "invariants_and_test_ideas": data.get("invariants_and_test_ideas") or base.invariants_and_test_ideas,
                        "extractor_backend": f"LLMExtractor({self.provider or 'openai'})",
                    }
                )
        except Exception:
            return None
        return None

    def _extract_unit_deterministic(self, unit: UnitIR, ctx: dict[str, Any]) -> KnowledgeCard:
        comments = _extract_leading_comments(unit.raw_source)
        callees = ctx["dependency_neighbors"]["callees"]
        callers = ctx["dependency_neighbors"]["callers"]
        triage_bucket = ctx["triage_bucket"]

        if comments:
            purpose = " ".join(comments[:3])
        elif triage_bucket == "external_lib_wrapper":
            purpose = f"External library/platform wrapper `{unit.name}` interfacing with {', '.join(unit.external_libs) or 'MPI/IO'}."
        elif callees:
            purpose = f"{unit.kind.title()} `{unit.name}` orchestrating {', '.join(c.split('::')[-1] for c in callees[:4])} across {len(unit.loops)} loop(s)."
        else:
            purpose = f"Leaf {unit.kind} `{unit.name}` executing numerical kernels across {len(unit.loops)} loop(s)."

        # Math & physics summary from AST + intrinsics + callees
        math_bits: list[str] = []
        if unit.has_double_precision:
            math_bits.append("Uses 64-bit double-precision floating-point arithmetic.")
        if unit.intrinsics_used:
            math_bits.append(f"Mathematical intrinsics: {', '.join(unit.intrinsics_used[:10])}.")
        if unit.external_libs:
            math_bits.append(f"Relies on HPC libraries: {', '.join(unit.external_libs)}.")
        if unit.loops:
            kinds = sorted({lp.kind for lp in unit.loops})
            math_bits.append(f"Contains {len(unit.loops)} loop(s) ({', '.join(kinds)}).")
        if ctx["callee_knowledge"]:
            cal_desc = "; ".join(f"{c['unit_id'].split('::')[-1]}: {c['purpose'][:90]}" for c in ctx["callee_knowledge"][:3])
            math_bits.append(f"Builds on callees -> [{cal_desc}].")
        math_summary = " ".join(math_bits) or "Straight-line scalar/array transformation."

        io_list = [
            {
                "name": a,
                "type": f"{unit.symbols[a].fortran_type}({unit.symbols[a].kind_bits})" if a in unit.symbols else "unknown",
                "dims": ",".join(unit.symbols[a].dims) if a in unit.symbols and unit.symbols[a].dims else "scalar",
                "intent": unit.symbols[a].intent if a in unit.symbols else "inout",
            }
            for a in unit.args
        ]

        shared_muts: list[str] = []
        for blk, vars_list in unit.common_blocks.items():
            shared_muts.append(f"COMMON /{blk}/: {', '.join(vars_list)}")
        if unit.save_vars:
            shared_muts.append(f"SAVE persistent locals: {', '.join(unit.save_vars)}")
        if unit.uses:
            shared_muts.append(f"Module USE imports: {', '.join(unit.uses)}")

        edge_cases: list[str] = []
        if unit.has_goto:
            edge_cases.append("Contains GOTO / early-exit jump control flow.")
        if unit.has_equivalence:
            edge_cases.append("Contains EQUIVALENCE memory aliasing.")
        if any(any(lb not in {"1", ""} for lb in s.lower_bounds) for s in unit.symbols.values() if s.is_array):
            edge_cases.append("Uses custom non-1 array lower bounds (e.g., 0:N).")
        if unit.preprocessor_flags:
            edge_cases.append(f"Behavior changes under #ifdef flags: {', '.join(unit.preprocessor_flags)}.")
        if unit.derived_types_used:
            edge_cases.append(f"Operates on derived types: {', '.join(unit.derived_types_used)}.")
        if re.search(r"mode\s*0|is_mode0|==\s*0|k_th.*epsilon", unit.raw_source, re.IGNORECASE):
            edge_cases.append("Special boundary/symmetry treatment detected for zero wavenumber / mode 0.")

        invariants: list[str] = []
        if unit.has_double_precision:
            invariants.append("Assert float64 precision parity (max abs error <= 1e-10 vs Fortran reference).")
        if unit.preprocessor_flags:
            invariants.append(f"Test both default and flagged variants ({', '.join(unit.preprocessor_flags)}).")
        if ctx["other_repo_info"]["input_oracles"]:
            invariants.append(f"Validate against repository input decks: {', '.join(ctx['other_repo_info']['input_oracles'][:3])}.")
        if not invariants:
            invariants.append("Capture golden input/output array snapshot from reference execution before conversion.")

        return KnowledgeCard(
            unit_id=unit.unit_id,
            wave_index=ctx["wave_index"],
            triage_bucket=triage_bucket,
            purpose_plain_english=purpose,
            math_and_physics=math_summary,
            inputs_and_outputs=io_list,
            shared_state_mutations=shared_muts,
            external_dependencies=unit.external_libs,
            preprocessor_variants=unit.preprocessor_flags,
            edge_cases_and_special_modes=edge_cases,
            invariants_and_test_ideas=invariants,
            context_used={
                "wave_index": ctx["wave_index"],
                "callees_read": callees,
                "callers": callers,
                "docs_consulted": ctx["docs_used"] + (["README"] if ctx["other_repo_info"]["readme_excerpt"] else []),
                "makefile_vars_seen": list(ctx["other_repo_info"]["makefile_vars"].keys()),
            },
            extractor_backend="DeterministicKnowledgeExtractor",
        )

    def extract_project_knowledge(
        self,
        job: Step1JobState,
        dep_graph: DependencyGraph,
        docs_dir: Optional[Path] = None,
    ) -> ProjectKnowledge:
        """Walk DependencyGraph bottom-up wave-by-wave to build complete ProjectKnowledge."""
        active_units, skipped_files = select_extraction_units(dep_graph)
        unit_map = {u.unit_id: u for u in active_units}
        attached_docs = load_attached_docs(docs_dir)

        traces: list[dict[str, Any]] = [
            {
                "timestamp": utc_now_iso(),
                "stage": "1_dependency_graph",
                "summary": (
                    f"$0 Indexer scanned {dep_graph.metrics.get('total_files', 0)} file(s), "
                    f"{len(dep_graph.units)} unit(s) across {len(dep_graph.migration_waves)} wave(s); "
                    f"triaged {len(skipped_files)} timer/plumbing file(s) to skip."
                ),
            }
        ]

        unit_cards: dict[str, KnowledgeCard] = {}
        for w_idx, wave in enumerate(dep_graph.migration_waves):
            wave_units = [uid for uid in wave if uid in unit_map]
            if not wave_units:
                continue
            for uid in wave_units:
                u = unit_map[uid]
                ctx = build_unit_extraction_context(
                    u,
                    wave_index=w_idx,
                    dep_graph=dep_graph,
                    extracted_cards=unit_cards,
                    attached_docs=attached_docs,
                )
                unit_cards[uid] = self.extract_unit_knowledge(u, ctx)

            traces.append(
                {
                    "timestamp": utc_now_iso(),
                    "stage": f"2_extractor_wave_{w_idx}",
                    "summary": f"Extracted knowledge cards for {len(wave_units)} unit(s) in Wave {w_idx}.",
                    "units": wave_units,
                }
            )

        # Build overall project knowledge synthesis
        readme_first = (dep_graph.build_clues.get("readme_excerpt") or "").strip().splitlines()
        readme_lead = " ".join(ln.strip("# ") for ln in readme_first[:4] if ln.strip())

        core_count = len(dep_graph.triage_summary.get("core_physics", []))
        skip_count = len(skipped_files)
        wrap_count = len(dep_graph.triage_summary.get("external_lib_wrapper", []))
        ext_s = ", ".join(dep_graph.external_libraries) or "None (pure Fortran)"
        pp_s = ", ".join(dep_graph.preprocessor_flags) or "None"

        exec_summary = (
            f"Indexed {dep_graph.metrics.get('total_files', 0)} files ({core_count} core physics, "
            f"{wrap_count} external wrappers, {skip_count} skipped timer/plumbing files). "
            f"Extracted {len(unit_cards)} unit Knowledge Cards across {len(dep_graph.migration_waves)} topological waves. "
            f"External libraries: {ext_s}. Preprocessor flags: {pp_s}."
        )
        domain_eq = readme_lead or (
            f"Fortran codebase ({dep_graph.metrics.get('fortran_files', 0)} source files) containing "
            f"{dep_graph.metrics.get('total_loops', 0)} computational loops and {len(dep_graph.common_blocks)} COMMON block(s)."
        )

        build_instr: list[str] = []
        if dep_graph.build_clues.get("build_files"):
            build_instr.append(f"Build definitions found: {', '.join(dep_graph.build_clues['build_files'])}.")
        if dep_graph.build_clues.get("makefile_vars"):
            vars_s = ", ".join(f"{k}={v}" for k, v in list(dep_graph.build_clues["makefile_vars"].items())[:6])
            build_instr.append(f"Makefile defaults: {vars_s}.")
        if dep_graph.preprocessor_flags:
            build_instr.append(f"Conditional #ifdef variants detected: {', '.join(dep_graph.preprocessor_flags)}.")
        if attached_docs:
            build_instr.append(f"Additional user docs attached: {', '.join(attached_docs.keys())}.")
        if not build_instr:
            build_instr.append("Standalone Fortran source without Makefile; compile directly with standard Fortran compiler.")

        global_state: list[str] = []
        for blk, syms in dep_graph.common_blocks.items():
            global_state.append(f"COMMON /{blk}/ -> {', '.join(s.name for s in syms)}")
        save_units = [u.unit_id for u in active_units if u.save_vars]
        if save_units:
            global_state.append(f"Units with SAVE state: {', '.join(save_units[:10])}")
        if not global_state:
            global_state.append("No legacy COMMON blocks detected; check module-level globals if F90 modules exist.")

        oracles = list(dep_graph.build_clues.get("input_files", []))
        if not oracles:
            oracles = ["No pre-existing input decks found; generate unit-level golden tests from extracted Knowledge Cards."]

        return ProjectKnowledge(
            job_id=job.job_id,
            executive_summary=exec_summary,
            domain_and_equations=domain_eq,
            build_and_run_instructions=build_instr,
            triage_decisions={
                "core_physics": dep_graph.triage_summary.get("core_physics", []),
                "external_lib_wrapper": dep_graph.triage_summary.get("external_lib_wrapper", []),
                "skip_timer_or_plumbing": skipped_files,
                "knowledge_doc": dep_graph.triage_summary.get("knowledge_doc", []),
                "input_oracle": dep_graph.triage_summary.get("input_oracle", []),
            },
            global_state_overview=global_state,
            recommended_test_oracles=oracles,
            unit_cards=unit_cards,
            extraction_traces=traces,
        )


def run_step1_pipeline(
    storage: SourceStorage,
    job_id: str,
    extractor: Optional[KnowledgeExtractorAgent] = None,
) -> Step1JobState:
    """Execute full Step 1: Stored Source -> $0 DependencyGraph -> Wave-Guided Extractor Knowledge."""
    job = storage.get_job(job_id)
    if job is None:
        raise KeyError(f"Unknown job_id: {job_id}")

    dep_graph = build_dependency_graph(storage.source_dir(job_id), job_id=job_id)
    job.dependency_graph = dep_graph
    job.status = "graph_ready"
    storage.save_job(job)

    agent = extractor or KnowledgeExtractorAgent()
    job.status = "extracting"
    storage.save_job(job)

    knowledge = agent.extract_project_knowledge(
        job, dep_graph, docs_dir=storage.docs_dir(job_id)
    )
    job.knowledge = knowledge
    job.status = "knowledge_ready"
    storage.save_job(job)
    return job
