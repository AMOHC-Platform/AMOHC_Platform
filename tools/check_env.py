"""One-shot host, sandbox, compiler, library, and Python runtime preflight check.

Replaces dozens of trial-and-error shell commands during onboarding by probing
Docker/Podman/WSL readiness, C/Fortran/MPI/FFTW/BLAS/LAPACK toolchains, and
actual importability of Python numeric runtimes (including OS App Control blocks)
in one structured JSON pass.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import _template  # noqa: E402
from tools.sandbox_run import DEFAULT_IMAGE, _wsl_distro_available  # noqa: E402

PYTHON_FRAMEWORKS = ("numpy", "scipy", "jax", "torch", "mpi4py")
CORE_BUILD_TOOLS = ("gcc", "g++", "gfortran", "make", "cmake", "pkg-config", "mpicc", "mpif90", "mpirun")
HPC_APT_PACKAGES: dict[str, tuple[str, ...]] = {
    "gcc": ("build-essential",),
    "g++": ("build-essential",),
    "gfortran": ("gfortran",),
    "make": ("make",),
    "cmake": ("cmake",),
    "pkg-config": ("pkg-config",),
    "mpi": ("openmpi-bin", "libopenmpi-dev"),
    "fftw3": ("libfftw3-dev",),
    "blas": ("libblas-dev",),
    "lapack": ("liblapack-dev",),
    "hdf5": ("libhdf5-dev",),
    "netcdf": ("libnetcdf-dev",),
}
HPC_BREW_PACKAGES: dict[str, tuple[str, ...]] = {
    "gcc": ("gcc",),
    "g++": ("gcc",),
    "gfortran": ("gcc",),
    "make": ("make",),
    "cmake": ("cmake",),
    "pkg-config": ("pkg-config",),
    "mpi": ("open-mpi",),
    "fftw3": ("fftw",),
    "blas": ("openblas",),
    "lapack": ("lapack",),
    "hdf5": ("hdf5",),
    "netcdf": ("netcdf",),
}
HPC_DNF_PACKAGES: dict[str, tuple[str, ...]] = {
    "gcc": ("gcc",),
    "g++": ("gcc-c++",),
    "gfortran": ("gcc-gfortran",),
    "make": ("make",),
    "cmake": ("cmake",),
    "pkg-config": ("pkgconf-pkg-config",),
    "mpi": ("openmpi-devel",),
    "fftw3": ("fftw-devel",),
    "blas": ("openblas-devel",),
    "lapack": ("lapack-devel",),
    "hdf5": ("hdf5-devel",),
    "netcdf": ("netcdf-devel",),
}
DEP_ALIASES: dict[str, str] = {
    "openmpi": "mpi",
    "mpif90": "mpi",
    "mpicc": "mpi",
    "mpirun": "mpi",
    "fftw": "fftw3",
    "openblas": "blas",
    "pkgconfig": "pkg-config",
    "fortran": "gfortran",
    "f90": "gfortran",
    "c": "gcc",
    "cpp": "g++",
    "c++": "g++",
}

_POLICY_BLOCK_MARKERS = (
    "application control policy",
    "blocked this file",
    "dll load failed",
    "operation did not complete successfully because the file contains a virus",
)

_PY_PROBE_SCRIPT = """
import importlib, importlib.util, json, sys
pkgs = json.loads(sys.argv[1])
out = {}
for name in pkgs:
    if name == "venv":
        spec = importlib.util.find_spec("venv")
        ep = importlib.util.find_spec("ensurepip")
        ok = spec is not None and ep is not None
        out[name] = {"available": ok, "version": None, "error": None if ok else "python3-venv/ensurepip not installed", "blocked_by_policy": False}
        continue
    if name == "pip":
        spec = importlib.util.find_spec(name)
        out[name] = {"available": spec is not None, "version": None, "error": None if spec else "not installed", "blocked_by_policy": False}
        continue
    try:
        mod = importlib.import_module(name)
        ver = getattr(mod, "__version__", None)
        out[name] = {"available": True, "version": str(ver) if ver is not None else None, "error": None, "blocked_by_policy": False}
    except BaseException as exc:
        msg = f"{type(exc).__name__}: {exc}".strip()
        lowered = msg.lower()
        blocked = any(m in lowered for m in (
            "application control policy",
            "blocked this file",
            "dll load failed",
        ))
        out[name] = {"available": False, "version": None, "error": msg, "blocked_by_policy": blocked}
