"""Read-only repository scanner and interactive adapter draft helper for AMOHC."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.map_deps import (  # noqa: E402
    CPP_EXTENSIONS,
    CUDA_EXTENSIONS,
    C_EXTENSIONS,
    FORTRAN_EXTENSIONS,
    SKIP_DIRS,
)

BUILD_FILE_NAMES = ("Makefile", "GNUmakefile", "CMakeLists.txt", "meson.build")
SCRIPT_EXTENSIONS = {".sh", ".slurm", ".sbatch", ".pbs"}
LICENSE_PREFIXES = ("license", "copying")
README_PREFIXES = ("readme",)
CONFIG_MK_EXTENSIONS = {".mk"}
MAX_HINTS = 25

COMPILER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("gfortran", re.compile(r"\bgfortran\b", re.IGNORECASE)),
    ("gcc", re.compile(r"\bgcc\b", re.IGNORECASE)),
    ("g++", re.compile(r"\bg\+\+\b", re.IGNORECASE)),
    ("mpif90", re.compile(r"\bmpif90\b|\bmpifort\b", re.IGNORECASE)),
    ("mpicc", re.compile(r"\bmpicc\b|\bmpicxx\b", re.IGNORECASE)),
    ("nvcc", re.compile(r"\bnvcc\b", re.IGNORECASE)),
    ("openmp", re.compile(r"-fopenmp|#pragma\s+omp|!\$omp", re.IGNORECASE)),
)

LIBRARY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("fftw3", re.compile(r"fftw3|-lfftw3|fftw_plan", re.IGNORECASE)),
    ("blas", re.compile(r"-l(?:open)?blas\b|find_package\s*\(\s*blas|\bopenblas\b|\b(?:d|z)gemm\b", re.IGNORECASE)),
    ("lapack", re.compile(r"-llapack\b|find_package\s*\(\s*lapack|\b(?:d|z)gesv\b", re.IGNORECASE)),
    ("hdf5", re.compile(r"-lhdf5\b|\bhdf5\.h\b|\buse\s+hdf5\b|find_package\s*\(\s*hdf5|\blibhdf5", re.IGNORECASE)),
    ("netcdf", re.compile(r"-lnetcdf\b|\bnetcdf\.h\b|\buse\s+netcdf\b|find_package\s*\(\s*netcdf", re.IGNORECASE)),
)

BUILD_VAR_RE = re.compile(r"^\s*(ARCH|CODE|HDF5IO|USE_MPI|USE_OPENMP|FFTW|BLAS|LAPACK|FC|CC|CXX)\s*(?:\?=|:=|=)\s*([^\s#]+)")


def _iter_repo_files(repo_root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(repo_root.rglob("*")):
        rel_parts = path.relative_to(repo_root).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        if path.is_file():
            files.append(path)
    return files


def _read_text_safe(path: Path, limit_bytes: int = 128_000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit_bytes]
    except OSError:
        return ""


def _guess_license(license_paths: list[Path]) -> str:
    for path in license_paths:
        lower = _read_text_safe(path).lower()
        if "mit license" in lower or "permission is hereby granted, free of charge" in lower:
            return "MIT"
        if "apache license" in lower and "2.0" in lower:
            return "Apache-2.0"
        if "gnu general public license" in lower:
            return "GPL-3.0" if "version 3" in lower else "GPL"
        if "redistribution and use in source and binary forms" in lower:
            return "BSD-3-Clause" if "neither the name" in lower else "BSD-2-Clause"
    return "UNKNOWN"


def _compute_language_counts(ext_counts: Counter[str]) -> dict[str, int]:
    fortran_count = sum(ext_counts[ext] for ext in FORTRAN_EXTENSIONS)
    cpp_count = sum(ext_counts[ext] for ext in CPP_EXTENSIONS)
    cuda_count = sum(ext_counts[ext] for ext in CUDA_EXTENSIONS)
    # Count .c always as C; treat .h headers as C only when no C++/CUDA sources exist.
    c_only_count = ext_counts[".c"]
    h_count = ext_counts[".h"] if (cpp_count == 0 and cuda_count == 0) else 0
    return {
        "fortran": fortran_count,
        "c": c_only_count + h_count,
        "cpp": cpp_count,
        "cuda": cuda_count,
    }


def _infer_primary_language(lang_counts: dict[str, int]) -> str:
    active = [lang for lang, count in lang_counts.items() if count > 0]
    if not active:
        return "unknown"
    return active[0] if len(active) == 1 else "mixed"


def _infer_project_name(resolved_path: Path) -> str:
    raw = resolved_path.stem if resolved_path.is_file() else resolved_path.name
    cleaned = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    return cleaned or "legacy_solver"


def _format_float_scientific(value: float) -> str:
    """Format floats with an explicit decimal point so YAML 1.1 parses them as floats."""
    rendered = repr(float(value))
    if "e" in rendered and "." not in rendered.split("e", 1)[0]:
        mantissa, exponent = rendered.split("e", 1)
        rendered = f"{mantissa}.0e{exponent}"
    return rendered


def _executable_ref(base: Path, name: str) -> str:
    joined = (base / name).as_posix()
    return joined if base.is_absolute() else f"./{joined}"


def _source_glob(legacy_ref: str, source_files: list[str], extensions: set[str], fallback_ext: str) -> str:
    matching_dirs = sorted(
        {
            Path(rel).parent.as_posix()
            for rel in source_files
            if Path(rel).suffix.lower() in extensions
        }
    )
    if len(matching_dirs) == 1:
        sub = matching_dirs[0]
        return f"{legacy_ref}/*{fallback_ext}" if sub in ("", ".") else f"{legacy_ref}/{sub}/*{fallback_ext}"
    if matching_dirs:
        return " ".join(
            f"{legacy_ref}/*{fallback_ext}" if sub in ("", ".") else f"{legacy_ref}/{sub}/*{fallback_ext}"
            for sub in matching_dirs[:3]
        )
    return f"{legacy_ref}/*{fallback_ext}"


def _suggest_build_and_run(scan: dict[str, Any], name: str, work_dir_posix: str) -> tuple[str, str]:
    build_files = {Path(p).name for p in scan["build_files"]}
    lang = scan["legacy_language"]
    legacy_ref = scan["repo_path"]
    legacy_base = Path(legacy_ref)
    out_bin = f"{work_dir_posix}/{name}"
    base_run = _executable_ref(Path(work_dir_posix), name)
    parallel = scan["parallelism"]
    source_files: list[str] = list(scan.get("source_files", []))

    if "CMakeLists.txt" in build_files:
        build_cmd = f"cmake -S {legacy_ref} -B {work_dir_posix}/build && cmake --build {work_dir_posix}/build"
        base_run = _executable_ref(Path(f"{work_dir_posix}/build"), name)
    elif "Makefile" in build_files or "GNUmakefile" in build_files:
        bin_target = legacy_base.parent if scan["is_file"] else legacy_base
        build_cmd = f"make -C {legacy_ref}"
        base_run = _executable_ref(bin_target, name)
    elif "meson.build" in build_files:
        build_cmd = f"meson setup {work_dir_posix}/build {legacy_ref} && meson compile -C {work_dir_posix}/build"
        base_run = _executable_ref(Path(f"{work_dir_posix}/build"), name)
    elif lang == "fortran":
        target = legacy_ref if scan["is_file"] else _source_glob(legacy_ref, source_files, FORTRAN_EXTENSIONS, ".f90")
        compiler = "mpif90" if parallel.get("mpi") else "gfortran"
        omp = " -fopenmp" if parallel.get("openmp") else ""
        build_cmd = f"{compiler} -O2{omp} {target} -o {out_bin}"
    elif lang == "c":
        target = legacy_ref if scan["is_file"] else _source_glob(legacy_ref, source_files, {".c"}, ".c")
        compiler = "mpicc" if parallel.get("mpi") else "gcc -std=c11"
        omp = " -fopenmp" if parallel.get("openmp") else ""
        build_cmd = f"{compiler} -O2{omp} {target} -o {out_bin} -lm"
    elif lang == "cpp":
        target = legacy_ref if scan["is_file"] else _source_glob(legacy_ref, source_files, CPP_EXTENSIONS, ".cpp")
        compiler = "mpicxx" if parallel.get("mpi") else "g++ -std=c++17"
        omp = " -fopenmp" if parallel.get("openmp") else ""
        build_cmd = f"{compiler} -O2{omp} {target} -o {out_bin}"
    elif lang == "cuda" or parallel.get("cuda"):
        target = legacy_ref if scan["is_file"] else _source_glob(legacy_ref, source_files, CUDA_EXTENSIONS, ".cu")
        build_cmd = f"nvcc -O2 {target} -o {out_bin}"
    else:
        build_cmd = ""

    run_cmd = f"mpirun -np 2 {base_run}" if parallel.get("mpi") else base_run
    return build_cmd, run_cmd


def _compute_build_strategy(build_files: set[str]) -> str:
    if "CMakeLists.txt" in build_files:
        return "out_of_tree_cmake"
    if "meson.build" in build_files:
        return "out_of_tree_meson"
    if "Makefile" in build_files or "GNUmakefile" in build_files:
        return "out_of_tree_copy"
    return "direct_compile"


def _suggest_out_of_tree_commands(scan: dict[str, Any], name: str, work_dir_posix: str) -> tuple[str, str]:
    """Generate portable out-of-tree sandbox build/run commands that keep $AMOHC_LEGACY_DIR strictly read-only."""
    build_files = {Path(p).name for p in scan["build_files"]}
    legacy_ref = scan["repo_path"]
    parallel = scan["parallelism"]
    legacy_expr = f'"${{AMOHC_LEGACY_DIR:-{legacy_ref}}}"'

    if "CMakeLists.txt" in build_files:
        build_cmd = f"cmake -S {legacy_expr} -B {work_dir_posix}/build && cmake --build {work_dir_posix}/build"
        base_run = _executable_ref(Path(f"{work_dir_posix}/build"), name)
    elif "Makefile" in build_files or "GNUmakefile" in build_files:
        staged_dir = f"{work_dir_posix}/legacy_build"
        build_cmd = (
            f"rm -rf {staged_dir} && mkdir -p {staged_dir} && "
            f"cp -r {legacy_expr}/. {staged_dir} && make -C {staged_dir}"
        )
        base_run = _executable_ref(Path(staged_dir), name)
    elif "meson.build" in build_files:
        build_cmd = f"meson setup {work_dir_posix}/build {legacy_expr} && meson compile -C {work_dir_posix}/build"
        base_run = _executable_ref(Path(f"{work_dir_posix}/build"), name)
    else:
        return _suggest_build_and_run(scan, name, work_dir_posix)

    run_cmd = f"mpirun -np 2 {base_run}" if parallel.get("mpi") else base_run
    return build_cmd, run_cmd


def build_onboarding_recommendations(
    scan: dict[str, Any],
    *,
    name: str | None = None,
    work_dir: Path | None = None,
    env_probe: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate smart onboarding recommendations and interactive `(Recommended)` popup questions."""
    proj_name = name or scan.get("recommended_name") or _infer_project_name(Path(scan["repo_path"]))
    work_posix = (work_dir or Path("work") / proj_name).as_posix()
    build_cmd, run_cmd = _suggest_build_and_run(scan, proj_name, work_posix)
    oot_build_cmd, oot_run_cmd = _suggest_out_of_tree_commands(scan, proj_name, work_posix)

    parallel = scan["parallelism"]
    uses_parallel_reductions = bool(parallel.get("mpi") or parallel.get("cuda"))
    rec_tol_val = 1.0e-5 if uses_parallel_reductions else 1.0e-6
    tol_reason = (
        "Relaxed to 1.0e-5 default for MPI/GPU floating-point reduction order variations."
        if uses_parallel_reductions
        else "Standard IEEE float64 verification tolerance (1.0e-6)."
    )

    rec_env: dict[str, str] = {"OMP_NUM_THREADS": "2"} if parallel.get("openmp") else {}
    scheduler_scripts: list[str] = list(scan.get("scheduler_scripts", []))
    rec_slurm = scheduler_scripts[0] if scheduler_scripts else ""

    lang = scan["legacy_language"]
    needs_compiled_sandbox = lang in ("fortran", "c", "cpp", "cuda", "mixed") or bool(scan.get("build_files"))
    fallback_backend = "wsl"
    if env_probe:
        sandbox_backend = str(env_probe.get("recommended_sandbox_backend") or "docker")
        fallback_backend = "docker" if sandbox_backend in ("wsl", "local") else "wsl"
        if sandbox_backend == "local":
            sandbox_reason = (
                "Probed live host: Linux/macOS native compilers are usable directly without Docker/Podman "
                "(omit --sandbox; project.legacy_path stays strictly read-only)."
            )
        else:
            sandbox_reason = (
                f"Probed live toolchain: `{sandbox_backend}` is available on this machine "
                "(legacy_path remains strictly read-only)."
            )
    else:
        sandbox_backend = "docker" if needs_compiled_sandbox else "auto"
        sandbox_reason = (
            "Isolated Linux container keeps project.legacy_path read-only (:ro), blocks network access, "
            "and avoids Windows native compiler/policy issues."
            if needs_compiled_sandbox
            else "Auto-picks isolated sandbox when needed."
        )

    license_guess = scan["license_guess"]
    license_files = list(scan.get("license_files", []))
    if license_guess == "UNKNOWN":
        lic_question = "No standard LICENSE was auto-identified. Confirm license and AI sharing permission?"
        lic_rec = "(Recommended) Pause onboarding until I verify license terms & AI-sharing permission"
        lic_opts = [
            lic_rec,
            "Specify custom/internal license and explicitly confirm license_confirmed + ai_sharing_allowed",
        ]
    else:
        lic_src = ", ".join(license_files) or "repository metadata"
        lic_question = (
            f"Detected {license_guess} ({lic_src}). Confirm license terms and permission to analyze code with the AI tool?"
        )
        lic_rec = f"(Recommended) Confirm {license_guess} & allow AI sharing — after reviewing LICENSE"
        lic_opts = [
            lic_rec,
            "Pause onboarding to verify license/export restrictions manually",
        ]

    rec_stack = (env_probe or {}).get("recommended_target_language", "python-numpy-scipy")
    target_rec = f"(Recommended) python ({rec_stack}) — verified numeric stack & fast verification"
    if env_probe and env_probe.get("target_options"):
        extra_opts = [opt["label"] for opt in env_probe["target_options"][1:]]
    else:
        extra_opts = []
    target_opts = [target_rec] + extra_opts + ["cpp", "rust", "julia", "c"]

    cmd_preview = f"{build_cmd} -> {run_cmd}" if build_cmd else run_cmd
    cmd_rec = f"(Recommended) Use detected commands: {cmd_preview}"
    cmd_opts = [cmd_rec]
    if oot_build_cmd and oot_build_cmd != build_cmd:
        cmd_opts.append(f"Use isolated out-of-tree build copy (keeps legacy_path untouched): {oot_build_cmd}")
    if rec_slurm or parallel.get("slurm"):
        cmd_opts.append("Wrap run with cluster scheduler/submit command (execution.submit_cmd)")
    cmd_opts.append("Enter custom legacy build/run commands manually")

    tol_str = _format_float_scientific(rec_tol_val)
    tol_rec = f"(Recommended) atol={tol_str}, rtol={tol_str} — {tol_reason}"
    tol_opts = [tol_rec]
    if not math.isclose(rec_tol_val, 1.0e-6):
        tol_opts.append("atol=1.0e-6, rtol=1.0e-6 — Strict FP64 scientific tolerance")
    if not math.isclose(rec_tol_val, 1.0e-5):
        tol_opts.append("atol=1.0e-5, rtol=1.0e-5 — Relaxed for MPI/OpenMP reduction order")
    tol_opts.append("atol=1.0e-8, rtol=1.0e-8 — High-precision analytical comparison")

    sandbox_choice_map = {
        "docker": "(Recommended) Docker sandbox — isolated :ro legacy mount & bundled GCC/GFortran/MPI/FFTW/SciPy",
        "podman": "(Recommended) Podman sandbox — rootless :ro legacy mount & bundled Linux HPC stack",
        "wsl": "(Recommended) WSL 2 bridge — Linux toolchain available right now via --sandbox-backend wsl",
        "local": "(Recommended) Native host toolchain — pre-installed Linux/macOS compilers",
    }
    sandbox_rec = sandbox_choice_map.get(
        sandbox_backend,
        "(Recommended) Docker sandbox — isolated :ro legacy mount & Linux GCC/GFortran/MPI",
    )
    all_sandbox_choices = [
        sandbox_rec,
        "Docker sandbox (amohc-sandbox:latest via --sandbox-backend docker)",
        "WSL 2 bridge (Windows Ubuntu toolchain via --sandbox-backend wsl)",
        "Native host compilers (Linux/macOS pre-installed toolchain)",
    ]
    sandbox_opts = list(dict.fromkeys(all_sandbox_choices))

    questions = [
        {
            "id": "license_and_ai_gate",
            "step": 1,
            "question": lic_question,
            "recommended": lic_rec,
            "options": lic_opts,
            "requires_explicit_human_confirmation": True,
        },
        {
            "id": "target_language",
            "step": 2,
            "question": "Which modern target language should AMOHC port into?",
            "recommended": target_rec,
            "options": target_opts,
            "requires_explicit_human_confirmation": False,
        },
        {
            "id": "build_and_run",
            "step": 3,
            "question": "Which legacy build and execution commands should capture the golden baseline?",
            "recommended": cmd_rec,
            "options": cmd_opts,
            "requires_explicit_human_confirmation": False,
        },
        {
            "id": "tolerances",
            "step": 4,
            "question": "Which numerical tolerances (`atol` / `rtol`) match your verification gate?",
            "recommended": tol_rec,
            "options": tol_opts,
            "requires_explicit_human_confirmation": True,
        },
        {
            "id": "sandbox_mode",
            "step": 5,
            "question": "How should AMOHC compile and execute verification binaries?",
            "recommended": sandbox_rec,
            "options": sandbox_opts,
            "requires_explicit_human_confirmation": False,
        },
    ]

    use_sandbox_flag = sandbox_backend != "local"
    return {
        "recommended_name": proj_name,
        "recommended_target_language": "python",
        "recommended_python_stack": rec_stack,
        "recommended_build_cmd": build_cmd,
        "recommended_run_cmd": run_cmd,
        "recommended_out_of_tree_build_cmd": oot_build_cmd,
        "recommended_out_of_tree_run_cmd": oot_run_cmd,
        "recommended_env": rec_env,
        "recommended_slurm_script": rec_slurm,
        "recommended_sandbox": {
            "recommended": use_sandbox_flag,
            "backend": sandbox_backend,
            "fallback_backend": fallback_backend,
            "flag": "--sandbox" if use_sandbox_flag else "",
            "reason": sandbox_reason,
        },
        "recommended_tolerances": {
            "atol": rec_tol_val,
            "rtol": rec_tol_val,
            "reason": tol_reason,
        },
        "safety_gate": {
            "license_confirmed": False,
            "ai_sharing_allowed": False,
            "human_confirmation_required": True,
        },
        "environment_blockers": list((env_probe or {}).get("blockers", [])),
        "setup_commands": list((env_probe or {}).get("setup_commands", [])),
        "onboarding_questions": questions,
    }


