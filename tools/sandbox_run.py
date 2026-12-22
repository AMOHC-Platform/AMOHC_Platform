"""Host-independent sandbox command runner (Docker, Podman, and WSL 2 bridge)."""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

DEFAULT_IMAGE = "amohc-sandbox:latest"
CONTAINER_BACKENDS = ("docker", "podman")
ALL_BACKENDS = ("auto", "docker", "podman", "wsl")


@dataclass(frozen=True)
class SandboxResult:
    """Captured result from executing a command inside a sandbox backend."""

    returncode: int
    stdout: str
    stderr: str
    elapsed_seconds: float
    backend: str
    timed_out: bool = False


def windows_to_wsl_path(path: Path | str) -> str:
    """Convert a Windows path (e.g., C:\\Users\\name) to a WSL /mnt/c/... path."""
    raw = str(path)
    match = re.match(r"^([A-Za-z]):[\\/](.*)$", raw)
    if match:
        drive = match.group(1).lower()
        rest = match.group(2).replace("\\", "/")
        return f"/mnt/{drive}/{rest}" if rest else f"/mnt/{drive}"
    resolved = Path(raw).resolve()
    raw_resolved = str(resolved)
    match_resolved = re.match(r"^([A-Za-z]):[\\/](.*)$", raw_resolved)
    if match_resolved:
        drive = match_resolved.group(1).lower()
        rest = match_resolved.group(2).replace("\\", "/")
        return f"/mnt/{drive}/{rest}" if rest else f"/mnt/{drive}"
    return resolved.as_posix()