print(json.dumps({"python": sys.version.split()[0], "executable": sys.executable, "packages": out}))
""".strip()

_POSIX_PROBE_SCRIPT = r"""
os_uname=$(uname -s 2>/dev/null || echo "Unknown")
pkg_mgr="none"
if command -v brew >/dev/null 2>&1; then
  pkg_mgr="brew"
elif command -v apt-get >/dev/null 2>&1; then
  pkg_mgr="apt-get"
elif command -v dnf >/dev/null 2>&1; then
  pkg_mgr="dnf"
elif command -v yum >/dev/null 2>&1; then
  pkg_mgr="yum"
elif command -v pacman >/dev/null 2>&1; then
  pkg_mgr="pacman"
fi
brew_prefix=""
if [ "$pkg_mgr" = "brew" ]; then
  brew_prefix=$(brew --prefix 2>/dev/null || true)
fi
python_exe=$(command -v python3 || command -v python || true)
sudo_nopass=0
if command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then
  sudo_nopass=1
fi
echo "OS_UNAME=$os_uname"
echo "PKG_MGR=$pkg_mgr"
echo "SUDO_NOPASS=$sudo_nopass"
echo "PY_EXE=$python_exe"
for t in gcc g++ gfortran make cmake pkg-config mpicc mpif90 mpirun; do
  p=$(command -v "$t" || true)
  echo "TOOL:$t=$p"
done
for lib in mpi fftw3 blas lapack hdf5 netcdf; do
  ok=0
  case "$lib" in
    mpi)
      if command -v mpif90 >/dev/null 2>&1 || command -v mpicc >/dev/null 2>&1; then ok=1; fi
      ;;
    fftw3)
      if (command -v pkg-config >/dev/null 2>&1 && pkg-config --exists fftw3 >/dev/null 2>&1) || [ -f /usr/include/fftw3.h ] || [ -f /usr/local/include/fftw3.h ] || [ -f /opt/homebrew/include/fftw3.h ] || { [ -n "$brew_prefix" ] && [ -f "$brew_prefix/opt/fftw/include/fftw3.h" ]; }; then ok=1; fi
      ;;
    blas)
      if (command -v pkg-config >/dev/null 2>&1 && (pkg-config --exists blas >/dev/null 2>&1 || pkg-config --exists openblas >/dev/null 2>&1)) || (command -v ldconfig >/dev/null 2>&1 && ldconfig -p 2>/dev/null | grep -qE "lib(open)?blas\.so ") || { [ -n "$brew_prefix" ] && [ -d "$brew_prefix/opt/openblas/lib" ]; } || [ -d /System/Library/Frameworks/Accelerate.framework ]; then ok=1; fi
      ;;
    lapack)
      if (command -v pkg-config >/dev/null 2>&1 && pkg-config --exists lapack >/dev/null 2>&1) || (command -v ldconfig >/dev/null 2>&1 && ldconfig -p 2>/dev/null | grep -qE "liblapack\.so ") || { [ -n "$brew_prefix" ] && [ -d "$brew_prefix/opt/lapack/lib" ]; } || [ -d /System/Library/Frameworks/Accelerate.framework ]; then ok=1; fi
      ;;
    hdf5)
      if (command -v pkg-config >/dev/null 2>&1 && pkg-config --exists hdf5 >/dev/null 2>&1) || [ -f /usr/include/hdf5.h ] || [ -d /usr/include/hdf5 ] || [ -f /opt/homebrew/include/hdf5.h ] || { [ -n "$brew_prefix" ] && [ -d "$brew_prefix/opt/hdf5/include" ]; }; then ok=1; fi
      ;;
    netcdf)
      if (command -v pkg-config >/dev/null 2>&1 && pkg-config --exists netcdf >/dev/null 2>&1) || [ -f /usr/include/netcdf.h ] || [ -f /opt/homebrew/include/netcdf.h ] || { [ -n "$brew_prefix" ] && [ -d "$brew_prefix/opt/netcdf/include" ]; }; then ok=1; fi
      ;;
  esac
  echo "LIB:$lib=$ok"