def _is_ci_or_config_file(rel_lower: str, name_lower: str) -> bool:
    return (
        name_lower.startswith("make.arch")
        or name_lower.endswith(".mk")
        or name_lower.startswith("dockerfile")
        or rel_lower in {".gitlab-ci.yml", "azure-pipelines.yml"}
        or rel_lower.startswith(".github/workflows/")
        or name_lower == "cmakepresets.json"
    )


def _is_validation_script(name_lower: str, suffix_lower: str) -> bool:
    return suffix_lower == ".sh" and any(
        name_lower.startswith(prefix) for prefix in ("validate", "run", "test", "verify")
    )


def _is_sample_input(rel_lower: str, name_lower: str, suffix_lower: str) -> bool:
    if suffix_lower in {".in", ".nml"} or name_lower.startswith("input"):
        return True
    parts = Path(rel_lower).parts
    return any(p in {"tutorials", "examples", "reference"} for p in parts[:-1]) and suffix_lower in {".in", ".nml", ".txt", ".yaml", ".json"}


def scan_repository(
    repo_path: Path,
    *,
    probe_env: bool = False,
    target_hint: str | None = None,
) -> dict[str, Any]:
    """Scan ``repo_path`` strictly read-only and emit clues, smart recommendations, and interactive prompts."""
    if not repo_path.exists():
        raise FileNotFoundError(f"Repository path not found: {repo_path}")

    resolved = repo_path.resolve()
    files = [resolved] if resolved.is_file() else _iter_repo_files(resolved)
    base_dir = resolved.parent if resolved.is_file() else resolved

    ext_counts: Counter[str] = Counter()
    license_paths: list[Path] = []
    readme_files: list[str] = []
    build_files: list[str] = []
    config_include_files: list[str] = []
    ci_container_files: list[str] = []
    scheduler_scripts: list[str] = []
    validation_scripts: list[str] = []
    sample_inputs: list[str] = []
    source_files: list[str] = []
    compilers_found: set[str] = set()
    libs_found: set[str] = set()
    build_var_hints: list[str] = []
    slurm_detected = False
    mpi_detected = False
    openmp_detected = False

    all_source_exts = FORTRAN_EXTENSIONS | C_EXTENSIONS | CPP_EXTENSIONS | CUDA_EXTENSIONS
    for file_path in files:
        rel = file_path.relative_to(base_dir).as_posix()
        rel_lower = rel.lower()
        name_lower = file_path.name.lower()
        suffix_lower = file_path.suffix.lower()

        if name_lower.startswith(LICENSE_PREFIXES):
            license_paths.append(file_path)
        elif name_lower.startswith(README_PREFIXES):
            readme_files.append(rel)

        is_build = file_path.name in BUILD_FILE_NAMES
        is_script = suffix_lower in SCRIPT_EXTENSIONS
        is_cfg_ci = _is_ci_or_config_file(rel_lower, name_lower)
        if is_build:
            build_files.append(rel)
        if is_cfg_ci:
            if name_lower.startswith("dockerfile") or ".gitlab-ci" in rel_lower or ".github/workflows" in rel_lower or "azure-pipelines" in rel_lower:
                ci_container_files.append(rel)
            else:
                config_include_files.append(rel)
        if is_script:
            scheduler_scripts.append(rel)
            if _is_validation_script(name_lower, suffix_lower) and len(validation_scripts) < MAX_HINTS:
                validation_scripts.append(rel)
        if _is_sample_input(rel_lower, name_lower, suffix_lower) and len(sample_inputs) < MAX_HINTS:
            sample_inputs.append(rel)
        if suffix_lower in all_source_exts:
            ext_counts[suffix_lower] += 1
            source_files.append(rel)

        if is_build or is_script or is_cfg_ci or suffix_lower in all_source_exts:
            text = _read_text_safe(file_path)
            for label, pattern in COMPILER_PATTERNS:
                if pattern.search(text):
                    if label == "openmp":
                        openmp_detected = True
                    else:
                        compilers_found.add(label)
            for lib_name, lib_pat in LIBRARY_PATTERNS:
                if lib_pat.search(text):
                    libs_found.add(lib_name)
            if re.search(r"#SBATCH|\bsrun\b|\bsbatch\b", text):
                slurm_detected = True
            if re.search(
                r"\bmpirun\b|\bmpiexec\b|\bmpif90\b|\bmpicc\b|\buse\s+mpi\b|\"mpi\.h\"|<mpi\.h>|\bopenmpi\b",
                text,
                re.IGNORECASE,
            ):
                mpi_detected = True
                libs_found.add("mpi")
            if is_build or is_cfg_ci:
                for line in text.splitlines()[:120]:
                    m = BUILD_VAR_RE.match(line)
                    if m and len(build_var_hints) < MAX_HINTS:
                        hint = f"{m.group(1)}={m.group(2)}"
                        if hint not in build_var_hints:
                            build_var_hints.append(hint)

    build_names = {Path(p).name for p in build_files}
    if "Makefile" in build_names or "GNUmakefile" in build_names:
        libs_found.add("make")
    if "CMakeLists.txt" in build_names:
        libs_found.add("cmake")
    for compiler in compilers_found:
        if compiler in ("gfortran", "gcc", "g++"):
            libs_found.add(compiler)
    if openmp_detected:
        libs_found.add("openmp")

    lang_counts = _compute_language_counts(ext_counts)
    detected_libs = sorted(libs_found)
    scan_data: dict[str, Any] = {
        "repo_path": Path(repo_path).as_posix(),
        "is_file": resolved.is_file(),
        "license_files": [p.relative_to(base_dir).as_posix() for p in license_paths],
        "license_guess": _guess_license(license_paths),
        "readme_files": readme_files,
        "build_files": build_files,
        "build_strategy": _compute_build_strategy(build_names),
        "config_include_files": config_include_files[:MAX_HINTS],
        "ci_container_files": ci_container_files[:MAX_HINTS],
        "detected_libraries": detected_libs,
        "detected_build_flags": build_var_hints,
        "scheduler_scripts": scheduler_scripts,
        "validation_scripts": validation_scripts,
        "sample_inputs": sample_inputs,
        "source_files": source_files,
        "extension_counts": dict(sorted(ext_counts.items())),
        "language_counts": lang_counts,
        "legacy_language": _infer_primary_language(lang_counts),
        "compilers_detected": sorted(compilers_found),
        "parallelism": {
            "mpi": mpi_detected,
            "openmp": openmp_detected,
            "cuda": lang_counts["cuda"] > 0 or "nvcc" in compilers_found,
            "slurm": slurm_detected,
        },
        "total_source_files": sum(ext_counts.values()),
    }

    env_probe: dict[str, Any] | None = None
    if probe_env:
        from tools.check_env import probe_environment

        env_probe = probe_environment(deps=detected_libs, target=target_hint)
        scan_data["env_probe"] = env_probe

    scan_data.update(
        build_onboarding_recommendations(
            scan_data,
            name=_infer_project_name(resolved),
            env_probe=env_probe,
        )
    )
    return scan_data


