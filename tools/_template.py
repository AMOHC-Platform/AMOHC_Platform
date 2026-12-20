"""Standard AMOHC plug-in tool contract and extensible SDK template.

Copy this file to ``tools/<your_tool>.py`` (or ``connectors/<project>/tools/<your_tool>.py``)
when building a new AMOHC tool. It enforces:
- Standard CLI flags (``--connector``, ``--json``, ``--timeout``, ``--sandbox``)
- Extensible parser hook (``configure_parser``) for future domain-specific flags
- Standard exit codes (``0 = PASS/OK``, ``1 = FAIL``, ``2 = usage / missing dependency``)
- Versioned JSON output (``schema_version = "1.0"``)
- Strict safety rules: read-only legacy sources, workspace boundary writes,
  timeout enforcement, and ``NaN``/``Inf`` rejection.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    import yaml
except ImportError:
    yaml = None  # Handled with exit code 2 in check_dependencies / main.

from tools.sandbox_run import ALL_BACKENDS, run_in_sandbox  # noqa: E402

SCHEMA_VERSION = "1.0"
EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE_OR_DEPENDENCY = 2

NON_FINITE_TEXT_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:[+-]?(?:nan|inf|infinity)(?:\([^)]*\))?|[+-]?1\.#(?:inf|ind|qnan|snan)[0-9]*)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ToolResult:
    """Structured outcome emitted by every AMOHC-compliant tool."""

    tool: str
    status: str  # "PASS" | "FAIL" | "USAGE_ERROR"
    exit_code: int
    connector: str | None
    message: str
    data: dict[str, Any]
    elapsed_seconds: float
    schema_version: str = SCHEMA_VERSION


class ToolContractError(Exception):
    """Base error raised by AMOHC template safety/validation helpers."""

    exit_code = EXIT_FAIL

    def __init__(self, message: str, *, data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.data = data or {}


class DependencyOrUsageError(ToolContractError):
    """Raised when required dependencies, files, or CLI arguments are missing (exit 2)."""

    exit_code = EXIT_USAGE_OR_DEPENDENCY


class ToolExecutionError(ToolContractError):
    """Raised when safety checks, numerical validation, or timeouts fail (exit 1)."""

    exit_code = EXIT_FAIL


def check_dependencies(modules: Iterable[str]) -> list[str]:
    """Return missing Python module names from the required module list."""
    missing: list[str] = []
    for mod in modules:
        if importlib.util.find_spec(mod) is None:
            missing.append(mod)
    return missing


def resolve_path(raw_path: str | Path, base_dir: Path | None = None) -> Path:
    """Resolve a path relative to base_dir when not already absolute."""
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate.resolve()
    anchor = base_dir if base_dir is not None else Path.cwd()
    return (anchor / candidate).resolve()


def _is_within_path(target: Path, parent: Path) -> bool:
    """Return True if target equals parent or sits inside parent."""
    try:
        target.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def ensure_not_in_legacy(output_path: Path, legacy_path: Path | None) -> None:
    """Block any write operation targeting project.legacy_path (read-only rule)."""
    if legacy_path is None:
        return
    resolved_out = output_path.resolve()
    resolved_legacy = legacy_path.resolve()
    if _is_within_path(resolved_out, resolved_legacy):
        raise ToolExecutionError(
            f"Safety violation: refused write target inside read-only legacy_path ({resolved_legacy}): {resolved_out}"
        )


def ensure_within_workspace(output_path: Path, workspace_root: Path) -> None:
    """Block any write operation escaping the allowed project workspace directory."""
    resolved_out = output_path.resolve()
    resolved_ws = workspace_root.resolve()
    if not _is_within_path(resolved_out, resolved_ws):
        raise ToolExecutionError(
            f"Safety violation: refused write target outside workspace ({resolved_ws}): {resolved_out}"
        )


def reject_non_finite_numbers(values: Iterable[Any], *, label: str = "output") -> list[float]:
    """Validate all numeric values are finite (never bool, NaN, or Inf)."""
    cleaned: list[float] = []
    for idx, val in enumerate(values):
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ToolExecutionError(f"Invalid non-numeric value at index {idx} in {label}: {val!r}")
        fval = float(val)
        if not math.isfinite(fval):
            raise ToolExecutionError(f"Non-finite value ({val}) found at index {idx} in {label}")
        cleaned.append(fval)
    return cleaned


def reject_non_finite_text(text: str, *, label: str = "output") -> None:
    """Scan text output for NaN, Inf, -Inf, or MSVC non-finite markers."""
    matches = NON_FINITE_TEXT_RE.findall(text)
    if matches:
        raise ToolExecutionError(f"Non-finite token ({matches[0]}) found in {label}")


def load_connector_readonly(connector_path: Path, *, base_dir: Path | None = None) -> tuple[dict[str, Any], Path | None]:
    """Read connector.yaml strictly read-only and resolve optional legacy_path."""
    if yaml is None:
        raise DependencyOrUsageError("Missing required dependency: PyYAML (`pip install pyyaml`).")
    if not connector_path.exists():
        raise DependencyOrUsageError(f"Connector file not found: {connector_path}")
    if not connector_path.is_file():
        raise DependencyOrUsageError(f"Connector path is not a file: {connector_path}")

    try:
        data = yaml.safe_load(connector_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ToolExecutionError(f"Failed to parse connector YAML ({connector_path}): {exc}") from exc

    if not isinstance(data, dict):
        raise ToolExecutionError(f"Connector YAML must be a mapping, got {type(data).__name__}.")

    for section in ("project", "execution", "verification"):
        if not isinstance(data.get(section), dict):
            raise ToolExecutionError(f"Connector YAML is missing required `{section}` mapping.")

    legacy_raw = data["project"].get("legacy_path")
    legacy_path: Path | None = None
    if isinstance(legacy_raw, str) and legacy_raw.strip():
        legacy_path = resolve_path(legacy_raw.strip(), base_dir=base_dir)

    return data, legacy_path


def resolve_sandbox_choice(args: argparse.Namespace) -> str | None:
    """Return requested sandbox backend name or None for native execution."""
    backend = getattr(args, "sandbox_backend", None)
    if backend is not None:
        return str(backend)
    if getattr(args, "sandbox", False):
        return "auto"
    return None


def run_command_with_timeout(
    cmd: list[str] | str,
    *,
    cwd: Path | None = None,
    timeout_seconds: float = 30.0,
    shell: bool = False,
    workspace_root: Path | None = None,
    sandbox_backend: str | None = None,
    legacy_path: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute a subprocess (natively or inside AMOHC sandbox) with strict timeout enforcement."""
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)) or timeout_seconds <= 0:
        raise DependencyOrUsageError(f"`--timeout` must be a finite number > 0, got {timeout_seconds!r}.")

    if sandbox_backend is not None:
        shell_cmd = cmd if isinstance(cmd, str) else subprocess.list2cmdline(cmd)
        work_dir = cwd if cwd is not None else Path.cwd()
        ws_root = workspace_root if workspace_root is not None else work_dir
        try:
            sb_res = run_in_sandbox(
                shell_cmd,
                workspace_root=ws_root,
                working_dir=work_dir,
                backend=sandbox_backend,
                timeout_seconds=float(timeout_seconds),
                legacy_path=legacy_path,
            )
        except (RuntimeError, ValueError) as exc:
            raise ToolExecutionError(f"Sandbox execution failed: {exc}") from exc
        if sb_res.timed_out:
            raise ToolExecutionError(f"Command timed out after {timeout_seconds:g}s (sandbox={sb_res.backend}).")
        if sb_res.returncode != 0:
            detail = sb_res.stderr.strip() or sb_res.stdout.strip()
            suffix = f": {detail}" if detail else ""
            raise ToolExecutionError(f"Command exited with code {sb_res.returncode} (sandbox={sb_res.backend}){suffix}")
        reject_non_finite_text(sb_res.stdout, label="command stdout")
        return subprocess.CompletedProcess(cmd, sb_res.returncode, sb_res.stdout, sb_res.stderr)

    try:
        completed = subprocess.run(
            cmd,
            cwd=cwd,
            shell=shell,
            capture_output=True,
            text=True,
            timeout=float(timeout_seconds),
        )
    except subprocess.TimeoutExpired as exc:
        raise ToolExecutionError(f"Command timed out after {timeout_seconds:g}s.") from exc
    except OSError as exc:
        raise DependencyOrUsageError(f"Could not launch command ({cmd}): {exc}") from exc

    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        suffix = f": {detail}" if detail else ""
        raise ToolExecutionError(f"Command exited with code {completed.returncode}{suffix}")

    reject_non_finite_text(completed.stdout, label="command stdout")
    return completed


