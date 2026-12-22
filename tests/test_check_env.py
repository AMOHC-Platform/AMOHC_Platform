"""Unit tests for tools/check_env.py one-shot preflight probes."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import check_env  # noqa: E402


def test_parse_posix_probe_output_extracts_tools_libs_and_python() -> None:
    """_parse_posix_probe_output parses compilers, libs, sudo state, and python packages."""
    raw = "\n".join(
        [
            "SUDO_NOPASS=0",
            "PY_EXE=/usr/bin/python3",
            "TOOL:gcc=/usr/bin/gcc",
            "TOOL:gfortran=/usr/bin/gfortran",
            "TOOL:mpif90=",
            "LIB:mpi=0",
            "LIB:fftw3=0",
            "LIB:blas=1",
            "PY_JSON_BEGIN",
            json.dumps(
                {
                    "python": "3.12.3",
                    "executable": "/usr/bin/python3",
                    "packages": {
                        "numpy": {"available": True, "version": "2.1.0", "error": None, "blocked_by_policy": False},
                        "jax": {"available": False, "version": None, "error": "No module named 'jax'", "blocked_by_policy": False},
                        "pip": {"available": False, "version": None, "error": "not installed", "blocked_by_policy": False},
                        "venv": {"available": False, "version": None, "error": "not installed", "blocked_by_policy": False},
                    },
                }
            ),
            "PY_JSON_END",
        ]
    )
    parsed = check_env._parse_posix_probe_output(raw)
    assert parsed["sudo_noninteractive"] is False
    assert parsed["tools"]["gcc"] is True
    assert parsed["tools"]["mpif90"] is False
    assert parsed["libraries"]["blas"] is True
    assert parsed["libraries"]["mpi"] is False
    assert parsed["python"]["packages"]["numpy"]["available"] is True
    assert parsed["python"]["packages"]["jax"]["available"] is False


def test_probe_environment_detects_policy_blocked_jax_and_emits_single_wsl_fix(monkeypatch) -> None:
    """Blocked host JAX + missing WSL MPI/FFTW yields single apt+venv fix and runnable fallback."""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        check_env,
        "_probe_native_host",
        lambda _t: {
            "platform": "win32",
            "machine": "AMD64",
            "sudo_noninteractive": False,
            "tools": {"gcc": False, "gfortran": False},
            "tool_paths": {},
            "libraries": {},
            "python": {
                "python": "3.13.0",
                "executable": "python.exe",
                "packages": {
                    "numpy": {"available": True, "version": "2.0.0", "error": None, "blocked_by_policy": False},
                    "scipy": {"available": False, "version": None, "error": "not installed", "blocked_by_policy": False},
                    "jax": {
                        "available": False,
                        "version": None,
                        "error": "ImportError: DLL load failed while importing _jax: An Application Control policy has blocked this file.",
                        "blocked_by_policy": True,
                    },
                    "torch": {"available": False, "version": None, "error": "not installed", "blocked_by_policy": False},
                    "mpi4py": {"available": False, "version": None, "error": "not installed", "blocked_by_policy": False},
                },
            },
        },
    )
    monkeypatch.setattr(
        check_env,
        "_probe_container_engine",
        lambda eng, _img, _t: {"installed": False, "daemon_running": False, "image_ready": False, "detail": f"{eng} missing"},
    )
    monkeypatch.setattr(
        check_env,
        "_probe_wsl",
        lambda _t: {
            "available": True,
            "sudo_noninteractive": False,
            "tools": {"gcc": True, "gfortran": True, "make": True, "mpif90": False},
            "libraries": {"mpi": False, "fftw3": False, "blas": False, "lapack": False},
            "python": {
                "python": "3.12.0",
                "packages": {
                    "numpy": {"available": True, "version": "2.2.0", "error": None, "blocked_by_policy": False},
                    "scipy": {"available": False, "version": None, "error": "not installed", "blocked_by_policy": False},
                    "jax": {"available": False, "version": None, "error": "No module named 'jax'", "blocked_by_policy": False},
                    "pip": {"available": False, "version": None, "error": "not installed", "blocked_by_policy": False},
                    "venv": {"available": False, "version": None, "error": "not installed", "blocked_by_policy": False},
                },
            },
        },
    )

    payload = check_env.probe_environment(deps=["openmpi", "fftw3", "blas", "lapack"], target="python-jax")
    assert payload["recommended_sandbox_backend"] == "wsl"
    assert payload["recommended_target_language"] == "python-numpy"
    assert payload["python_frameworks"]["jax"]["host_blocked_by_policy"] is True
    assert payload["ready"] is False
    assert any(b["id"] == "python-jax-unavailable" for b in payload["blockers"])
    assert any(b["id"] == "wsl-missing-toolchain" for b in payload["blockers"])
    joined_setup = "\n".join(payload["setup_commands"])
    assert "openmpi-bin libopenmpi-dev libfftw3-dev libblas-dev liblapack-dev python3-pip python3-venv" in joined_setup
    assert "venv" in joined_setup


def test_probe_environment_prefers_docker_zero_sudo_build_when_daemon_running(monkeypatch) -> None:
    """When Docker daemon is running cleanly, check_env recommends docker build without sudo."""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        check_env,
        "_probe_native_host",
        lambda _t: {
            "platform": "win32",
            "machine": "AMD64",
            "sudo_noninteractive": False,
            "tools": {},
            "tool_paths": {},
            "libraries": {},
            "python": {"python": "3.13.0", "packages": {"numpy": {"available": True, "blocked_by_policy": False}}},
        },
    )
    monkeypatch.setattr(
        check_env,
        "_probe_container_engine",
        lambda eng, _img, _t: (
            {"installed": True, "daemon_running": True, "image_ready": False, "detail": "27.0"}
            if eng == "docker"
            else {"installed": False, "daemon_running": False, "image_ready": False, "detail": "missing"}
        ),
    )
    monkeypatch.setattr(check_env, "_probe_wsl", lambda _t: {"available": True, "tools": {}, "libraries": {}, "python": {"packages": {}}})

    payload = check_env.probe_environment(deps=["mpi", "fftw3"])
    assert payload["recommended_sandbox_backend"] == "docker"
    assert payload["recommended_target_language"] == "python-numpy-scipy"
    assert payload["setup_commands"] == ["python tools/sandbox_run.py --build-image --backend docker"]


def test_check_env_cli_strict_bootstrap_and_legacy_guard(tmp_path: Path, monkeypatch, capsys) -> None:
    """CLI emits compliant _template JSON, honors --strict exit 1, and blocks writes inside legacy_path."""
    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()
    modern_dir = tmp_path / "modern"
    modern_dir.mkdir()
    golden = tmp_path / "golden.txt"
    golden.write_text("1.0\n", encoding="utf-8")
    connector = tmp_path / "connector.yaml"
    connector.write_text(
        yaml.safe_dump(
            {
                "project": {
                    "name": "demo_env",
                    "legacy_language": "fortran",
                    "target_language": "python-jax",
                    "legacy_path": str(legacy_dir),
                    "modern_output_path": str(modern_dir),
                    "license_confirmed": True,
                    "ai_sharing_allowed": True,
                },
                "execution": {
                    "working_dir": str(tmp_path),
                    "legacy_run_cmd": "./old",
                    "modern_run_cmd": "python new.py",
                    "timeout_seconds": 10,
                },
                "verification": {
                    "golden_output_path": str(golden),
                    "actual_output_path": "stdout",
                    "atol": 1.0e-6,
                    "rtol": 1.0e-6,
                    "benchmark_runs": 1,
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        check_env,
        "probe_environment",
        lambda **_kw: {
            "recommended_sandbox_backend": "wsl",
            "recommended_target_language": "python-numpy",
            "ready": False,
            "blockers": [{"id": "b1", "component": "x", "target": "jax", "message": "JAX blocked", "fix_command": "pip install jax"}],
            "setup_commands": ["In WSL terminal run: sudo apt-get update && sudo apt-get install -y openmpi-bin"],
            "python_frameworks": {},
        },
    )

    # Strict exit 1 when blockers present
    assert check_env.main(["--connector", str(connector), "--strict", "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "FAIL"
    assert out["exit_code"] == 1

    # Refuses writing bootstrap script inside legacy_path
    monkeypatch.chdir(tmp_path)
    assert check_env.main(["--connector", str(connector), "--write-bootstrap", str(legacy_dir / "setup.sh"), "--json"]) == 1
    assert "legacy_path" in json.loads(capsys.readouterr().out)["message"]

    # Non-strict writes clean bootstrap script in workspace and exits 0
    boot = tmp_path / "work" / "setup_env.sh"
    assert check_env.main(["--connector", str(connector), "--write-bootstrap", str(boot), "--json"]) == 0
    pass_payload = json.loads(capsys.readouterr().out)
    assert pass_payload["status"] == "PASS"
    assert boot.is_file()
    assert "sudo apt-get install -y openmpi-bin" in boot.read_text(encoding="utf-8")


def test_check_env_real_cli_smoke() -> None:
    """Running tools/check_env.py --json live returns valid schema 1.0 JSON without hanging."""
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "check_env.py"), "--deps", "mpi,fftw3,blas,lapack", "--json"],
        capture_output=True,
        text=True,
        timeout=25,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["schema_version"] == "1.0"
    assert payload["tool"] == "check_env.py"
    assert payload["data"]["recommended_sandbox_backend"] in {"docker", "podman", "wsl", "local"}
    assert "numpy" in payload["data"]["python_frameworks"]


def test_check_env_macos_brew_and_fedora_dnf_package_suggestions(monkeypatch) -> None:
    """check_env emits brew commands on macOS and dnf commands on Fedora/RHEL Linux."""
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(check_env.shutil, "which", lambda cmd: "/opt/homebrew/bin/brew" if cmd == "brew" else None)
    monkeypatch.setattr(
        check_env,
        "_probe_container_engine",
        lambda eng, _img, _t: {"installed": False, "daemon_running": False, "image_ready": False, "detail": f"{eng} missing"},
    )
    monkeypatch.setattr(check_env, "_probe_wsl", lambda _t: {"available": False, "reason": "not windows"})
    monkeypatch.setattr(
        check_env,
        "_probe_native_host",
        lambda _t: {
            "platform": "darwin",
            "os_uname": "Darwin",
            "package_manager": "brew",
            "machine": "arm64",
            "sudo_noninteractive": False,
            "tools": {"gcc": False, "mpif90": False},
            "tool_paths": {},
            "libraries": {"mpi": False, "fftw3": False, "blas": True, "lapack": True},
            "python": {"python": "3.12.0", "packages": {"numpy": {"available": True, "blocked_by_policy": False}}},
        },
    )
    mac_payload = check_env.probe_environment(deps=["mpi", "fftw3", "blas"])
    assert mac_payload["recommended_sandbox_backend"] == "local"
    assert mac_payload["setup_commands"] == ["brew install open-mpi fftw"]

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(
        check_env,
        "_probe_native_host",
        lambda _t: {
            "platform": "linux",
            "os_uname": "Linux",
            "package_manager": "dnf",
            "machine": "x86_64",
            "sudo_noninteractive": False,
            "tools": {"gfortran": False, "mpif90": False},
            "tool_paths": {},
            "libraries": {"mpi": False},
            "python": {"python": "3.12.0", "packages": {"numpy": {"available": True, "blocked_by_policy": False}}},
        },
    )
    dnf_payload = check_env.probe_environment(deps=["gfortran", "mpi"])
    assert dnf_payload["recommended_sandbox_backend"] == "local"
    assert dnf_payload["setup_commands"] == ["sudo dnf install -y gcc-gfortran openmpi-devel"]