def render_connector_yaml(
    scan: dict[str, Any],
    *,
    name: str,
    target_language: str = "python",
    work_dir: Path | None = None,
    confirm_license: bool = False,
    atol: float | None = None,
    rtol: float | None = None,
    timeout_seconds: int = 30,
    legacy_build_cmd: str | None = None,
    legacy_run_cmd: str | None = None,
    out_of_tree: bool = False,
) -> str:
    """Render a draft ``connector.yaml`` matching ``connectors/_template/connector.yaml``."""
    work_posix = (work_dir or Path("work") / name).as_posix()
    legacy_ref = scan["repo_path"]
    legacy_lang = scan["legacy_language"]
    recs = build_onboarding_recommendations(
        scan,
        name=name,
        work_dir=work_dir,
        env_probe=scan.get("env_probe"),
    )

    default_build_key = "recommended_out_of_tree_build_cmd" if out_of_tree else "recommended_build_cmd"
    default_run_key = "recommended_out_of_tree_run_cmd" if out_of_tree else "recommended_run_cmd"
    resolved_build_cmd = recs[default_build_key] if legacy_build_cmd is None else legacy_build_cmd
    resolved_run_cmd = recs[default_run_key] if legacy_run_cmd is None else legacy_run_cmd
    resolved_atol = float(recs["recommended_tolerances"]["atol"] if atol is None else atol)
    resolved_rtol = float(recs["recommended_tolerances"]["rtol"] if rtol is None else rtol)
    rec_env: dict[str, str] = recs["recommended_env"]
    rec_slurm: str = recs["recommended_slurm_script"]

    modern_run_cmd = (
        f"python {work_posix}/modern/main.py"
        if target_language.strip().lower().startswith("python")
        else _executable_ref(Path(f"{work_posix}/modern"), name)
    )

    parallel_tags = [k.upper() for k, enabled in scan["parallelism"].items() if enabled]
    libs_list = list(scan.get("detected_libraries", []))
    notes_parts = [
        f"Auto-drafted from {legacy_ref}.",
        f"Build files: {', '.join(scan['build_files']) or 'none'} (strategy: {scan.get('build_strategy', 'direct_compile')}).",
        f"Detected libraries: {', '.join(libs_list) or 'none'}.",
        f"Parallel/scheduler clues: {', '.join(parallel_tags) or 'none'}.",
        f"Recommended sandbox: {recs['recommended_sandbox']['backend']} (--sandbox).",
        f"License candidate: {scan['license_guess']} (human review required).",
    ]

    confirmed_str = "true" if confirm_license else "false"
    lines = [
        f"# Auto-drafted AMOHC connector for {name} (confirm license, commands, and tolerances before running).",
        "project:",
        f"  name: {json.dumps(name)}",
        f"  legacy_language: {json.dumps(legacy_lang)}",
        f"  target_language: {json.dumps(target_language)}",
        f"  legacy_path: {json.dumps(legacy_ref)}",
        f"  modern_output_path: {json.dumps(f'{work_posix}/modern')}",
        f"  license: {json.dumps(scan['license_guess'])}",
        f"  license_confirmed: {confirmed_str}",
        f"  ai_sharing_allowed: {confirmed_str}",
        "",
        "execution:",
        '  working_dir: "."',
        f"  legacy_build_cmd: {json.dumps(resolved_build_cmd)}",
        f"  legacy_run_cmd: {json.dumps(resolved_run_cmd)}",
        '  modern_build_cmd: ""',
        f"  modern_run_cmd: {json.dumps(modern_run_cmd)}",
    ]
    if rec_env:
        lines.append("  env:")
        for env_key, env_val in rec_env.items():
            lines.append(f"    {env_key}: {json.dumps(str(env_val))}")
    if rec_slurm:
        lines.append(f"  slurm_script: {json.dumps(rec_slurm)}")
    lines.extend(
        [
            f"  timeout_seconds: {int(timeout_seconds)}",
            "",
            "verification:",
            f"  golden_output_path: {json.dumps(f'{work_posix}/tests/golden_output.txt')}",
            '  actual_output_path: "stdout"',
            f"  atol: {_format_float_scientific(resolved_atol)}",
            f"  rtol: {_format_float_scientific(resolved_rtol)}",
            "  benchmark_runs: 3",
            "",
            f"notes: {json.dumps(' '.join(notes_parts))}",
            "",
        ]
    )
    return "\n".join(lines)


