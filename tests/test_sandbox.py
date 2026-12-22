"""Unit and integration tests for tools/sandbox_run.py and verify.py --sandbox."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import sandbox_run, verify  # noqa: E402


def test_windows_to_wsl_path_handles_drive_and_spaces() -> None:
    """Windows paths with spaces and backslashes must convert cleanly to /mnt/<drive>/..."""
    wsl_path = sandbox_run.windows_to_wsl_path(
        r"C:\Users\Chandra Kanth Pogula\Desktop\HPC\AMOHC_Platform"
    )
    assert wsl_path == "/mnt/c/Users/Chandra Kanth Pogula/Desktop/HPC/AMOHC_Platform"


def test_build_container_command_enforces_ro_legacy_and_isolation(tmp_path: Path) -> None:
    """Container commands must enforce non-root, no network, and :ro legacy mount."""
    legacy_file = tmp_path / "examples" / "heat1d_c" / "legacy" / "heat1d.c"
    legacy_file.parent.mkdir(parents=True)
    legacy_file.write_text("int main(void) { return 0; }\n", encoding="utf-8")

    workdir = tmp_path / "examples" / "heat1d_c"
    cmd = sandbox_run.build_container_command(
        "docker",
        "gcc legacy/heat1d.c -o heat1d.out",
        workspace_root=tmp_path,
        working_dir=workdir,
        legacy_path=legacy_file,
        container_name="amohc-test",
    )

    assert cmd[:4] == ["docker", "run", "--rm", "--name"]
    assert "amohc-test" in cmd
    assert "--network=none" in cmd
    assert "--user" in cmd
    user_val = cmd[cmd.index("--user") + 1]
    assert user_val not in ("root", "0", "0:0")
    assert "-e" in cmd and "HOME=/tmp" in cmd
    assert f"{tmp_path.resolve()}:/workspace" in cmd
    assert f"{legacy_file.resolve()}:/workspace/examples/heat1d_c/legacy/heat1d.c:ro" in cmd
    assert "/workspace/examples/heat1d_c" in cmd
    assert cmd[-3:] == ["/bin/sh", "-lc", "gcc legacy/heat1d.c -o heat1d.out"]


def test_build_container_command_mounts_external_legacy_ro(tmp_path: Path) -> None:
    """External legacy paths outside workspace_root must mount read-only at /legacy_ro."""
    ws = tmp_path / "ws"
    ws.mkdir()
    ext_legacy = tmp_path / "external_solver"
    ext_legacy.mkdir()

    cmd = sandbox_run.build_container_command(
        "podman",
        "make",
        workspace_root=ws,
        working_dir=ws,
        legacy_path=ext_legacy,
    )
    assert cmd[0] == "podman"
    assert f"{ext_legacy.resolve()}:/legacy_ro:ro" in cmd


def test_resolve_backend_priority_and_strict_mode(monkeypatch) -> None:
    """Auto backend picks docker -> podman -> wsl and blocks wsl when require_container=True."""
    monkeypatch.setattr(sandbox_run, "_docker_like_available", lambda eng: eng == "podman")
    monkeypatch.setattr(sandbox_run, "_wsl_distro_available", lambda: True)
    assert sandbox_run.resolve_backend("auto") == "podman"

    monkeypatch.setattr(sandbox_run, "_docker_like_available", lambda _eng: False)
    assert sandbox_run.resolve_backend("auto") == "wsl"

    with pytest.raises(RuntimeError, match="No container sandbox runtime found"):
        sandbox_run.resolve_backend("auto", require_container=True)
    with pytest.raises(RuntimeError, match="Strict container isolation"):
        sandbox_run.resolve_backend("wsl", require_container=True)


def test_run_in_sandbox_cleans_up_container_on_timeout(monkeypatch, tmp_path: Path) -> None:
    """When a container times out, docker/podman rm -f must clean up the orphan container."""
    monkeypatch.setattr(sandbox_run, "resolve_backend", lambda *_a, **_kw: "docker")
    calls: list[list[str]] = []

    def fake_run(argv, **_kwargs):
        calls.append(argv)
        if argv[1] == "run":
            raise subprocess.TimeoutExpired(cmd=argv, timeout=0.5)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(sandbox_run.subprocess, "run", fake_run)
    result = sandbox_run.run_in_sandbox(
        "sleep 10",
        workspace_root=tmp_path,
        backend="docker",
        timeout_seconds=0.5,
    )

    assert result.timed_out is True
    assert result.returncode == 124
    assert result.backend == "docker"
    assert len(calls) == 2
    assert calls[1][:3] == ["docker", "rm", "-f"]


def _write_sandbox_connector(tmp_path: Path) -> Path:
    legacy = tmp_path / "legacy" / "prog.c"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("int main(void) { return 0; }\n", encoding="utf-8")

    golden = tmp_path / "golden.txt"
    golden.write_text("1.0 2.0\n", encoding="utf-8")

    cfg = {
        "project": {
            "name": "sb_demo",
            "legacy_language": "c",
            "target_language": "python",
            "legacy_path": str(legacy),
            "modern_output_path": str(tmp_path / "modern"),
            "license": "MIT",
            "license_confirmed": True,
            "ai_sharing_allowed": True,
        },
        "execution": {
            "working_dir": str(tmp_path),
            "legacy_build_cmd": "gcc legacy/prog.c -o prog.out",
            "legacy_run_cmd": "./prog.out",
            "modern_build_cmd": "",
            "modern_run_cmd": "python modern/prog.py",
            "timeout_seconds": 5,
        },
        "verification": {
            "golden_output_path": str(golden),
            "actual_output_path": "stdout",
            "atol": 1.0e-6,
            "rtol": 1.0e-6,
            "benchmark_runs": 2,
        },
    }
    path = tmp_path / "connector.yaml"
    path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    return path


def test_verify_sandbox_pass_nan_and_timeout(monkeypatch, tmp_path: Path, capsys) -> None:
    """verify.py --sandbox must propagate PASS, NaN FAIL, and timeout FAIL cleanly."""
    connector = _write_sandbox_connector(tmp_path)

    # 1. Clean PASS inside mocked docker sandbox
    monkeypatch.setattr(
        verify,
        "run_in_sandbox",
        lambda *_a, **_kw: sandbox_run.SandboxResult(0, "1.0 2.0\n", "", 0.01, "docker", False),
    )
    assert verify.main(["--sandbox", "--sandbox-backend", "docker", str(connector)]) == 0
    out = capsys.readouterr().out
    assert "PASS:" in out
    assert "sandbox=docker" in out

    # 2. NaN inside sandbox -> FAIL
    monkeypatch.setattr(
        verify,
        "run_in_sandbox",
        lambda *_a, **_kw: sandbox_run.SandboxResult(0, "1.0 NaN\n", "", 0.01, "docker", False),
    )
    assert verify.main(["--sandbox", str(connector)]) == 1
    assert "Non-finite value (NaN)" in capsys.readouterr().out

    # 3. Timeout inside sandbox -> FAIL
    monkeypatch.setattr(
        verify,
        "run_in_sandbox",
        lambda *_a, **_kw: sandbox_run.SandboxResult(124, "", "", 5.0, "docker", True),
    )
    assert verify.main(["--sandbox", str(connector)]) == 1
    assert "timed out" in capsys.readouterr().out.lower()


def test_live_wsl_bridge_command_if_available() -> None:
    """Smoke-test real WSL 2 execution when running on Windows with a WSL distro."""
    if not sandbox_run._wsl_distro_available():
        pytest.skip("WSL Linux distribution not available on this host")

    res = sandbox_run.run_in_sandbox(
        "echo wsl_bridge_ok",
        workspace_root=REPO_ROOT,
        backend="wsl",
        timeout_seconds=15,
    )
    assert res.returncode == 0
    assert res.backend == "wsl"
    assert "wsl_bridge_ok" in res.stdout


def test_sandbox_commands_forward_env(tmp_path: Path) -> None:
    """Container and WSL commands must forward execution.env variables cleanly."""
    container_cmd = sandbox_run.build_container_command(
        "docker",
        "./app",
        workspace_root=tmp_path,
        working_dir=tmp_path,
        env={"OMP_NUM_THREADS": "4"},
    )
    assert "OMP_NUM_THREADS=4" in container_cmd

    wsl_cmd = sandbox_run.build_wsl_command(
        "./app",
        tmp_path,
        env={"OMP_NUM_THREADS": "4"},
    )
    assert wsl_cmd[:3] == ["wsl", "-e", "bash"]
    assert "export OMP_NUM_THREADS=4 && ./app" in wsl_cmd[-1]


def test_sandbox_exposes_amohc_legacy_dir_and_stages_safely(tmp_path: Path, monkeypatch) -> None:
    """Containers expose AMOHC_LEGACY_DIR and stage_legacy_source copies read-only repos safely."""
    ws = tmp_path / "ws"
    ws.mkdir()
    ext_legacy = tmp_path / "external_solver"
    (ext_legacy / ".git").mkdir(parents=True)
    (ext_legacy / ".git" / "config").write_text("secret", encoding="utf-8")
    (ext_legacy / "Makefile").write_text("all:\n\techo ok\n", encoding="utf-8")
    (ext_legacy / "solver.f90").write_text("program s\nend program s\n", encoding="utf-8")

    cmd = sandbox_run.build_container_command(
        "docker",
        "make",
        workspace_root=ws,
        working_dir=ws,
        legacy_path=ext_legacy,
    )
    assert "AMOHC_LEGACY_DIR=/legacy_ro" in cmd

    staged = sandbox_run.stage_legacy_source(
        ext_legacy,
        ws / "work" / "proj" / "legacy_build",
        workspace_root=ws,
    )
    assert (staged / "Makefile").is_file()
    assert (staged / "solver.f90").is_file()
    assert not (staged / ".git").exists()

    with pytest.raises(ValueError, match="read-only legacy_path"):
        sandbox_run.stage_legacy_source(ext_legacy, ext_legacy / "sub_build", workspace_root=tmp_path)

    with pytest.raises(ValueError, match="inside workspace"):
        sandbox_run.stage_legacy_source(ext_legacy, tmp_path / "escape_build", workspace_root=ws)

    # verify._run_shell_command forwards AMOHC_LEGACY_DIR automatically for WSL
    captured: dict[str, object] = {}
    monkeypatch.setattr(verify, "resolve_backend", lambda _b: "wsl")
    monkeypatch.setattr(
        verify,
        "run_in_sandbox",
        lambda _cmd, **kw: (captured.update(kw) or sandbox_run.SandboxResult(0, "ok", "", 0.01, "wsl", False)),
    )
    res, err = verify._run_shell_command(
        "echo $AMOHC_LEGACY_DIR",
        ws,
        10.0,
        "test",
        workspace_root=ws,
        sandbox_backend="wsl",
        legacy_path=ext_legacy,
    )
    assert err is None and res is not None
    assert "AMOHC_LEGACY_DIR" in (captured.get("env") or {})


def test_linux_podman_keep_id_daemon_check_and_missing_image_autobuild(monkeypatch, tmp_path: Path) -> None:
    """Linux/macOS fixes: daemon check, rootless podman --userns=keep-id, and auto-build on missing image."""
    # 1. Stopped daemon with CLI present raises actionable message
    monkeypatch.setattr(sandbox_run.shutil, "which", lambda eng: "/usr/bin/docker" if eng == "docker" else None)
    monkeypatch.setattr(
        sandbox_run.subprocess,
        "run",
        lambda *_a, **_kw: subprocess.CompletedProcess([], 1, "", "Cannot connect to the Docker daemon"),
    )
    assert sandbox_run._docker_like_available("docker") is False
    with pytest.raises(RuntimeError, match="daemon/service is not running"):
        sandbox_run.resolve_backend("docker")

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sandbox_run, "_wsl_distro_available", lambda: False)
    with pytest.raises(RuntimeError, match="omit --sandbox"):
        sandbox_run.resolve_backend("auto")

    # 2. Rootless Podman on Linux adds --userns=keep-id and temp env vars
    monkeypatch.setattr(sandbox_run, "_container_user_spec", lambda: "1001:1001")
    pod_cmd = sandbox_run.build_container_command("podman", "./app", workspace_root=tmp_path, working_dir=tmp_path)
    assert "--userns=keep-id" in pod_cmd
    assert "TMPDIR=/tmp" in pod_cmd
    assert "OMPI_MCA_orte_tmpdir_base=/tmp" in pod_cmd

    # 3. Auto-builds DEFAULT_IMAGE when container run reports missing local image
    (tmp_path / "docker").mkdir()
    (tmp_path / "docker" / "Dockerfile.sandbox").write_text("FROM python:3.12-slim\n", encoding="utf-8")
    monkeypatch.setattr(sandbox_run, "resolve_backend", lambda *_a, **_kw: "docker")

    attempts = {"run": 0, "build": 0}

    def fake_build(_ws, *, engine="docker", image=sandbox_run.DEFAULT_IMAGE, dockerfile=None):
        attempts["build"] += 1
        return subprocess.CompletedProcess([engine, "build"], 0, "built", "")

    def fake_run(argv, **_kw):
        attempts["run"] += 1
        if attempts["run"] == 1:
            return subprocess.CompletedProcess(argv, 125, "", "Unable to find image 'amohc-sandbox:latest' locally")
        return subprocess.CompletedProcess(argv, 0, "ok\n", "")

    monkeypatch.setattr(sandbox_run, "build_image", fake_build)
    monkeypatch.setattr(sandbox_run.subprocess, "run", fake_run)
    res = sandbox_run.run_in_sandbox("echo ok", workspace_root=tmp_path, backend="docker")
    assert res.returncode == 0
    assert attempts == {"run": 2, "build": 1}


