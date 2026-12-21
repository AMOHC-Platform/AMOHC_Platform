"""Sample-repository onboarding trials and unit tests for tools/setup_adapter.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.check_connector import validate_connector  # noqa: E402
from tools.setup_adapter import main, scan_repository  # noqa: E402


def _write_files(base: Path, files: dict[str, str]) -> Path:
    for rel_path, content in files.items():
        target = base / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return base


def test_scan_fortran_mpi_slurm_sample_repo(tmp_path: Path) -> None:
    """Scanning an MIT Fortran+MPI+Slurm sample repo detects license, build, MPI, OpenMP, and Slurm."""
    repo = _write_files(
        tmp_path / "sample_f90",
        {
            "LICENSE": "The MIT License (MIT)\nPermission is hereby granted, free of charge...",
            "README.md": "# Sample Solver\n",
            "Makefile": "FC=mpif90\nFFLAGS=-O2 -fopenmp\nall:\n\t$(FC) $(FFLAGS) src/main.f90 -o sample_f90\n",
            "submit.sh": "#!/bin/bash\n#SBATCH --nodes=2\nmpirun -np 4 ./sample_f90\n",
            "src/physics.f90": "module physics\nend module physics\n",
            "src/main.f90": "program main\nuse mpi\n!$omp parallel\n!$omp end parallel\nend program main\n",
        },
    )

    scan = scan_repository(repo)
    assert scan["license_guess"] == "MIT"
    assert scan["legacy_language"] == "fortran"
    assert scan["total_source_files"] == 2
    assert "Makefile" in scan["build_files"]
    assert "submit.sh" in scan["scheduler_scripts"]
    assert scan["parallelism"] == {"mpi": True, "openmp": True, "cuda": False, "slurm": True}


def test_draft_sample_repo_requires_human_confirmation_before_passing_validator(tmp_path: Path) -> None:
    """Drafting leaves license/AI gates false until human confirmation, then passes check_connector."""
    sample_repo = _write_files(
        tmp_path / "sample_c",
        {
            "LICENSE": "MIT License\nPermission is hereby granted, free of charge...",
            "README.md": "# Demo C Solver\n",
            "src/solver.c": '#include <stdio.h>\nint main(void) { printf("step=0 val=1.0\\n"); return 0; }\n',
        },
    )
    work_dir = tmp_path / "work" / "sample_c"
    connector_out = tmp_path / "connectors" / "sample_c" / "connector.yaml"
    progress_out = work_dir / "progress.md"

    rc = main(
        [
            "draft",
            "--repo",
            str(sample_repo),
            "--name",
            "sample_c",
            "--work-dir",
            str(work_dir),
            "--connector-out",
            str(connector_out),
            "--progress-out",
            str(progress_out),
        ]
    )
    assert rc == 0
    assert connector_out.is_file()
    assert progress_out.is_file()

    draft_data = yaml.safe_load(connector_out.read_text(encoding="utf-8"))
    assert draft_data["project"]["license"] == "MIT"
    assert draft_data["project"]["legacy_language"] == "c"
    assert draft_data["project"]["license_confirmed"] is False
    assert draft_data["project"]["ai_sharing_allowed"] is False
    assert isinstance(draft_data["verification"]["atol"], float)
    assert isinstance(draft_data["verification"]["rtol"], float)

    # Without human confirmation and golden output, check_connector must block progression.
    errors_before = validate_connector(connector_out, base_dir=tmp_path)
    assert any("license_confirmed" in err for err in errors_before)
    assert any("ai_sharing_allowed" in err for err in errors_before)
    assert any("golden_output_path" in err for err in errors_before)

    # Simulate human confirmation + captured golden baseline output.
    golden_file = work_dir / "tests" / "golden_output.txt"
    golden_file.parent.mkdir(parents=True, exist_ok=True)
    golden_file.write_text("step=0 val=1.0\n", encoding="utf-8")

    rc_confirmed = main(
        [
            "draft",
            "--repo",
            str(sample_repo),
            "--name",
            "sample_c",
            "--work-dir",
            str(work_dir),
            "--connector-out",
            str(connector_out),
            "--progress-out",
            str(progress_out),
            "--confirm-license",
        ]
    )
    assert rc_confirmed == 0
    assert validate_connector(connector_out, base_dir=tmp_path) == []

    progress_text = progress_out.read_text(encoding="utf-8")
    assert "sample_c" in progress_text
    assert "`c` -> `python`" in progress_text
    assert "`true`" in progress_text


def test_scan_cmake_cpp_cuda_unknown_license(tmp_path: Path) -> None:
    """Mixed C++/CUDA repo with CMake and no LICENSE reports UNKNOWN license and CUDA flags."""
    repo = _write_files(
        tmp_path / "gpu_app",
        {
            "CMakeLists.txt": "cmake_minimum_required(VERSION 3.20)\nproject(gpu_app LANGUAGES CXX CUDA)\n",
            "include/helper.h": "#pragma once\n",
            "src/main.cpp": "int main() { return 0; }\n",
            "src/kernel.cu": "__global__ void k(void) {}\n",
        },
    )

    scan = scan_repository(repo)
    assert scan["license_guess"] == "UNKNOWN"
    assert scan["legacy_language"] == "mixed"
    assert "CMakeLists.txt" in scan["build_files"]
    assert scan["parallelism"]["cuda"] is True


def test_scan_missing_path_fails_cleanly(tmp_path: Path) -> None:
    """Scanning a non-existent path returns non-zero exit code without crashing."""
    assert main(["scan", str(tmp_path / "missing_repo")]) == 1


def test_scan_json_emits_smart_recommendations_for_fortran_make_mpi(tmp_path: Path, capsys) -> None:
    """CLI scan --json emits smart build/run/sandbox/tolerance defaults and interactive questions."""
    repo = _write_files(
        tmp_path / "ocean_mpi",
        {
            "LICENSE": "MIT License\nPermission is hereby granted, free of charge...",
            "GNUmakefile": "FC=mpif90\nFFLAGS=-O2 -fopenmp\n",
            "job.slurm": "#!/bin/bash\n#SBATCH -N 2\nmpirun -np 4 ./ocean_mpi\n",
            "src/step.f90": "module step\n!$omp parallel\n!$omp end parallel\nend module step\n",
            "src/main.f90": "program main\nuse mpi\nend program main\n",
        },
    )

    assert main(["scan", str(repo), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["recommended_name"] == "ocean_mpi"
    assert payload["recommended_target_language"] == "python"
    assert payload["recommended_build_cmd"].startswith("make -C ")
    assert payload["recommended_run_cmd"].startswith("mpirun -np 2 ")
    assert payload["recommended_env"] == {"OMP_NUM_THREADS": "2"}
    assert payload["recommended_slurm_script"] == "job.slurm"
    assert payload["recommended_sandbox"]["backend"] == "docker"
    assert payload["recommended_sandbox"]["flag"] == "--sandbox"
    assert payload["recommended_tolerances"]["atol"] == 1.0e-5
    assert payload["recommended_tolerances"]["rtol"] == 1.0e-5
    assert payload["safety_gate"]["license_confirmed"] is False
    assert payload["safety_gate"]["ai_sharing_allowed"] is False

    questions = payload["onboarding_questions"]
    assert [q["id"] for q in questions] == [
        "license_and_ai_gate",
        "target_language",
        "build_and_run",
        "tolerances",
        "sandbox_mode",
    ]
    for q in questions:
        assert q["options"][0].startswith("(Recommended)")
        assert q["options"][0] == q["recommended"]
        assert len(q["options"]) == len(set(q["options"]))
    assert "Confirm MIT" in questions[0]["options"][0]


def test_scan_cmake_cpp_unknown_license_recommends_pause_and_cmake(tmp_path: Path, capsys) -> None:
    """CMake/C++ repo with no LICENSE recommends pausing license gate and emits cmake command."""
    repo = _write_files(
        tmp_path / "cfd_cmake",
        {
            "CMakeLists.txt": "cmake_minimum_required(VERSION 3.20)\nproject(cfd_cmake LANGUAGES CXX)\n",
            "src/main.cpp": "int main() { return 0; }\n",
        },
    )

    assert main(["scan", str(repo), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["legacy_language"] == "cpp"
    assert "cmake -S " in payload["recommended_build_cmd"]
    assert "build/cfd_cmake" in payload["recommended_run_cmd"]
    assert payload["recommended_tolerances"]["atol"] == 1.0e-6
    assert payload["safety_gate"]["license_confirmed"] is False
    assert payload["onboarding_questions"][0]["id"] == "license_and_ai_gate"
    assert payload["onboarding_questions"][0]["options"][0].startswith("(Recommended) Pause onboarding")
    tol_opts = payload["onboarding_questions"][3]["options"]
    assert sum("1.0e-06" in opt or "1.0e-6" in opt for opt in tol_opts) == 1


def test_scan_simple_c_and_draft_cli_tolerance_overrides(tmp_path: Path, capsys) -> None:
    """Simple C repo picks nested src/*.c build pattern, preserves gate defaults, and supports tolerance flags."""
    repo = _write_files(
        tmp_path / "simple_c",
        {
            "LICENSE": "BSD 3-Clause\nRedistribution and use in source and binary forms... neither the name...",
            "src/solver.c": '#include <stdio.h>\nint main(void) { printf("val=1.0\\n"); return 0; }\n',
        },
    )

    assert main(["scan", str(repo), "--json"]) == 0
    scan_data = json.loads(capsys.readouterr().out)
    assert scan_data["legacy_language"] == "c"
    assert scan_data["license_guess"] == "BSD-3-Clause"
    assert "/src/*.c" in scan_data["recommended_build_cmd"]
    assert scan_data["recommended_tolerances"]["atol"] == 1.0e-6
    assert scan_data["safety_gate"]["license_confirmed"] is False
    assert scan_data["safety_gate"]["ai_sharing_allowed"] is False

    work_dir = tmp_path / "work" / "simple_c"
    conn_out = tmp_path / "connectors" / "simple_c" / "connector.yaml"
    prog_out = work_dir / "progress.md"
    golden = work_dir / "tests" / "golden_output.txt"
    golden.parent.mkdir(parents=True, exist_ok=True)
    golden.write_text("val=1.0\n", encoding="utf-8")

    # Never confirm license automatically; custom tolerances apply cleanly once human confirms.
    assert (
        main(
            [
                "draft",
                "--repo",
                str(repo),
                "--name",
                "simple_c",
                "--work-dir",
                str(work_dir),
                "--connector-out",
                str(conn_out),
                "--progress-out",
                str(prog_out),
                "--atol",
                "1.0e-5",
                "--rtol",
                "1.0e-5",
            ]
        )
        == 0
    )
    unconfirmed = yaml.safe_load(conn_out.read_text(encoding="utf-8"))
    assert unconfirmed["project"]["license_confirmed"] is False
    assert unconfirmed["project"]["ai_sharing_allowed"] is False
    assert unconfirmed["verification"]["atol"] == 1.0e-5

    assert (
        main(
            [
                "draft",
                "--repo",
                str(repo),
                "--name",
                "simple_c",
                "--work-dir",
                str(work_dir),
                "--connector-out",
                str(conn_out),
                "--progress-out",
                str(prog_out),
                "--atol",
                "1.0e-5",
                "--rtol",
                "1.0e-5",
                "--confirm-license",
            ]
        )
        == 0
    )
    assert validate_connector(conn_out, base_dir=tmp_path) == []
