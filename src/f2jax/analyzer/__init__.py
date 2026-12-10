"""Stage 1 Fortran preprocessing, AST parsing, triage, and DependencyGraph builder."""

from f2jax.analyzer.dependency import analyze_project, build_dependency_graph
from f2jax.analyzer.parser import parse_fortran_file, parse_fortran_source
from f2jax.analyzer.preprocess import LogicalLine, detect_dialect, preprocess_source

__all__ = [
    "LogicalLine",
    "analyze_project",
    "build_dependency_graph",
    "detect_dialect",
    "parse_fortran_file",
    "parse_fortran_source",
    "preprocess_source",
]