done
if [ -n "$python_exe" ]; then
  echo "PY_JSON_BEGIN"
  "$python_exe" -c 'import importlib, importlib.util, json, sys
pkgs = ["numpy", "scipy", "jax", "torch", "mpi4py", "pip", "venv"]
out = {}
for name in pkgs:
    if name == "venv":
        spec = importlib.util.find_spec("venv")
        ep = importlib.util.find_spec("ensurepip")
        ok = spec is not None and ep is not None
        out[name] = {"available": ok, "version": None, "error": None if ok else "python3-venv/ensurepip not installed", "blocked_by_policy": False}
        continue
    if name == "pip":
        spec = importlib.util.find_spec(name)
        out[name] = {"available": spec is not None, "version": None, "error": None if spec else "not installed", "blocked_by_policy": False}
        continue
    try:
        mod = importlib.import_module(name)
        ver = getattr(mod, "__version__", None)
        out[name] = {"available": True, "version": str(ver) if ver is not None else None, "error": None, "blocked_by_policy": False}
    except BaseException as exc:
        msg = f"{type(exc).__name__}: {exc}".strip()
        out[name] = {"available": False, "version": None, "error": msg, "blocked_by_policy": False}
print(json.dumps({"python": sys.version.split()[0], "executable": sys.executable, "packages": out}))' 2>/dev/null || echo '{}'
  echo "PY_JSON_END"
