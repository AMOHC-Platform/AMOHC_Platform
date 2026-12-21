"""Integration tests for upgraded onboarding preflight, out-of-tree drafting, and sandbox image packages."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import check_env, setup_adapter  # noqa: E402


def _create_hpc_repo(base: Path) -> Path:
    repo = base / "ext_spectral_solver"
    (repo / "src").mkdir(parents=True)
    (repo / "tutorials" / "case01").mkdir(parents=True)
    (repo / "LICENSE").write_text("MIT License\nPermission is hereby granted, free of charge.\n", encoding="utf-8")
    (repo / "Makefile").write_text(
        "ARCH ?= gcc-linux\n"
        "CODE ?= STD_CODE\n"
        "HDF5IO ?= no\n"
        "FC = mpif90\n"
        "LIBS = -lfftw3 -lblas -llapack\n"
        "all:\n\t$(FC) -O2 src/main.f90 -o solver $(LIBS)\n",
        encoding="utf-8",
    )
    (repo / "make.arch.gcc-linux").write_text("FC = mpif90\nFFTW_INC = /usr/include\n", encoding="utf-8")
    (repo / ".gitlab-ci.yml").write_text(
        "test:\n  script:\n    - make ARCH=gcc-linux CODE=STD_CODE HDF5IO=no\n    - bash validate_case.sh\n",
        encoding="utf-8",
    )
    (repo / "validate_case.sh").write_text("#!/usr/bin/env bash\nmpirun -np 2 ./solver tutorials/case01/solver.in\n", encoding="utf-8")
    (repo / "tutorials" / "case01" / "solver.in").write_text("nsteps = 10\n", encoding="utf-8")
    (repo / "src" / "main.f90").write_text(
        "program spectral_solver\n"
        "  use mpi\n"
        "  print *, 1.0d0\n"
        "end program spectral_solver\n",
        encoding="utf-8",
    )
    return repo


def test_setup_adapter_scan_discovers_libraries_ci_arch_and_out_of_tree(tmp_path: Path, monkeypatch, capsys) -> None:
    """scan --probe-env --json extracts MPI/FFTW/BLAS/LAPACK, arch/CI clues, and live toolchain advice."""
    repo = _create_hpc_repo(tmp_path)

    monkeypatch.setattr(
        check_env,
        "probe_environment",
        lambda **_kw: {
            "recommended_sandbox_backend": "wsl",
            "recommended_target_language": "python-numpy",
            "target_options": [
                {"value": "python-numpy", "label": "python-numpy (Recommended — ready in sandbox/host without extra setup)", "ready": True},
                {"value": "python-jax", "label": "python-jax (requires runnable JAX runtime on WSL or non-blocked host)", "ready": False},
            ],
            "ready": False,
            "blockers": [
                {
                    "id": "wsl-missing-toolchain",
                    "component": "system_dependencies",
                    "target": "mpi, fftw3",
                    "message": "Missing wsl package(s): openmpi-bin libopenmpi-dev libfftw3-dev",
                    "fix_command": "In WSL terminal run: sudo apt-get update && sudo apt-get install -y openmpi-bin libopenmpi-dev libfftw3-dev",
                }
            ],
            "setup_commands": [
                "In WSL terminal run: sudo apt-get update && sudo apt-get install -y openmpi-bin libopenmpi-dev libfftw3-dev"
            ],
            "python_frameworks": {},
        },
    )

    rc = setup_adapter.main(["scan", str(repo), "--probe-env", "--target", "python-jax", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["build_strategy"] == "out_of_tree_copy"
    assert {"mpi", "fftw3", "blas", "lapack", "make"}.issubset(set(payload["detected_libraries"]))
    assert "make.arch.gcc-linux" in payload["config_include_files"]
    assert ".gitlab-ci.yml" in payload["ci_container_files"]
    assert "validate_case.sh" in payload["validation_scripts"]
    assert "tutorials/case01/solver.in" in payload["sample_inputs"]
    assert any(flag.startswith("ARCH=") for flag in payload["detected_build_flags"])
    assert "AMOHC_LEGACY_DIR" in payload["recommended_out_of_tree_build_cmd"]
    assert "legacy_build" in payload["recommended_out_of_tree_build_cmd"]
    assert payload["recommended_sandbox"]["backend"] == "wsl"
    assert payload["recommended_python_stack"] == "python-numpy"
    assert len(payload["setup_commands"]) == 1


def test_setup_adapter_draft_out_of_tree_and_bootstrap_script(tmp_path: Path, monkeypatch) -> None:
    """draft --out-of-tree --probe-env emits $AMOHC_LEGACY_DIR build cmd, python3/python stack cmd, and setup_env.sh."""
    repo = _create_hpc_repo(tmp_path)
    work_dir = tmp_path / "work" / "ext_spectral"
    conn_out = tmp_path / "connectors" / "ext_spectral" / "connector.yaml"
    prog_out = work_dir / "progress.md"

    monkeypatch.setattr(
        check_env,
        "probe_environment",
        lambda **_kw: {
            "recommended_sandbox_backend": "docker",
            "recommended_target_language": "python-numpy-scipy",
            "target_options": [],
            "ready": False,
            "blockers": [{"id": "docker-image-unbuilt", "component": "sandbox_image", "target": "docker", "message": "build image", "fix_command": "python tools/sandbox_run.py --build-image --backend docker"}],
            "setup_commands": ["python tools/sandbox_run.py --build-image --backend docker"],
        },
    )

    rc = setup_adapter.main(
        [
            "draft",
            "--repo",
            str(repo),
            "--name",
            "ext_spectral",
            "--target-language",
            "python-numpy-scipy",
            "--work-dir",
            str(work_dir),
            "--connector-out",
            str(conn_out),
            "--progress-out",
            str(prog_out),
            "--out-of-tree",
            "--probe-env",
            "--confirm-license",
        ]
    )
    assert rc == 0

    cfg = yaml.safe_load(conn_out.read_text(encoding="utf-8"))
    assert cfg["project"]["license_confirmed"] is True
    assert "AMOHC_LEGACY_DIR" in cfg["execution"]["legacy_build_cmd"]
    assert "make -C" in cfg["execution"]["legacy_build_cmd"]
    assert cfg["execution"]["modern_run_cmd"].startswith("python ")
    assert "main.py" in cfg["execution"]["modern_run_cmd"]

    boot = work_dir / "setup_env.sh"
    assert boot.is_file()
    assert "tools/sandbox_run.py --build-image --backend docker" in boot.read_text(encoding="utf-8")

    prog_text = prog_out.read_text(encoding="utf-8")
    assert "Onboarding Preflight & Build Clues" in prog_text
    assert "fftw3" in prog_text


def test_dockerfile_sandbox_bundles_standard_hpc_libraries() -> None:
    """docker/Dockerfile.sandbox must include standard MPI, FFTW3, BLAS/LAPACK, CMake, and SciPy deps."""
    df = (REPO_ROOT / "docker" / "Dockerfile.sandbox").read_text(encoding="utf-8")
    for pkg in (
        "build-essential",
        "gfortran",
        "cmake",
        "pkg-config",
        "openmpi-bin",
        "libopenmpi-dev",
        "libfftw3-dev",
        "libblas-dev",
        "liblapack-dev",
        "scipy",
        "OMPI_ALLOW_RUN_AS_ROOT=1",
    ):
        assert pkg in df
