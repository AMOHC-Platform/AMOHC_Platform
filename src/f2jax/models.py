"""Core Step 1 models: Source Storage, Dependency Graph, and Extractor Knowledge Base."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SourceOrigin(BaseModel):
    kind: Literal["git_url", "snippet", "local_path"]
    location: str
    branch: Optional[str] = None


class FileRecord(BaseModel):
    rel_path: str
    abs_path: str
    size_bytes: int = 0
    line_count: int = 0
    sha256: str = ""
    role: Literal[
        "fortran_source",
        "include_header",
        "c_source",
        "build_config",
        "documentation",
        "input_or_test",
        "other",
    ] = "other"
    triage_bucket: Literal[
        "core_physics",
        "external_lib_wrapper",
        "skip_timer_or_plumbing",
        "knowledge_doc",
        "input_oracle",
        "other",
    ] = "other"
    triage_reason: str = ""
    unit_names: list[str] = Field(default_factory=list)


class VarSymbol(BaseModel):
    name: str
    fortran_type: str = "real"
    kind_bits: int = 32
    is_array: bool = False
    dims: list[str] = Field(default_factory=list)
    lower_bounds: list[str] = Field(default_factory=list)
    intent: str = "local"
    common_block: Optional[str] = None
    is_save: bool = False
    initial_value: Optional[str] = None
    is_implicit: bool = False


class LoopInfo(BaseModel):
    loop_id: str
    var: Optional[str] = None
    start: Optional[str] = None
    end: Optional[str] = None
    step: Optional[str] = None
    kind: str = "do"
    line: int = 0
    depth: int = 1
    has_call: bool = False
    has_early_exit: bool = False
    is_reduction: bool = False
    is_omp_parallel: bool = False
    reads_arrays: list[str] = Field(default_factory=list)
    writes_arrays: list[str] = Field(default_factory=list)


class UnitIR(BaseModel):
    unit_id: str
    name: str
    kind: Literal["subroutine", "function", "program", "module"] = "subroutine"
    module_name: Optional[str] = None
    file_path: str
    rel_path: str = ""
    dialect: Literal["fixed_f77", "free_f90", "include"] = "fixed_f77"
    start_line: int = 1
    end_line: int = 1
    raw_source: str = ""
    args: list[str] = Field(default_factory=list)
    return_var: Optional[str] = None
    symbols: dict[str, VarSymbol] = Field(default_factory=dict)
    common_blocks: dict[str, list[str]] = Field(default_factory=dict)
    save_vars: list[str] = Field(default_factory=list)
    includes: list[str] = Field(default_factory=list)
    uses: list[str] = Field(default_factory=list)
    calls: list[str] = Field(default_factory=list)
    loops: list[LoopInfo] = Field(default_factory=list)
    intrinsics_used: list[str] = Field(default_factory=list)
    preprocessor_flags: list[str] = Field(default_factory=list)
    external_libs: list[str] = Field(default_factory=list)
    derived_types_used: list[str] = Field(default_factory=list)
    has_goto: bool = False
    has_equivalence: bool = False
    has_io: bool = False
    has_openmp: bool = False
    has_double_precision: bool = False
    has_early_exit: bool = False
    warnings: list[str] = Field(default_factory=list)
    body_statements: list[dict[str, Any]] = Field(default_factory=list)


class DependencyGraph(BaseModel):
    """Stage 1 Key: $0 structural index, triage, call graph, and topological waves."""

    job_id: str = ""
    source_root: str
    files: list[FileRecord] = Field(default_factory=list)
    units: list[UnitIR] = Field(default_factory=list)
    common_blocks: dict[str, list[VarSymbol]] = Field(default_factory=dict)
    call_graph: dict[str, list[str]] = Field(default_factory=dict)
    reverse_call_graph: dict[str, list[str]] = Field(default_factory=dict)
    module_edges: dict[str, list[str]] = Field(default_factory=dict)
    preprocessor_flags: list[str] = Field(default_factory=list)
    external_libraries: list[str] = Field(default_factory=list)
    migration_waves: list[list[str]] = Field(default_factory=list)
    triage_summary: dict[str, list[str]] = Field(default_factory=dict)
    build_clues: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)


class KnowledgeCard(BaseModel):
    """Meaning & domain knowledge extracted for one unit by walking the Dependency Graph."""

    unit_id: str
    wave_index: int = 0
    triage_bucket: str = "core_physics"
    purpose_plain_english: str
    math_and_physics: str = ""
    inputs_and_outputs: list[dict[str, str]] = Field(default_factory=list)
    shared_state_mutations: list[str] = Field(default_factory=list)
    external_dependencies: list[str] = Field(default_factory=list)
    preprocessor_variants: list[str] = Field(default_factory=list)
    edge_cases_and_special_modes: list[str] = Field(default_factory=list)
    invariants_and_test_ideas: list[str] = Field(default_factory=list)
    context_used: dict[str, Any] = Field(default_factory=dict)
    extractor_backend: str = "DeterministicKnowledgeExtractor"


class ProjectKnowledge(BaseModel):
    """Complete Step 1 Knowledge Bundle produced by the Extractor Agent."""

    job_id: str
    executive_summary: str
    domain_and_equations: str
    build_and_run_instructions: list[str] = Field(default_factory=list)
    triage_decisions: dict[str, Any] = Field(default_factory=dict)
    global_state_overview: list[str] = Field(default_factory=list)
    recommended_test_oracles: list[str] = Field(default_factory=list)
    unit_cards: dict[str, KnowledgeCard] = Field(default_factory=dict)
    extraction_traces: list[dict[str, Any]] = Field(default_factory=list)


class Step1JobState(BaseModel):
    job_id: str
    status: Literal[
        "created",
        "stored",
        "graph_ready",
        "extracting",
        "knowledge_ready",
        "failed",
    ] = "created"
    origin: SourceOrigin
    storage_path: str
    attached_docs: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    dependency_graph: Optional[DependencyGraph] = None
    knowledge: Optional[ProjectKnowledge] = None
    error: Optional[str] = None