fi
""".strip()


def normalize_deps(raw_deps: list[str] | tuple[str, ...]) -> list[str]:
    """Normalize dependency aliases (e.g., openmpi -> mpi, fftw -> fftw3) preserving order."""
    seen: list[str] = []
    for raw in raw_deps:
        token = raw.strip().lower()
        if not token:
            continue
        norm = DEP_ALIASES.get(token, token)
        if norm not in seen:
            seen.append(norm)
    return seen


def _run_quick(cmd: list[str], timeout_seconds: float) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _probe_python_interpreter(python_exe: str, timeout_seconds: float) -> dict[str, Any]:
    pkgs = list(PYTHON_FRAMEWORKS) + ["pip", "venv"]
    proc = _run_quick([python_exe, "-c", _PY_PROBE_SCRIPT, json.dumps(pkgs)], timeout_seconds)
    if proc is None or proc.returncode != 0:
        return {
            "executable": python_exe,
            "python": None,
            "packages": {},
            "probe_error": proc.stderr.strip() if proc and proc.stderr else "Python probe failed or timed out",
        }
    try:
        return json.loads(proc.stdout.strip())
    except json.JSONDecodeError:
        return {
            "executable": python_exe,
            "python": None,
            "packages": {},
            "probe_error": "Could not parse Python probe JSON output",
        }


def _probe_container_engine(engine: str, image: str, timeout_seconds: float) -> dict[str, Any]:
    exe = shutil.which(engine)
    if not exe:
        return {"installed": False, "daemon_running": False, "image_ready": False, "detail": f"{engine} CLI not found"}

    info_cmd = [exe, "info", "--format", "{{.ServerVersion}}"] if engine == "docker" else [exe, "info"]
    info = _run_quick(info_cmd, timeout_seconds)
    daemon_ok = info is not None and info.returncode == 0
    if not daemon_ok:
        err = (info.stderr or info.stdout).strip() if info else "daemon check timed out"
        return {"installed": True, "daemon_running": False, "image_ready": False, "detail": err}

    inspect_cmd = [exe, "image", "inspect", image] if engine == "docker" else [exe, "image", "exists", image]
    img = _run_quick(inspect_cmd, timeout_seconds)
    return {
        "installed": True,
        "daemon_running": True,
        "image_ready": img is not None and img.returncode == 0,
        "detail": (info.stdout or "").strip() if engine == "docker" else "ok",
    }


def _parse_posix_probe_output(stdout: str) -> dict[str, Any]:
    tools: dict[str, bool] = {}
    tool_paths: dict[str, str] = {}
    libraries: dict[str, bool] = {}
    sudo_nopass = False
    os_uname = ""
    pkg_mgr = "none"
    python_info: dict[str, Any] = {"executable": None, "python": None, "packages": {}}

    lines = stdout.splitlines()
    py_json_lines: list[str] = []
    in_py_json = False
    for line in lines:
        if line == "PY_JSON_BEGIN":
            in_py_json = True
            continue
        if line == "PY_JSON_END":
            in_py_json = False
            continue
        if in_py_json:
            py_json_lines.append(line)
            continue
        if line.startswith("OS_UNAME="):
            os_uname = line.split("=", 1)[1].strip()
        elif line.startswith("PKG_MGR="):
            pkg_mgr = line.split("=", 1)[1].strip()
        elif line.startswith("SUDO_NOPASS="):
            sudo_nopass = line.split("=", 1)[1].strip() == "1"
        elif line.startswith("TOOL:"):
            name, _, val = line[5:].partition("=")
            found = bool(val.strip())
            tools[name] = found
            if found:
                tool_paths[name] = val.strip()
        elif line.startswith("LIB:"):
            name, _, val = line[4:].partition("=")
            libraries[name] = val.strip() == "1"

    if py_json_lines:
        try:
            parsed = json.loads("\n".join(py_json_lines))
            if isinstance(parsed, dict):
                python_info = parsed
        except json.JSONDecodeError:
            pass

    return {
        "os_uname": os_uname,
        "package_manager": pkg_mgr,
        "sudo_noninteractive": sudo_nopass,
        "tools": tools,
        "tool_paths": tool_paths,
        "libraries": libraries,
        "python": python_info,
    }


def _probe_wsl(timeout_seconds: float) -> dict[str, Any]:
    if sys.platform != "win32":
        return {"available": False, "reason": "WSL probe applies only on Windows"}
    if not _wsl_distro_available():
        return {"available": False, "reason": "No WSL Linux distribution installed"}

    proc = _run_quick(["wsl", "-e", "bash", "-lc", _POSIX_PROBE_SCRIPT], max(timeout_seconds, 8.0))
    if proc is None or proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip() if proc else "WSL probe timed out"
        return {"available": False, "reason": err}

    parsed = _parse_posix_probe_output(proc.stdout)
    parsed["available"] = True
    return parsed


def _probe_native_host(timeout_seconds: float) -> dict[str, Any]:
    py_probe = _probe_python_interpreter(sys.executable, timeout_seconds)
    tools = {name: shutil.which(name) is not None for name in CORE_BUILD_TOOLS}
    tool_paths = {name: path for name in CORE_BUILD_TOOLS if (path := shutil.which(name))}

    libraries: dict[str, bool] = {}
    sudo_nopass = False
    os_uname = platform.system()
    pkg_mgr = "none"
    if sys.platform != "win32":
        proc = _run_quick(["bash", "-lc", _POSIX_PROBE_SCRIPT], max(timeout_seconds, 8.0))
        if proc is not None and proc.returncode == 0:
            parsed = _parse_posix_probe_output(proc.stdout)
            tools.update(parsed["tools"])
            tool_paths.update(parsed["tool_paths"])
            libraries.update(parsed["libraries"])
            sudo_nopass = parsed["sudo_noninteractive"]
            if parsed.get("os_uname"):
                os_uname = parsed["os_uname"]
            pkg_mgr = parsed.get("package_manager", "none")

    return {
        "platform": sys.platform,
        "os_uname": os_uname,
        "package_manager": pkg_mgr,
        "machine": platform.machine(),
        "sudo_noninteractive": sudo_nopass,
        "tools": tools,
        "tool_paths": tool_paths,
        "libraries": libraries,
        "python": py_probe,
    }


def _recommend_sandbox_backend(containers: dict[str, Any], wsl: dict[str, Any]) -> str:
    for engine in ("docker", "podman"):
        info = containers.get(engine, {})
        if info.get("daemon_running"):
            return engine
    if sys.platform == "win32" and wsl.get("available"):
        return "wsl"
    return "local"


def _evaluate_frameworks(
    host_py: dict[str, Any],
    wsl_py: dict[str, Any],
    docker_ready: bool,
    requested_target: str | None,
) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
    host_pkgs = host_py.get("packages", {})
    wsl_pkgs = wsl_py.get("packages", {})
    frameworks: dict[str, Any] = {}
    blockers: list[dict[str, Any]] = []

    for fw in PYTHON_FRAMEWORKS:
        h = host_pkgs.get(fw, {})
        w = wsl_pkgs.get(fw, {})
        sandbox_ok = docker_ready and fw in ("numpy", "scipy")
        frameworks[fw] = {
            "host_available": bool(h.get("available")),
            "host_error": h.get("error"),
            "host_blocked_by_policy": bool(h.get("blocked_by_policy")),
            "wsl_available": bool(w.get("available")),
            "wsl_error": w.get("error"),
            "sandbox_container_bundled": fw in ("numpy", "scipy"),
            "runnable_anywhere": bool(h.get("available") or w.get("available") or sandbox_ok),
        }

    # Recommend the strongest ready runtime first so onboarding defaults never hit host blockers.
    if (
        docker_ready
        or (frameworks["numpy"]["host_available"] and frameworks["scipy"]["host_available"])
        or (frameworks["numpy"]["wsl_available"] and frameworks["scipy"]["wsl_available"])
    ):
        recommended_target = "python-numpy-scipy"
    elif frameworks["numpy"]["runnable_anywhere"]:
        recommended_target = "python-numpy"
    else:
        recommended_target = "python"

    target_norm = (requested_target or "").strip().lower()
    if "jax" in target_norm and not (frameworks["jax"]["host_available"] or frameworks["jax"]["wsl_available"]):
        h_info = frameworks["jax"]
        reason = h_info.get("host_error") or "JAX is not installed/runnable on host or WSL."
        if h_info.get("host_blocked_by_policy"):
            reason = f"Host blocked native JAX import ({h_info['host_error']})."
        blockers.append(
            {
                "id": "python-jax-unavailable",
                "component": "python_framework",
                "target": "jax",
                "message": reason,
                "fix_command": (
                    "python3 -m venv ~/.venvs/amohc_jax && "
                    "~/.venvs/amohc_jax/bin/pip install --upgrade pip jax numpy pyyaml"
                ),
                "recommended_fallback": recommended_target,
            }
        )

    return frameworks, recommended_target, blockers


def _collect_dep_blockers_and_setup(
    requested_deps: list[str],
    recommended_backend: str,
    containers: dict[str, Any],
    wsl: dict[str, Any],
    native: dict[str, Any],
    requested_target: str | None,
) -> tuple[list[dict[str, Any]], list[str]]:
    blockers: list[dict[str, Any]] = []
    setup_commands: list[str] = []

    container_info = containers.get(recommended_backend, {}) if recommended_backend in ("docker", "podman") else {}
    if recommended_backend in ("docker", "podman") and not container_info.get("image_ready"):
        cmd = f"python tools/sandbox_run.py --build-image --backend {recommended_backend}"
        setup_commands.append(cmd)
        blockers.append(
            {
                "id": f"{recommended_backend}-image-unbuilt",
                "component": "sandbox_image",
                "target": recommended_backend,
                "message": (
                    f"{recommended_backend} daemon is running but `{DEFAULT_IMAGE}` is not built yet "
                    "(builds all MPI/FFTW3/BLAS/LAPACK/CMake/SciPy deps without sudo)."
                ),
                "fix_command": cmd,
            }
        )
        return blockers, setup_commands

    if recommended_backend in ("docker", "podman") and container_info.get("image_ready"):
        return blockers, setup_commands

    # Checking active POSIX environment (WSL on Windows, local host on Linux/macOS)
    target_env = wsl if recommended_backend == "wsl" else native
    env_label = "wsl" if recommended_backend == "wsl" else "host"
    tools_map = target_env.get("tools", {})
    libs_map = target_env.get("libraries", {})

    is_macos = recommended_backend != "wsl" and (
        sys.platform == "darwin" or str(target_env.get("os_uname", "")).lower() == "darwin"
    )
    pkg_mgr = "apt-get" if recommended_backend == "wsl" else str(target_env.get("package_manager", "none"))
    if pkg_mgr == "none" and recommended_backend == "local":
        if is_macos:
            pkg_mgr = "brew"
        elif shutil.which("apt-get") is not None:
            pkg_mgr = "apt-get"
        elif shutil.which("dnf") is not None:
            pkg_mgr = "dnf"
        elif shutil.which("yum") is not None:
            pkg_mgr = "yum"

    pkg_table = HPC_BREW_PACKAGES if is_macos or pkg_mgr == "brew" else (HPC_DNF_PACKAGES if pkg_mgr in ("dnf", "yum") else HPC_APT_PACKAGES)

    pkgs_to_install: list[str] = []
    missing_items: list[str] = []
    for dep in requested_deps:
        present = bool(tools_map.get(dep) or libs_map.get(dep))
        if not present:
            missing_items.append(dep)
            for pkg in pkg_table.get(dep, ()):
                if pkg not in pkgs_to_install:
                    pkgs_to_install.append(pkg)

    target_norm = (requested_target or "").strip().lower()
    env_pkgs = target_env.get("python", {}).get("packages", {})
    need_venv = "jax" in target_norm and not env_pkgs.get("jax", {}).get("available")
    if need_venv and pkg_mgr == "apt-get":
        if not env_pkgs.get("pip", {}).get("available") and "python3-pip" not in pkgs_to_install:
            pkgs_to_install.append("python3-pip")
        if not env_pkgs.get("venv", {}).get("available") and "python3-venv" not in pkgs_to_install:
            pkgs_to_install.append("python3-venv")

    if pkgs_to_install:
        prefix = "sudo " if not target_env.get("sudo_noninteractive") else ""
        if pkg_mgr == "brew":
            if shutil.which("brew") is None and is_macos:
                install_cmd = f"Install Homebrew (https://brew.sh), then run: brew install {' '.join(pkgs_to_install)}"
            else:
                install_cmd = f"brew install {' '.join(pkgs_to_install)}"
        elif pkg_mgr in ("dnf", "yum"):
            install_cmd = f"{prefix}{pkg_mgr} install -y {' '.join(pkgs_to_install)}"
        elif pkg_mgr == "apt-get":
            install_cmd = f"{prefix}apt-get update && {prefix}apt-get install -y {' '.join(pkgs_to_install)}"
        else:
            install_cmd = (
                f"Load HPC module / install dependencies for {', '.join(missing_items)} "
                f"(or start Docker/Podman and use --sandbox)."
            )
        if recommended_backend == "wsl":
            install_cmd = f"In WSL terminal run: {install_cmd}"
        setup_commands.append(install_cmd)
        blockers.append(
            {
                "id": f"{env_label}-missing-toolchain",
                "component": "system_dependencies",
                "target": ", ".join(missing_items) if missing_items else "python3-pip/venv",
                "message": f"Missing {env_label} package(s) for {', '.join(missing_items or ['python venv'])}: {' '.join(pkgs_to_install)}",
                "fix_command": install_cmd,
            }
        )

    return blockers, setup_commands


def render_bootstrap_script(payload: dict[str, Any]) -> str:
    """Render a one-shot non-interactive shell bootstrap script from check_env data."""
    backend = payload.get("recommended_sandbox_backend", "local")
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        "",
        f"# Auto-generated by tools/check_env.py (recommended backend: {backend})",
    ]
    cmds = payload.get("setup_commands", [])
    if not cmds:
        lines.append('echo "Environment is already ready."')
    else:
        for cmd in cmds:
            clean = cmd.removeprefix("In WSL terminal run: ").strip()
            lines.append(clean)
    lines.append("")
    return "\n".join(lines)


def probe_environment(
    *,
    deps: list[str] | tuple[str, ...] = (),
    target: str | None = None,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    """Run one-shot probes across host, containers, and WSL and return structured readiness data."""
    per_probe_timeout = max(2.0, min(float(timeout_seconds), 10.0))
    normalized_deps = normalize_deps(deps)

    native = _probe_native_host(per_probe_timeout)
    containers = {
        engine: _probe_container_engine(engine, DEFAULT_IMAGE, per_probe_timeout)
        for engine in ("docker", "podman")
    }
    wsl = _probe_wsl(per_probe_timeout)

    recommended_backend = _recommend_sandbox_backend(containers, wsl)
    docker_ready = bool(
        containers["docker"].get("image_ready")
        or containers["podman"].get("image_ready")
    )
    docker_buildable = bool(containers["docker"].get("daemon_running") or containers["podman"].get("daemon_running"))

    frameworks, recommended_target, fw_blockers = _evaluate_frameworks(
        native.get("python", {}),
        wsl.get("python", {}) if wsl.get("available") else {},
        docker_ready or docker_buildable,
        target,
    )
    dep_blockers, setup_commands = _collect_dep_blockers_and_setup(
        normalized_deps,
        recommended_backend,
        containers,
        wsl,
        native,
        target,
    )
    blockers = fw_blockers + dep_blockers
    for fw_b in fw_blockers:
        if recommended_backend == "wsl" and not any("pip install" in c for c in setup_commands):
            setup_commands.append(fw_b["fix_command"])

    return {
        "host": native,
        "containers": containers,
        "wsl": wsl,
        "requested_deps": normalized_deps,
        "requested_target": target,
        "recommended_sandbox_backend": recommended_backend,
        "recommended_target_language": recommended_target,
        "target_options": [
            {
                "value": recommended_target,
                "label": f"{recommended_target} (Recommended — ready in sandbox/host without extra setup)",
                "ready": True,
            },
            {
                "value": "python-jax",
                "label": "python-jax (requires runnable JAX runtime on WSL or non-blocked host)",
                "ready": bool(frameworks["jax"]["host_available"] or frameworks["jax"]["wsl_available"]),
            },
        ],
        "python_frameworks": frameworks,
        "ready": len(blockers) == 0,
        "blockers": blockers,
        "setup_commands": setup_commands,
    }


def _configure_parser(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--deps",
        default="",
        help="Comma-separated build/library dependencies to verify (e.g., mpi,fftw3,blas,lapack,cmake).",
    )
    parser.add_argument(
        "--target",
        default="",
        help="Desired modern Python target or framework (e.g., python-numpy-scipy, python-jax).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if any requested dependency, sandbox image, or target framework has blockers.",
    )
    parser.add_argument(
        "--write-bootstrap",
        type=Path,
        default=None,
        help="Optional workspace path to write a one-shot setup shell script when setup commands exist.",
    )


def _action(
    args: argparse.Namespace,
    config: dict[str, Any],
    legacy_path: Path | None,
) -> tuple[str, dict[str, Any]]:
    raw_deps = [tok for tok in (args.deps or "").split(",") if tok.strip()]
    target = (args.target or "").strip() or None
    if target is None and isinstance(config.get("project"), dict):
        cfg_target = str(config["project"].get("target_language", "")).strip()
        if cfg_target and cfg_target.upper() != "UNKNOWN":
            target = cfg_target

    payload = probe_environment(
        deps=raw_deps,
        target=target,
        timeout_seconds=float(args.timeout),
    )

    if args.write_bootstrap is not None:
        out_path = _template.resolve_path(args.write_bootstrap)
        _template.ensure_not_in_legacy(out_path, legacy_path)
        _template.ensure_within_workspace(out_path, Path.cwd())
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(render_bootstrap_script(payload), encoding="utf-8")
        try:
            os.chmod(out_path, 0o755)
        except OSError:
            pass
        payload["bootstrap_script"] = out_path.as_posix()

    if args.strict and payload["blockers"]:
        summary = "; ".join(b["message"] for b in payload["blockers"])
        raise _template.ToolExecutionError(
            f"Environment blockers detected ({len(payload['blockers'])}): {summary}",
            data=payload,
        )

    status_word = "ready" if payload["ready"] else f"{len(payload['blockers'])} blocker(s)"
    msg = (
        f"Environment probe complete ({status_word}; "
        f"recommended_sandbox={payload['recommended_sandbox_backend']}, "
        f"recommended_target={payload['recommended_target_language']})."
    )
    return msg, payload


def main(argv: list[str] | None = None) -> int:
    return _template.execute_tool(
        argv,
        tool_name="check_env.py",
        description="One-shot host, sandbox, compiler, library, and Python runtime preflight probe.",
        required_dependencies=("yaml",),
        action=_action,
        require_connector=False,
        configure_parser=_configure_parser,
    )


if __name__ == "__main__":
    sys.exit(main())