def _docker_like_available(engine: str) -> bool:
    """Return True only when the container CLI is installed AND its daemon responds."""
    exe = shutil.which(engine)
    if exe is None:
        return False
    try:
        probe = subprocess.run(
            [exe, "info"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return probe.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _stopped_container_clis() -> list[str]:
    """Return container engine names whose CLI exists on PATH while daemon is unreachable."""
    stopped: list[str] = []
    for engine in CONTAINER_BACKENDS:
        if shutil.which(engine) is not None and not _docker_like_available(engine):
            stopped.append(engine)
    return stopped


def _wsl_distro_available() -> bool:
    if sys.platform != "win32" or shutil.which("wsl") is None:
        return False
    try:
        probe = subprocess.run(
            ["wsl", "-l", "-q"],
            capture_output=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if probe.returncode != 0:
        return False
    # wsl -l -q outputs UTF-16LE on Windows; strip nulls and check for any distro name.
    decoded = probe.stdout.decode("utf-16-le", errors="ignore").replace("\x00", "").strip()
    if not decoded:
        decoded = probe.stdout.decode("utf-8", errors="ignore").strip()
    return bool(decoded)


def resolve_backend(requested: str = "auto", require_container: bool = False) -> str:
    """Pick an available sandbox backend or raise ValueError if none is usable."""
    backend = requested.strip().lower()
    if backend not in ALL_BACKENDS:
        raise ValueError(f"Unsupported sandbox backend '{requested}'. Choose from: {', '.join(ALL_BACKENDS)}")

    if backend in CONTAINER_BACKENDS:
        if not _docker_like_available(backend):
            if shutil.which(backend) is not None:
                raise RuntimeError(
                    f"Sandbox backend '{backend}' CLI is installed, but its daemon/service is not running. "
                    f"Start {backend} (e.g. Docker Desktop / dockerd / rootless service), "
                    "use another backend, or omit --sandbox on Linux/macOS to run natively."
                )
            raise RuntimeError(
                f"Sandbox backend '{backend}' requested, but `{backend}` CLI was not found on PATH."
            )
        return backend

    if backend == "wsl":
        if require_container:
            raise RuntimeError("Strict container isolation requested, which `wsl` backend does not provide.")
        if not _wsl_distro_available():
            raise RuntimeError(
                "Sandbox backend 'wsl' requested, but no WSL Linux distribution is installed/available."
            )
        return "wsl"

    # Auto mode: prefer full container isolation (docker -> podman), then WSL bridge on Windows.
    for engine in CONTAINER_BACKENDS:
        if _docker_like_available(engine):
            return engine
    if not require_container and _wsl_distro_available():
        return "wsl"

    stopped = _stopped_container_clis()
    stopped_hint = (
        f" Detected installed CLI with stopped daemon: {', '.join(stopped)}."
        if stopped
        else ""
    )
    if require_container:
        raise RuntimeError(
            f"No container sandbox runtime found (Docker or Podman required for strict isolation).{stopped_hint}"
        )
    native_hint = (
        " On Linux/macOS without Docker or Podman, omit --sandbox to execute directly with host compilers."
        if sys.platform != "win32"
        else ""
    )
    raise RuntimeError(
        "No sandbox runtime found. Install Docker, Podman, or (on Windows) a WSL Linux distribution."
        f"{stopped_hint}{native_hint}"
    )


def _container_user_spec() -> str:
    """Use host non-root uid:gid on POSIX so mounted workspaces remain writable."""
    getuid = getattr(os, "getuid", None)
    getgid = getattr(os, "getgid", None)
    if callable(getuid) and callable(getgid):
        uid = getuid()
        if uid != 0:
            return f"{uid}:{getgid()}"
    return "amohc"


def build_container_command(
    engine: str,
    cmd: str,
    workspace_root: Path,
    working_dir: Path,
    *,
    image: str = DEFAULT_IMAGE,
    legacy_path: Path | None = None,
    container_name: str | None = None,
    env: dict[str, str] | None = None,
) -> list[str]:
    """Build a hardened docker/podman run command with :ro legacy mount and no network."""
    ws_abs = workspace_root.resolve()
    wd_abs = working_dir.resolve()
    name = container_name or f"amohc-sandbox-{uuid.uuid4().hex[:12]}"

    try:
        wd_rel = wd_abs.relative_to(ws_abs).as_posix()
        container_wd = "/workspace" if wd_rel == "." else f"/workspace/{wd_rel}"
    except ValueError:
        container_wd = "/workspace"

    user_spec = _container_user_spec()
    args = [
        engine,
        "run",
        "--rm",
        "--name",
        name,
        "--network=none",
    ]
    if engine == "podman" and sys.platform.startswith("linux") and user_spec != "amohc":
        args.append("--userns=keep-id")
    args.extend(
        [
            "--user",
            user_spec,
            "-e",
            "HOME=/tmp",
            "-e",
            "TMPDIR=/tmp",
            "-e",
            "OMPI_MCA_orte_tmpdir_base=/tmp",
            "-v",
            f"{ws_abs}:/workspace",
        ]
    )

    if legacy_path is not None:
        leg_abs = legacy_path.resolve()
        try:
            leg_rel = leg_abs.relative_to(ws_abs).as_posix()
            target_mount = "/workspace" if leg_rel == "." else f"/workspace/{leg_rel}"
        except ValueError:
            target_mount = "/legacy_ro"
        args.extend(["-v", f"{leg_abs}:{target_mount}:ro"])
        args.extend(["-e", f"AMOHC_LEGACY_DIR={target_mount}"])

    if env:
        for key, value in env.items():
            args.extend(["-e", f"{key}={value}"])

    args.extend(["-w", container_wd, image, "/bin/sh", "-lc", cmd])
    return args


def build_wsl_command(
    cmd: str,
    working_dir: Path,
    env: dict[str, str] | None = None,
) -> list[str]:
    """Build a WSL 2 command running inside the translated Linux working directory."""
    wsl_wd = windows_to_wsl_path(working_dir)
    exports = ""
    if env:
        pairs = " ".join(f"{key}={shlex.quote(str(value))}" for key, value in env.items())
        exports = f"export {pairs} && "
    inner = f"cd {shlex.quote(wsl_wd)} && {exports}{cmd}"
    return ["wsl", "-e", "bash", "-lc", inner]


def build_image(
    workspace_root: Path,
    *,
    engine: str = "docker",
    image: str = DEFAULT_IMAGE,
    dockerfile: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Build the AMOHC sandbox container image using docker or podman."""
    df_path = dockerfile or (workspace_root / "docker" / "Dockerfile.sandbox")
    return subprocess.run(
        [engine, "build", "-f", str(df_path), "-t", image, str(workspace_root)],
        capture_output=True,
        text=True,
    )


def _looks_like_missing_image(stderr_text: str) -> bool:
    lowered = stderr_text.lower()
    return any(
        marker in lowered
        for marker in (
            "unable to find image",
            "no such image",
            "image not known",
            "pull access denied",
            "repository name must be canonical",
            "manifest unknown",
        )
    )


def run_in_sandbox(
    cmd: str,
    workspace_root: Path,
    working_dir: Path | None = None,
    *,
    backend: str = "auto",
    timeout_seconds: float = 30.0,
    image: str = DEFAULT_IMAGE,
    legacy_path: Path | None = None,
    require_container: bool = False,
    env: dict[str, str] | None = None,
    auto_build_missing_image: bool = True,
) -> SandboxResult:
    """Execute a shell command inside the selected sandbox backend with timeout enforcement."""
    resolved_wd = working_dir if working_dir is not None else workspace_root
    chosen = resolve_backend(backend, require_container=require_container)

    container_name: str | None = None
    if chosen in CONTAINER_BACKENDS:
        container_name = f"amohc-sandbox-{uuid.uuid4().hex[:12]}"
        argv = build_container_command(
            chosen,
            cmd,
            workspace_root,
            resolved_wd,
            image=image,
            legacy_path=legacy_path,
            container_name=container_name,
            env=env,
        )
    else:
        argv = build_wsl_command(cmd, resolved_wd, env=env)

    start = time.perf_counter()
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = time.perf_counter() - start
        if chosen in CONTAINER_BACKENDS and container_name is not None:
            subprocess.run([chosen, "rm", "-f", container_name], capture_output=True)
        stdout_text = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr_text = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return SandboxResult(
            returncode=124,
            stdout=stdout_text,
            stderr=stderr_text,
            elapsed_seconds=elapsed,
            backend=chosen,
            timed_out=True,
        )

    if (
        chosen in CONTAINER_BACKENDS
        and auto_build_missing_image
        and completed.returncode != 0
        and image == DEFAULT_IMAGE
        and (workspace_root / "docker" / "Dockerfile.sandbox").is_file()
        and _looks_like_missing_image(completed.stderr)
    ):
        build_res = build_image(workspace_root, engine=chosen, image=image)
        if build_res.returncode != 0:
            elapsed = time.perf_counter() - start
            err_msg = (
                f"Auto-build of `{image}` with {chosen} failed:\n"
                f"{(build_res.stderr or build_res.stdout).strip()}"
            )
            return SandboxResult(
                returncode=build_res.returncode,
                stdout=completed.stdout,
                stderr=err_msg,
                elapsed_seconds=elapsed,
                backend=chosen,
                timed_out=False,
            )
        start = time.perf_counter()
        try:
            completed = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            elapsed = time.perf_counter() - start
            if container_name is not None:
                subprocess.run([chosen, "rm", "-f", container_name], capture_output=True)
            stdout_text = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr_text = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            return SandboxResult(
                returncode=124,
                stdout=stdout_text,
                stderr=stderr_text,
                elapsed_seconds=elapsed,
                backend=chosen,
                timed_out=True,
            )

    elapsed = time.perf_counter() - start
    return SandboxResult(
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        elapsed_seconds=elapsed,
        backend=chosen,
        timed_out=False,
    )


def stage_legacy_source(
    legacy_path: Path,
    dest_dir: Path,
    *,
    workspace_root: Path | None = None,
    clean: bool = True,
) -> Path:
    """Safely copy read-only legacy sources into a writable out-of-tree build directory."""
    import shutil

    leg_abs = legacy_path.resolve()
    if not leg_abs.is_dir():
        raise ValueError(f"Legacy source directory not found: {legacy_path}")

    dest_abs = dest_dir.resolve()
    if dest_abs == leg_abs or dest_abs.is_relative_to(leg_abs):
        raise ValueError(
            f"Refusing to stage build copy inside read-only legacy_path: {dest_abs}"
        )
    if workspace_root is not None:
        ws_abs = workspace_root.resolve()
        if dest_abs == ws_abs or not dest_abs.is_relative_to(ws_abs):
            raise ValueError(
                f"Staged build directory must live strictly inside workspace `{ws_abs}`: {dest_abs}"
            )

    if clean and dest_abs.exists():
        shutil.rmtree(dest_abs)
    dest_abs.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        leg_abs,
        dest_abs,
        symlinks=True,
        ignore=shutil.ignore_patterns(".git", "__pycache__"),
        dirs_exist_ok=not clean,
    )
    return dest_abs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run commands in an AMOHC sandbox (Docker/Podman/WSL).")
    parser.add_argument("--cmd", help="Shell command to execute inside the sandbox")
    parser.add_argument("--backend", default="auto", choices=ALL_BACKENDS, help="Sandbox backend")
    parser.add_argument("--workdir", default=".", help="Working directory on host")
    parser.add_argument("--legacy-path", default=None, help="Optional legacy path to mount read-only")
    parser.add_argument(
        "--stage-legacy",
        default=None,
        help="Copy --legacy-path into this writable workspace subdirectory before running (or alone)",
    )
    parser.add_argument("--timeout", type=float, default=30.0, help="Timeout in seconds")
    parser.add_argument("--image", default=DEFAULT_IMAGE, help="Container image tag")
    parser.add_argument("--build-image", action="store_true", help="Build container image before running")
    parser.add_argument("--no-auto-build", action="store_true", help="Do not auto-build amohc-sandbox:latest when missing")
    parser.add_argument("--require-container", action="store_true", help="Reject non-container backends")
    args = parser.parse_args(argv)

    root = Path.cwd()
    legacy_path_obj = Path(args.legacy_path) if args.legacy_path else None
    if args.stage_legacy:
        if legacy_path_obj is None:
            parser.error("--stage-legacy requires --legacy-path")
        try:
            staged = stage_legacy_source(
                legacy_path_obj,
                Path(args.stage_legacy),
                workspace_root=root,
            )
        except (OSError, ValueError) as exc:
            print(f"FAIL: {exc}")
            return 1
        print(f"PASS: Staged read-only legacy copy to {staged}.")
        if not args.cmd and not args.build_image:
            return 0

    if args.build_image:
        try:
            engine = resolve_backend(args.backend if args.backend != "auto" else "auto", require_container=True)
        except RuntimeError as exc:
            print(f"FAIL: {exc}")
            return 1
        res = build_image(root, engine=engine, image=args.image)
        if res.returncode != 0:
            print(f"FAIL: Image build failed:\n{res.stderr.strip()}")
            return 1
        print(f"PASS: Built {args.image} with {engine}.")
        if not args.cmd:
            return 0

    if not args.cmd:
        parser.error("--cmd is required unless --build-image or --stage-legacy is used alone")

    wsl_env: dict[str, str] | None = None
    if legacy_path_obj is not None:
        try:
            if resolve_backend(args.backend) == "wsl":
                wsl_env = {"AMOHC_LEGACY_DIR": windows_to_wsl_path(legacy_path_obj.resolve())}
        except RuntimeError:
            pass

    try:
        result = run_in_sandbox(
            args.cmd,
            workspace_root=root,
            working_dir=Path(args.workdir),
            backend=args.backend,
            timeout_seconds=args.timeout,
            image=args.image,
            legacy_path=legacy_path_obj,
            env=wsl_env,
            require_container=args.require_container,
            auto_build_missing_image=not args.no_auto_build,
        )
    except (RuntimeError, ValueError) as exc:
        print(f"FAIL: {exc}")
        return 1

    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    if result.stderr:
        print(result.stderr, file=sys.stderr, end="" if result.stderr.endswith("\n") else "\n")
    if result.timed_out:
        print(f"FAIL: Sandbox command timed out after {args.timeout:g}s (backend={result.backend})")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