def render_progress_markdown(
    scan: dict[str, Any],
    *,
    name: str,
    connector_rel_path: str,
    target_language: str = "python",
    confirm_license: bool = False,
    template_path: Path | None = None,
) -> str:
    """Initialize ``progress.md`` from ``connectors/_template/progress_template.md``."""
    tpl_path = template_path or (REPO_ROOT / "connectors" / "_template" / "progress_template.md")
    text = tpl_path.read_text(encoding="utf-8")
    today = dt.date.today().isoformat()
    replacements = {
        "<project.name>": name,
        "connectors/<project.name>/connector.yaml": connector_rel_path,
        "<legacy_language>": scan["legacy_language"],
        "<target_language>": target_language,
        "`false` *(must be `true` before porting)*": (
            "`true`" if confirm_license else "`false` *(must be `true` before porting)*"
        ),
        "<YYYY-MM-DD>": today,
    }
    for old, new in replacements.items():
        text = text.replace(old, new)

    extra_lines = [
        "",
        "## Onboarding Preflight & Build Clues",
        f"- **Build strategy:** `{scan.get('build_strategy', 'direct_compile')}`",
        f"- **Detected libraries:** {', '.join(scan.get('detected_libraries', [])) or 'none'}",
        f"- **Config / CI files:** {', '.join(scan.get('config_include_files', []) + scan.get('ci_container_files', [])) or 'none'}",
        f"- **Validation scripts / Sample inputs:** {', '.join(scan.get('validation_scripts', []) + scan.get('sample_inputs', [])[:6]) or 'none'}",
        f"- **Recommended sandbox backend:** `{scan.get('recommended_sandbox', {}).get('backend', 'docker')}` (`{scan.get('recommended_sandbox', {}).get('flag', '--sandbox')}`)",
    ]
    if scan.get("detected_build_flags"):
        extra_lines.append(f"- **Build variable clues:** {', '.join(scan['detected_build_flags'][:10])}")
    if scan.get("setup_commands"):
        extra_lines.append("- **Environment setup commands:**")
        for cmd in scan["setup_commands"]:
            extra_lines.append(f"  - `{cmd}`")
    return text.rstrip() + "\n" + "\n".join(extra_lines) + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="setup_adapter.py",
        description="Scan a legacy HPC repo read-only, emit smart recommendations, and draft connector.yaml + progress.md.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    scan_p = sub.add_parser("scan", help="Inspect repository read-only for license, build, parallel clues, and smart recommendations.")
    scan_p.add_argument("repo", type=Path, help="Path to legacy repository or source file.")
    scan_p.add_argument("--probe-env", action="store_true", help="Also run one-shot host/Docker/WSL/Python environment preflight.")
    scan_p.add_argument("--target", default="", help="Optional desired modern stack when probing environment (e.g., python-numpy-scipy, python-jax).")
    scan_p.add_argument("--json", action="store_true", help="Print scan output with onboarding_questions as JSON.")

    draft_p = sub.add_parser("draft", help="Draft connector.yaml and progress.md (human review still required).")
    draft_p.add_argument("--repo", type=Path, required=True, help="Path to legacy repository or source file.")
    draft_p.add_argument("--name", required=True, help="Short connector project name (e.g., my_solver).")
    draft_p.add_argument("--target-language", default="python", help="Target modern language (default: python).")
    draft_p.add_argument("--work-dir", type=Path, default=None, help="Work folder base (default: work/<name>).")
    draft_p.add_argument("--connector-out", type=Path, default=None, help="Output path for connector.yaml.")
    draft_p.add_argument("--progress-out", type=Path, default=None, help="Output path for progress.md.")
    draft_p.add_argument("--atol", type=float, default=None, help="Override absolute tolerance (default: smart recommendation).")
    draft_p.add_argument("--rtol", type=float, default=None, help="Override relative tolerance (default: smart recommendation).")
    draft_p.add_argument("--legacy-build-cmd", default=None, help="Override auto-suggested legacy build command.")
    draft_p.add_argument("--legacy-run-cmd", default=None, help="Override auto-suggested legacy run command.")
    draft_p.add_argument("--out-of-tree", action="store_true", help="Use portable $AMOHC_LEGACY_DIR out-of-tree build copy commands.")
    draft_p.add_argument("--probe-env", action="store_true", help="Probe toolchain/Python stack readiness during draft.")
    draft_p.add_argument("--write-bootstrap", type=Path, default=None, help="Optional path to save setup_env.sh when --probe-env finds setup commands.")
    draft_p.add_argument(
        "--confirm-license",
        action="store_true",
        help="Set license_confirmed and ai_sharing_allowed to true only after explicit human confirmation.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    target_hint = args.target if args.command == "scan" else args.target_language
    try:
        scan = scan_repository(
            args.repo,
            probe_env=bool(getattr(args, "probe_env", False)),
            target_hint=(target_hint or "").strip() or None,
        )
    except OSError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    if args.command == "scan":
        if args.json:
            print(json.dumps(scan, indent=2))
            return 0
        print(f"Repository Scan: {scan['repo_path']}")
        print(f"  License files   : {', '.join(scan['license_files']) or 'none'} (guess: {scan['license_guess']})")
        print(f"  README files    : {', '.join(scan['readme_files']) or 'none'}")
        print(f"  Legacy language : {scan['legacy_language']} ({scan['total_source_files']} source file(s))")
        print(f"  Build files     : {', '.join(scan['build_files']) or 'none'} ({scan['build_strategy']})")
        print(f"  Libraries       : {', '.join(scan['detected_libraries']) or 'none'}")
        print(f"  Config/CI files : {', '.join(scan['config_include_files'] + scan['ci_container_files']) or 'none'}")
        print(f"  Slurm/shell     : {', '.join(scan['scheduler_scripts']) or 'none'}")
        print(f"  Sample inputs   : {', '.join(scan['sample_inputs'][:5]) or 'none'}")
        print(f"  Parallel flags  : {scan['parallelism']}")
        print(f"  Rec. build cmd  : {scan['recommended_build_cmd'] or '(none)'}")
        print(f"  Rec. out-of-tree: {scan['recommended_out_of_tree_build_cmd'] or '(none)'}")
        print(f"  Rec. run cmd    : {scan['recommended_run_cmd']}")
        print(f"  Rec. sandbox    : {scan['recommended_sandbox']['backend']} ({scan['recommended_sandbox']['flag']})")
        print(f"  Rec. tolerances : atol={scan['recommended_tolerances']['atol']} rtol={scan['recommended_tolerances']['rtol']}")
        if scan.get("setup_commands"):
            print("  Setup commands  :")
            for setup_cmd in scan["setup_commands"]:
                print(f"    - {setup_cmd}")
        return 0

    work_dir = args.work_dir or (Path("work") / args.name)
    connector_out = args.connector_out or (REPO_ROOT / "connectors" / args.name / "connector.yaml")
    progress_out = args.progress_out or (work_dir / "progress.md")

    connector_text = render_connector_yaml(
        scan,
        name=args.name,
        target_language=args.target_language,
        work_dir=work_dir,
        confirm_license=args.confirm_license,
        atol=args.atol,
        rtol=args.rtol,
        legacy_build_cmd=args.legacy_build_cmd,
        legacy_run_cmd=args.legacy_run_cmd,
        out_of_tree=bool(args.out_of_tree),
    )
    progress_text = render_progress_markdown(
        scan,
        name=args.name,
        connector_rel_path=connector_out.as_posix(),
        target_language=args.target_language,
        confirm_license=args.confirm_license,
    )

    connector_out.parent.mkdir(parents=True, exist_ok=True)
    progress_out.parent.mkdir(parents=True, exist_ok=True)
    connector_out.write_text(connector_text, encoding="utf-8")
    progress_out.write_text(progress_text, encoding="utf-8")

    bootstrap_written: Path | None = None
    if args.probe_env and scan.get("setup_commands"):
        from tools.check_env import render_bootstrap_script

        boot_path = args.write_bootstrap or (work_dir / "setup_env.sh")
        boot_path.parent.mkdir(parents=True, exist_ok=True)
        boot_path.write_text(render_bootstrap_script(scan["env_probe"]), encoding="utf-8")
        bootstrap_written = boot_path

    print(f"DRAFT CREATED: {connector_out}")
    print(f"PROGRESS CREATED: {progress_out}")
    if bootstrap_written is not None:
        print(f"BOOTSTRAP SCRIPT CREATED: {bootstrap_written}")
    print("NEXT HUMAN GATE:")
    print(f"  1. Confirm license ({scan['license_guess']}) & set license_confirmed/ai_sharing_allowed = true.")
    print("  2. Capture golden_output.txt from untouched legacy code & verify tolerances (atol/rtol).")
    print(f"  3. Run: python tools/check_connector.py {connector_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