def _build_base_parser(
    tool_name: str,
    description: str,
    *,
    require_connector: bool = True,
    configure_parser: Callable[[argparse.ArgumentParser], None] | None = None,
) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=tool_name, description=description)
    parser.add_argument(
        "--connector",
        type=Path,
        required=require_connector,
        default=None,
        help="Path to the project connector.yaml file (read-only).",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Optional input data file to inspect for finite values.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional output path; refused if inside project.legacy_path.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="Timeout in seconds for any external tool execution (default: 30).",
    )
    parser.add_argument(
        "--sandbox",
        action="store_true",
        help="Run supported child commands inside the AMOHC sandbox (Docker/Podman/WSL).",
    )
    parser.add_argument(
        "--sandbox-backend",
        choices=ALL_BACKENDS,
        default=None,
        help="Explicit sandbox backend (implies --sandbox).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON summary to stdout.",
    )
    if configure_parser is not None:
        configure_parser(parser)
    return parser


def _extract_numeric_tokens(text: str) -> list[float]:
    return [float(tok) for tok in re.findall(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", text)]


def default_tool_action(
    args: argparse.Namespace,
    config: dict[str, Any],
    legacy_path: Path | None,
) -> tuple[str, dict[str, Any]]:
    """Reference tool action verifying safety checks without modifying legacy code.

    Replace this function when building a specialized AMOHC tool from `_template.py`.
    """
    if args.output is not None:
        ensure_not_in_legacy(args.output, legacy_path)

    payload: dict[str, Any] = {
        "project": config["project"].get("name", "unknown"),
        "legacy_language": config["project"].get("legacy_language", "unknown"),
        "target_language": config["project"].get("target_language", "unknown"),
        "timeout_seconds": float(args.timeout),
        "sandbox_backend": resolve_sandbox_choice(args),
        "legacy_read_only_enforced": True,
    }

    if args.input is not None:
        if not args.input.is_file():
            raise DependencyOrUsageError(f"Input file not found: {args.input}")
        raw_text = args.input.read_text(encoding="utf-8")
        reject_non_finite_text(raw_text, label=str(args.input))
        nums = reject_non_finite_numbers(_extract_numeric_tokens(raw_text), label=str(args.input))
        payload["input_file"] = args.input.as_posix()
        payload["finite_number_count"] = len(nums)

    return f"Tool preflight checks passed for `{payload['project']}`.", payload


def emit_result(result: ToolResult, *, as_json: bool) -> None:
    """Print ToolResult in either structured JSON or plain-English status format."""
    if as_json:
        print(json.dumps(asdict(result), indent=2))
        return
    print(f"{result.status}: {result.message}")


def execute_tool(
    argv: list[str] | None = None,
    *,
    tool_name: str = "_template.py",
    description: str = "AMOHC standard plug-in tool contract template.",
    required_dependencies: Iterable[str] = ("yaml",),
    action: Callable[[argparse.Namespace, dict[str, Any], Path | None], tuple[str, dict[str, Any]]] = default_tool_action,
    base_dir: Path | None = None,
    require_connector: bool = True,
    configure_parser: Callable[[argparse.ArgumentParser], None] | None = None,
) -> int:
    """Run an AMOHC tool following the standard CLI, JSON, safety, and exit-code contract."""
    raw_args = sys.argv[1:] if argv is None else argv
    want_json = "--json" in raw_args
    start = time.perf_counter()

    parser = _build_base_parser(
        tool_name,
        description,
        require_connector=require_connector,
        configure_parser=configure_parser,
    )
    try:
        args = parser.parse_args(raw_args)
    except SystemExit as exc:
        code = int(exc.code) if isinstance(exc.code, int) else EXIT_USAGE_OR_DEPENDENCY
        if code == 0:
            return EXIT_PASS
        elapsed = round(time.perf_counter() - start, 4)
        if want_json:
            emit_result(
                ToolResult(
                    tool=tool_name,
                    status="USAGE_ERROR",
                    exit_code=EXIT_USAGE_OR_DEPENDENCY,
                    connector=None,
                    message="Invalid or incomplete CLI arguments (pass --connector <path>).",
                    data={},
                    elapsed_seconds=elapsed,
                ),
                as_json=True,
            )
        return EXIT_USAGE_OR_DEPENDENCY

    connector_str = str(args.connector) if args.connector is not None else None
    try:
        missing = check_dependencies(required_dependencies)
        if missing:
            raise DependencyOrUsageError(f"Missing required Python dependencies: {', '.join(missing)}")

        if isinstance(args.timeout, bool) or not isinstance(args.timeout, (int, float)) or args.timeout <= 0:
            raise DependencyOrUsageError(f"`--timeout` must be > 0, got {args.timeout!r}.")

        if args.connector is not None:
            config, legacy_path = load_connector_readonly(args.connector, base_dir=base_dir)
        else:
            config, legacy_path = {}, None

        message, data = action(args, config, legacy_path)
        elapsed = round(time.perf_counter() - start, 4)
        emit_result(
            ToolResult(
                tool=tool_name,
                status="PASS",
                exit_code=EXIT_PASS,
                connector=connector_str,
                message=message,
                data=data,
                elapsed_seconds=elapsed,
            ),
            as_json=args.json,
        )
        return EXIT_PASS

    except DependencyOrUsageError as exc:
        elapsed = round(time.perf_counter() - start, 4)
        emit_result(
            ToolResult(
                tool=tool_name,
                status="USAGE_ERROR",
                exit_code=EXIT_USAGE_OR_DEPENDENCY,
                connector=connector_str,
                message=str(exc),
                data={},
                elapsed_seconds=elapsed,
            ),
            as_json=args.json,
        )
        return EXIT_USAGE_OR_DEPENDENCY

    except ToolContractError as exc:
        elapsed = round(time.perf_counter() - start, 4)
        emit_result(
            ToolResult(
                tool=tool_name,
                status="FAIL",
                exit_code=exc.exit_code,
                connector=connector_str,
                message=str(exc),
                data=exc.data,
                elapsed_seconds=elapsed,
            ),
            as_json=args.json,
        )
        return exc.exit_code


def main(argv: list[str] | None = None) -> int:
    return execute_tool(argv)


if __name__ == "__main__":
    sys.exit(main())
