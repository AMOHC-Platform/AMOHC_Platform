"""Strict numerical verification and runtime comparison tool for AMOHC connectors."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    import yaml
except ImportError:
    print("FAIL: Missing PyYAML. Install it with: pip install -r requirements-dev.txt")
    sys.exit(1)

from tools.sandbox_run import ALL_BACKENDS, resolve_backend, run_in_sandbox, windows_to_wsl_path  # noqa: E402

NON_FINITE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])(?:[+-]?(?:nan|inf|infinity)(?:\([^)]*\))?|[+-]?1\.#(?:inf|ind|qnan|snan)[0-9]*)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CommandResult:
    """Captured output and wall-clock runtime of a single command run."""

    stdout: str
    stderr: str
    elapsed_seconds: float
    sandbox_backend: str | None = None


@dataclass(frozen=True)
class OutputSpec:
    """Resolved specification for one golden-vs-actual output comparison."""

    name: str
    golden_path: Path
    actual_spec: str
    atol: float
    rtol: float
    extractor_cmd: str = ""


@dataclass(frozen=True)
class VerificationResult:
    """Structured pass/fail outcome and diagnostic message from verification."""

    passed: bool
    message: str
    max_diff: float | None = None
    legacy_avg_seconds: float | None = None
    modern_avg_seconds: float | None = None
    max_pct_error: float | None = None
    mean_pct_error: float | None = None
    matched_values: int | None = None
    total_values: int | None = None
    sandbox_backend: str | None = None
    benchmark_runs: int | None = None
    error_detail: str | None = None


@dataclass(frozen=True)
class _OutputComparison:
    """Detailed numerical accuracy comparison metrics across expected and actual outputs."""

    passed: bool
    message: str
    max_diff: float | None
    max_pct_error: float | None = None
    mean_pct_error: float | None = None
    matched_values: int = 0
    total_values: int = 0
    first_mismatch_pct_error: float | None = None
    zero_ref_nonzero_count: int = 0


def format_pct_error(val: float | None, *, zero_ref_nonzero: bool = False) -> str:
    """Format percentage error cleanly without emitting non-finite tokens."""
    if val is None:
        return "N/A (expected=0)" if zero_ref_nonzero else "N/A"
    if val == 0.0:
        return "0.0000%"
    if val < 1.0e-4:
        return f"{val:.3e}%"
    return f"{val:.4f}%"


def extract_numbers(text: str) -> list[float]:
    """Extract all integers and floating-point numbers (including scientific notation) from text."""
    pattern = r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?"
    return [float(match) for match in re.findall(pattern, text)]


def find_non_finite_tokens(text: str) -> list[str]:
    """Find NaN, Inf, -Inf, Infinity, or Windows MSVC non-finite markers in output text."""
    return NON_FINITE_PATTERN.findall(text)


def _is_valid_number(value: Any) -> bool:
    """Return True for finite int/float values, excluding booleans."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _resolve_path(raw_path: str, base_dir: Path) -> Path:
    candidate = Path(raw_path)
    return candidate if candidate.is_absolute() else (base_dir / candidate)


def _run_shell_command(
    cmd: str,
    cwd: Path,
    timeout_seconds: float,
    label: str,
    *,
    workspace_root: Path | None = None,
    sandbox_backend: str | None = None,
    legacy_path: Path | None = None,
    env: dict[str, str] | None = None,
) -> tuple[CommandResult | None, str | None]:
    """Execute a shell command locally or inside the configured sandbox backend."""
    if sandbox_backend is not None:
        effective_env = env
        if legacy_path is not None and (not env or "AMOHC_LEGACY_DIR" not in env):
            try:
                resolved_sb = resolve_backend(sandbox_backend)
            except RuntimeError:
                resolved_sb = sandbox_backend
            if resolved_sb == "wsl":
                effective_env = {
                    "AMOHC_LEGACY_DIR": windows_to_wsl_path(legacy_path.resolve()),
                    **(env or {}),
                }
        try:
            sb_res = run_in_sandbox(
                cmd,
                workspace_root=workspace_root if workspace_root is not None else cwd,
                working_dir=cwd,
                backend=sandbox_backend,
                timeout_seconds=timeout_seconds,
                legacy_path=legacy_path,
                env=effective_env,
            )
        except (RuntimeError, ValueError) as exc:
            return None, f"FAIL: {exc}"

        if sb_res.timed_out:
            return None, f"FAIL: {label} timed out after {timeout_seconds:g}s (sandbox={sb_res.backend})"
        if sb_res.returncode != 0:
            detail = sb_res.stderr.strip()
            suffix = f"\n{detail}" if detail else ""
            return None, f"FAIL: {label} exited with code {sb_res.returncode} (sandbox={sb_res.backend}){suffix}"
        return CommandResult(
            stdout=sb_res.stdout,
            stderr=sb_res.stderr,
            elapsed_seconds=sb_res.elapsed_seconds,
            sandbox_backend=sb_res.backend,
        ), None

    base_env: dict[str, str] = {}
    if legacy_path is not None and (not env or "AMOHC_LEGACY_DIR" not in env):
        base_env["AMOHC_LEGACY_DIR"] = str(legacy_path.resolve())
    if env:
        base_env.update(env)
    run_env = {**os.environ, **base_env} if base_env else None
    start = time.perf_counter()
    try:
        completed = subprocess.run(
            cmd,
            cwd=cwd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            env=run_env,
        )
    except subprocess.TimeoutExpired:
        return None, f"FAIL: {label} timed out after {timeout_seconds:g}s"
    elapsed = time.perf_counter() - start

    if completed.returncode != 0:
        detail = completed.stderr.strip()
        suffix = f"\n{detail}" if detail else ""
        return None, f"FAIL: {label} exited with code {completed.returncode}{suffix}"

    return CommandResult(
        stdout=completed.stdout,
        stderr=completed.stderr,
        elapsed_seconds=elapsed,
    ), None


def _read_actual_output(
    actual_output_spec: str,
    stdout_text: str,
    root: Path,
    working_dir: Path,
) -> tuple[str | None, str | None]:
    """Read actual output from stdout or from the configured output file path."""
    if actual_output_spec.lower() == "stdout":
        return stdout_text, None

    work_candidate = _resolve_path(actual_output_spec, working_dir)
    root_candidate = _resolve_path(actual_output_spec, root)
    output_path = work_candidate if work_candidate.is_file() else root_candidate

    if not output_path.is_file():
        return None, f"FAIL: actual_output_path file not found: {output_path}"

    try:
        return output_path.read_text(encoding="utf-8"), None
    except UnicodeDecodeError:
        return None, f"FAIL: actual_output_path is not valid UTF-8 text (configure verification.extractor_cmd?): {output_path}"


def _parse_optional_cmd(raw_val: Any, field_name: str) -> tuple[str, str | None]:
    """Parse an optional string shell command hook."""
    if raw_val is None:
        return "", None
    if not isinstance(raw_val, str):
        return "", f"FAIL: {field_name} must be a string"
    return raw_val.strip(), None


def _resolve_modern_execution_cmd(modern_cmd: str, submit_cmd: str) -> str:
    """Apply optional execution.submit_cmd directly or around {cmd}."""
    if not submit_cmd:
        return modern_cmd
    if "{cmd}" in submit_cmd:
        return submit_cmd.replace("{cmd}", modern_cmd)
    return submit_cmd


def _collect_actual_output(
    spec: OutputSpec,
    stdout_text: str,
    root: Path,
    working_dir: Path,
    timeout_seconds: float,
    *,
    sandbox_backend: str | None = None,
    legacy_path: Path | None = None,
    env: dict[str, str] | None = None,
) -> tuple[str | None, str | None]:
    """Read raw output or transform custom binary/HDF5 output via verification.extractor_cmd."""
    if not spec.extractor_cmd:
        return _read_actual_output(spec.actual_spec, stdout_text, root, working_dir)

    if "{actual_path}" in spec.extractor_cmd and spec.actual_spec.lower() != "stdout":
        work_cand = _resolve_path(spec.actual_spec, working_dir)
        root_cand = _resolve_path(spec.actual_spec, root)
        if not work_cand.is_file() and not root_cand.is_file():
            return None, f"FAIL: actual_output_path file not found: {work_cand}"

    formatted_cmd = (
        spec.extractor_cmd.replace("{actual_path}", spec.actual_spec)
        .replace("{name}", spec.name)
        .replace("{working_dir}", working_dir.as_posix())
    )
    ext_res, ext_err = _run_shell_command(
        formatted_cmd,
        working_dir,
        timeout_seconds,
        f"extractor_cmd ({spec.name})",
        workspace_root=root,
        sandbox_backend=sandbox_backend,
        legacy_path=legacy_path,
        env=env,
    )
    if ext_err is not None:
        return None, ext_err
    assert ext_res is not None
    if ext_res.stdout.strip():
        return ext_res.stdout, None
    if spec.actual_spec.lower() != "stdout":
        return _read_actual_output(spec.actual_spec, stdout_text, root, working_dir)
    return ext_res.stdout, None


def _validate_finite_text_and_numbers(text: str, label: str) -> tuple[list[float] | None, str | None]:
    """Reject empty text, non-finite text tokens (NaN/Inf), and overflowed float values."""
    if not text.strip():
        return None, f"FAIL: {label} is empty"

    bad_tokens = find_non_finite_tokens(text)
    if bad_tokens:
        return None, f"FAIL: Non-finite value ({bad_tokens[0]}) found in {label}"

    numbers = extract_numbers(text)
    for idx, val in enumerate(numbers):
        if not math.isfinite(val):
            return None, f"FAIL: Non-finite numeric value ({val}) at index {idx} in {label}"

    return numbers, None


def _compare_outputs_detailed(
    expected_text: str,
    actual_text: str,
    atol: float,
    rtol: float,
) -> _OutputComparison:
    """Compare expected and actual outputs using atol/rtol, tracking max diff and percentage error."""
    expected_nums, err = _validate_finite_text_and_numbers(expected_text, "golden output")
    if err is not None:
        return _OutputComparison(False, err, None)

    actual_nums, err = _validate_finite_text_and_numbers(actual_text, "modern output")
    if err is not None:
        return _OutputComparison(False, err, None)

    assert expected_nums is not None and actual_nums is not None

    if expected_nums or actual_nums:
        if len(expected_nums) != len(actual_nums):
            return _OutputComparison(
                False,
                f"FAIL: Number count mismatch (expected {len(expected_nums)}, got {len(actual_nums)})",
                None,
                total_values=len(expected_nums),
            )

        max_diff = 0.0
        pct_errors: list[float] = []
        matched_count = 0
        zero_ref_nonzero_count = 0
        first_fail: tuple[int, float, float, float, float, float | None] | None = None

        for idx, (exp, act) in enumerate(zip(expected_nums, actual_nums)):
            diff = abs(act - exp)
            allowed = atol + rtol * abs(exp)
            if diff > max_diff:
                max_diff = diff

            if act == exp:
                pair_pct: float | None = 0.0
            elif exp != 0.0:
                pair_pct = (diff / abs(exp)) * 100.0
            else:
                pair_pct = None
                zero_ref_nonzero_count += 1

            if pair_pct is not None:
                pct_errors.append(pair_pct)

            if diff <= allowed:
                matched_count += 1
            elif first_fail is None:
                first_fail = (idx, exp, act, diff, allowed, pair_pct)

        max_pct: float | None = max(pct_errors) if pct_errors else (0.0 if zero_ref_nonzero_count == 0 else None)
        mean_pct: float | None = statistics.mean(pct_errors) if pct_errors else (0.0 if zero_ref_nonzero_count == 0 else None)
        if zero_ref_nonzero_count > 0 and max_pct == 0.0:
            max_pct = None
            mean_pct = None

        total = len(expected_nums)
        if first_fail is not None:
            f_idx, f_exp, f_act, f_diff, f_allowed, f_pct = first_fail
            pct_str = format_pct_error(f_pct, zero_ref_nonzero=(f_exp == 0.0 and f_act != 0.0))
            return _OutputComparison(
                False,
                f"FAIL: Value mismatch at index {f_idx}: expected {f_exp}, got {f_act} "
                f"(diff={f_diff:.2e}, pct_error={pct_str} > allowed={f_allowed:.2e}, atol={atol:.2e}, rtol={rtol:.2e})",
                max_diff,
                max_pct_error=max_pct,
                mean_pct_error=mean_pct,
                matched_values=matched_count,
                total_values=total,
                first_mismatch_pct_error=f_pct,
                zero_ref_nonzero_count=zero_ref_nonzero_count,
            )

        return _OutputComparison(
            True,
            f"PASS: All {total} numbers matched within tolerance "
            f"(max_diff={max_diff:.2e}, max_pct_error={format_pct_error(max_pct)}, atol={atol:.2e}, rtol={rtol:.2e})",
            max_diff,
            max_pct_error=max_pct,
            mean_pct_error=mean_pct,
            matched_values=matched_count,
            total_values=total,
            zero_ref_nonzero_count=zero_ref_nonzero_count,
        )

    if expected_text.strip() == actual_text.strip():
        return _OutputComparison(True, "PASS: Text output matched exactly.", 0.0, max_pct_error=0.0, mean_pct_error=0.0)

    return _OutputComparison(False, "FAIL: Text output did not match golden output.", None)


def _compare_outputs(
    expected_text: str,
    actual_text: str,
    atol: float,
    rtol: float,
) -> tuple[bool, str, float | None]:
    """Compare expected and actual outputs using atol/rtol or exact text fallback."""
    comp = _compare_outputs_detailed(expected_text, actual_text, atol, rtol)
    return comp.passed, comp.message, comp.max_diff


def _benchmark_command(
    cmd: str,
    cwd: Path,
    timeout_seconds: float,
    runs: int,
    label: str,
    *,
    initial_elapsed: float | None = None,
    workspace_root: Path | None = None,
    sandbox_backend: str | None = None,
    legacy_path: Path | None = None,
    env: dict[str, str] | None = None,
) -> tuple[float | None, str | None, str | None]:
    """Measure average execution time over the requested number of runs."""
    timings: list[float] = []
    used_backend: str | None = None
    remaining = runs
    if initial_elapsed is not None:
        timings.append(initial_elapsed)
        remaining -= 1

    for _ in range(remaining):
        result, err = _run_shell_command(
            cmd,
            cwd,
            timeout_seconds,
            label,
            workspace_root=workspace_root,
            sandbox_backend=sandbox_backend,
            legacy_path=legacy_path,
            env=env,
        )
        if err is not None:
            return None, None, err
        assert result is not None
        timings.append(result.elapsed_seconds)
        if result.sandbox_backend is not None:
            used_backend = result.sandbox_backend

    return statistics.mean(timings), used_backend, None


def _parse_tolerances(verification: dict[str, Any]) -> tuple[float | None, float | None, str | None]:
    """Parse and validate atol and rtol (with fallback for legacy tolerance key)."""
    if "atol" in verification or "rtol" in verification:
        raw_atol = verification.get("atol", 1e-6)
        raw_rtol = verification.get("rtol", 1e-6)
    else:
        raw_atol = verification.get("tolerance", 1e-6)
        raw_rtol = 0.0

    if not _is_valid_number(raw_atol) or float(raw_atol) < 0:
        return None, None, "FAIL: verification.atol must be a non-negative finite number"
    if not _is_valid_number(raw_rtol) or float(raw_rtol) < 0:
        return None, None, "FAIL: verification.rtol must be a non-negative finite number"

    return float(raw_atol), float(raw_rtol), None


def _parse_env(execution: dict[str, Any]) -> tuple[dict[str, str] | None, str | None]:
    """Parse optional execution.env mapping into string key/value pairs."""
    if "env" not in execution or execution["env"] is None:
        return None, None
    raw_env = execution["env"]
    if not isinstance(raw_env, dict):
        return None, "FAIL: execution.env must be a mapping of variable names to values"

    parsed: dict[str, str] = {}
    for key, val in raw_env.items():
        if not isinstance(key, str) or not key.strip():
            return None, "FAIL: execution.env keys must be non-empty strings"
        if isinstance(val, bool) or not isinstance(val, (str, int, float)):
            return None, f"FAIL: execution.env.{key} must be a string or number"
        parsed[key.strip()] = str(val)
    return parsed, None


def _resolve_output_specs(
    verification: dict[str, Any],
    root: Path,
    working_dir: Path,
    default_atol: float,
    default_rtol: float,
    default_extractor_cmd: str = "",
) -> tuple[list[OutputSpec] | None, str | None]:
    """Resolve either multi-file verification.outputs or single-file golden/actual paths."""
    raw_outputs = verification.get("outputs")
    if raw_outputs is not None and not isinstance(raw_outputs, list):
        return None, "FAIL: verification.outputs must be a list"

    if isinstance(raw_outputs, list) and len(raw_outputs) > 0:
        specs: list[OutputSpec] = []
        for idx, entry in enumerate(raw_outputs):
            if not isinstance(entry, dict):
                return None, f"FAIL: verification.outputs[{idx}] must be a mapping"
            name = str(entry.get("name", f"output_{idx}")).strip() or f"output_{idx}"
            golden_raw = str(entry.get("golden_path", "")).strip()
            actual_spec = str(entry.get("actual_path", "")).strip()
            if not golden_raw:
                return None, f"FAIL: verification.outputs[{idx}].golden_path is empty"
            if not actual_spec:
                return None, f"FAIL: verification.outputs[{idx}].actual_path is empty"

            golden_root = _resolve_path(golden_raw, root)
            golden_work = _resolve_path(golden_raw, working_dir)
            golden_path = golden_root if golden_root.is_file() else golden_work
            if not golden_path.is_file():
                return None, f"FAIL: Golden output file not found for '{name}': {golden_root}"

            raw_atol = entry.get("atol", default_atol)
            raw_rtol = entry.get("rtol", default_rtol)
            if raw_atol is None:
                raw_atol = default_atol
            if raw_rtol is None:
                raw_rtol = default_rtol
            if not _is_valid_number(raw_atol) or float(raw_atol) < 0:
                return None, f"FAIL: verification.outputs[{idx}].atol must be a non-negative finite number"
            if not _is_valid_number(raw_rtol) or float(raw_rtol) < 0:
                return None, f"FAIL: verification.outputs[{idx}].rtol must be a non-negative finite number"

            entry_ext, ext_err = _parse_optional_cmd(
                entry.get("extractor_cmd", default_extractor_cmd),
                f"verification.outputs[{idx}].extractor_cmd",
            )
            if ext_err is not None:
                return None, ext_err

            specs.append(
                OutputSpec(
                    name=name,
                    golden_path=golden_path,
                    actual_spec=actual_spec,
                    atol=float(raw_atol),
                    rtol=float(raw_rtol),
                    extractor_cmd=entry_ext,
                )
            )
        return specs, None

    golden_path_raw = str(verification.get("golden_output_path", "")).strip()
    actual_output_spec = str(verification.get("actual_output_path", "stdout")).strip() or "stdout"
    if not golden_path_raw:
        return None, "FAIL: verification.golden_output_path is empty in connector.yaml"

    golden_root = _resolve_path(golden_path_raw, root)
    golden_work = _resolve_path(golden_path_raw, working_dir)
    golden_path = golden_root if golden_root.is_file() else golden_work
    if not golden_path.is_file():
        return None, f"FAIL: Golden output file not found: {golden_root}"

    return [
        OutputSpec(
            name="primary",
            golden_path=golden_path,
            actual_spec=actual_output_spec,
            atol=default_atol,
            rtol=default_rtol,
            extractor_cmd=default_extractor_cmd,
        )
    ], None


def _resolve_sandbox_option(cli_backend: str | None, execution: dict[str, Any]) -> str | None:
    """Resolve sandbox backend from CLI flags or optional execution.sandbox config."""
    if cli_backend is not None:
        return cli_backend
    raw = execution.get("sandbox")
    if raw is True:
        return "auto"
    if isinstance(raw, str) and raw.strip() and raw.strip().lower() not in ("false", "none", "off"):
        return raw.strip().lower()
    return None


def _format_comparison_summary(
    *,
    passed: bool,
    atol: float | None = None,
    rtol: float | None = None,
    max_diff: float | None = None,
    max_pct_error: float | None = None,
    mean_pct_error: float | None = None,
    matched_values: int | None = None,
    total_values: int | None = None,
    legacy_avg: float | None = None,
    modern_avg: float | None = None,
    benchmark_runs: int | None = None,
    sandbox_backend: str | None = None,
    legacy_configured: bool = False,
    error_detail: str | None = None,
    zero_ref_nonzero_count: int = 0,
) -> str:
    """Render an engineer-facing Legacy vs. Modernized benchmark and error comparison block."""
    status_line = "PASS" if passed else "FAIL"
    if total_values is not None and total_values > 0 and matched_values is not None:
        status_line = f"{status_line} ({matched_values}/{total_values} values matched)"

    diff_str = f"{max_diff:.2e}" if max_diff is not None else "N/A"
    if atol is not None and rtol is not None and max_diff is not None:
        diff_str = f"{diff_str} (atol={atol:.2e}, rtol={rtol:.2e})"

    if max_pct_error is not None:
        mean_str = format_pct_error(mean_pct_error)
        extra = f"; +{zero_ref_nonzero_count} zero-ref mismatch" if zero_ref_nonzero_count > 0 else ""
        pct_str = f"max={format_pct_error(max_pct_error)}, mean={mean_str}{extra}"
    elif zero_ref_nonzero_count > 0:
        pct_str = f"N/A (expected=0 on {zero_ref_nonzero_count} value(s); max_abs_diff={diff_str})"
    elif passed:
        pct_str = "0.0000%"
    else:
        pct_str = "N/A (non-numeric, missing, or crash error)"

    runs_suffix = f" (runs={benchmark_runs})" if benchmark_runs else ""
    if legacy_avg is not None:
        legacy_str = f"{legacy_avg:.4f} s{runs_suffix}"
    elif legacy_configured and not passed:
        legacy_str = "skipped on verification FAIL"
    else:
        legacy_str = "not configured"

    if modern_avg is not None:
        modern_label = f"{modern_avg:.4f} s{runs_suffix}" if passed else f"{modern_avg:.4f} s (last run before FAIL)"
    else:
        modern_label = "N/A (did not complete)"

    if legacy_avg is not None and modern_avg is not None and modern_avg > 0 and legacy_avg > 0:
        speedup = legacy_avg / modern_avg
        if legacy_avg >= modern_avg:
            pct = (legacy_avg - modern_avg) / legacy_avg * 100.0
            speed_str = f"{speedup:.2f}x ({pct:.1f}% faster)"
        else:
            pct = (modern_avg - legacy_avg) / legacy_avg * 100.0
            speed_str = f"{speedup:.2f}x ({pct:.1f}% slower)"
    else:
        speed_str = "N/A"

    lines = [
        "BENCHMARK & ERROR COMPARISON (Legacy vs. Modernized)",
        f"  Status         : {status_line}",
    ]
    if not passed and error_detail:
        lines.append(f"  Error Reason   : {error_detail}")
    lines.extend(
        [
            f"  Max Abs Error  : {diff_str}",
            f"  Modern % Error : {pct_str}",
            f"  Legacy Avg     : {legacy_str}",
            f"  Modernized Avg : {modern_label}",
            f"  Speedup        : {speed_str}",
        ]
    )
    if sandbox_backend:
        lines.append(f"  Sandbox        : {sandbox_backend}")
    return "\n".join(lines)


def result_to_dict(
    result: VerificationResult,
    *,
    project_name: str | None = None,
    connector_path: str | Path | None = None,
) -> dict[str, Any]:
    """Serialize a VerificationResult into JSON-friendly metrics for CLI, reports, and MME UI."""
    speedup: float | None = None
    if result.legacy_avg_seconds is not None and result.modern_avg_seconds is not None and result.modern_avg_seconds > 0:
        speedup = round(result.legacy_avg_seconds / result.modern_avg_seconds, 4)

    return {
        "schema_version": "1.0",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "project": project_name or None,
        "connector_path": Path(connector_path).as_posix() if connector_path else None,
        "passed": result.passed,
        "status": "PASS" if result.passed else "FAIL",
        "max_diff": result.max_diff,
        "max_pct_error": result.max_pct_error,
        "mean_pct_error": result.mean_pct_error,
        "matched_values": result.matched_values,
        "total_values": result.total_values,
        "legacy_avg_seconds": result.legacy_avg_seconds,
        "modern_avg_seconds": result.modern_avg_seconds,
        "speedup": speedup,
        "benchmark_runs": result.benchmark_runs,
        "sandbox_backend": result.sandbox_backend,
        "error_detail": result.error_detail,
        "message": result.message,
    }


def _persist_project_benchmark_report(
    result: VerificationResult,
    *,
    root: Path,
    project_name: str,
    connector_path: Path,
    legacy_path: Path | None,
) -> None:
    """Persist benchmark_report.json inside an existing work/<project>/ folder (never touching legacy_path)."""
    if not project_name:
        return
    work_proj_dir = (root / "work" / project_name).resolve()
    if not work_proj_dir.is_dir():
        return
    report_path = (work_proj_dir / "benchmark_report.json").resolve()
    if legacy_path is not None:
        leg_abs = legacy_path.resolve()
        if report_path == leg_abs or report_path.is_relative_to(leg_abs):
            return
    payload = result_to_dict(result, project_name=project_name, connector_path=connector_path)
    try:
        report_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass


def verify_connector(
    connector_path: Path,
    base_dir: Path | None = None,
    sandbox_backend: str | None = None,
) -> VerificationResult:
    """Run build (if configured), numerical verification, and speed benchmarking."""
    root = base_dir if base_dir is not None else Path.cwd()

    if not connector_path.is_file():
        return VerificationResult(False, f"FAIL: Connector file not found: {connector_path}")

    try:
        config = yaml.safe_load(connector_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        return VerificationResult(False, f"FAIL: Could not parse connector YAML: {exc}")

    if not isinstance(config, dict):
        return VerificationResult(False, "FAIL: Connector file must contain a YAML mapping")

    project = config.get("project") if isinstance(config.get("project"), dict) else {}
    execution = config.get("execution")
    verification = config.get("verification")
    if not isinstance(execution, dict) or not isinstance(verification, dict):
        return VerificationResult(False, "FAIL: Missing `execution` or `verification` section in connector.yaml")

    modern_cmd = str(execution.get("modern_run_cmd", "")).strip()
    submit_cmd, submit_err = _parse_optional_cmd(execution.get("submit_cmd"), "execution.submit_cmd")
    if submit_err is not None:
        return VerificationResult(False, submit_err)
    legacy_cmd = str(execution.get("legacy_run_cmd", "")).strip()
    modern_build_cmd = str(execution.get("modern_build_cmd", "")).strip()
    legacy_build_cmd = str(execution.get("legacy_build_cmd", "")).strip()
    working_dir_raw = str(execution.get("working_dir", ".")).strip() or "."

    if not modern_cmd:
        return VerificationResult(False, "FAIL: execution.modern_run_cmd is empty in connector.yaml")
    effective_modern_cmd = _resolve_modern_execution_cmd(modern_cmd, submit_cmd)

    working_dir = _resolve_path(working_dir_raw, root)
    if not working_dir.is_dir():
        return VerificationResult(False, f"FAIL: execution.working_dir does not exist: {working_dir}")

    env_vars, env_err = _parse_env(execution)
    if env_err is not None:
        return VerificationResult(False, env_err)

    legacy_path: Path | None = None
    legacy_path_raw = str(project.get("legacy_path", "")).strip()
    if legacy_path_raw:
        cand = _resolve_path(legacy_path_raw, root)
        if cand.exists():
            legacy_path = cand

    effective_sandbox = _resolve_sandbox_option(sandbox_backend, execution)

    raw_timeout = execution.get("timeout_seconds", 30)
    if not _is_valid_number(raw_timeout) or float(raw_timeout) <= 0:
        return VerificationResult(False, "FAIL: execution.timeout_seconds must be a number > 0")
    timeout_seconds = float(raw_timeout)

    atol, rtol, tol_err = _parse_tolerances(verification)
    if tol_err is not None:
        return VerificationResult(False, tol_err)
    assert atol is not None and rtol is not None

    default_extractor_cmd, ext_err = _parse_optional_cmd(
        verification.get("extractor_cmd"),
        "verification.extractor_cmd",
    )
    if ext_err is not None:
        return VerificationResult(False, ext_err)

    output_specs, spec_err = _resolve_output_specs(
        verification,
        root,
        working_dir,
        atol,
        rtol,
        default_extractor_cmd=default_extractor_cmd,
    )
    if spec_err is not None:
        return VerificationResult(False, spec_err)
    assert output_specs is not None

    benchmark_runs = verification.get("benchmark_runs", 1)
    if isinstance(benchmark_runs, bool) or not isinstance(benchmark_runs, int) or benchmark_runs < 1:
        return VerificationResult(False, "FAIL: verification.benchmark_runs must be an integer >= 1")

    proj_name = str(project.get("name", "")).strip()

    def _fail_with_summary(
        err_msg: str,
        *,
        max_diff_val: float | None = None,
        max_pct_val: float | None = None,
        mean_pct_val: float | None = None,
        matched_val: int | None = None,
        total_val: int | None = None,
        modern_elapsed: float | None = None,
        legacy_avg_val: float | None = None,
        sandbox_val: str | None = None,
        runs_val: int | None = None,
        zero_ref_count: int = 0,
    ) -> VerificationResult:
        summary_block = _format_comparison_summary(
            passed=False,
            atol=atol,
            rtol=rtol,
            max_diff=max_diff_val,
            max_pct_error=max_pct_val,
            mean_pct_error=mean_pct_val,
            matched_values=matched_val,
            total_values=total_val,
            legacy_avg=legacy_avg_val,
            modern_avg=modern_elapsed,
            benchmark_runs=runs_val,
            sandbox_backend=sandbox_val,
            legacy_configured=bool(legacy_cmd),
            error_detail=err_msg,
            zero_ref_nonzero_count=zero_ref_count,
        )
        res = VerificationResult(
            passed=False,
            message=f"{err_msg}\n\n{summary_block}",
            max_diff=max_diff_val,
            legacy_avg_seconds=legacy_avg_val,
            modern_avg_seconds=modern_elapsed,
            max_pct_error=max_pct_val,
            mean_pct_error=mean_pct_val,
            matched_values=matched_val,
            total_values=total_val,
            sandbox_backend=sandbox_val,
            benchmark_runs=runs_val,
            error_detail=err_msg,
        )
        _persist_project_benchmark_report(
            res,
            root=root,
            project_name=proj_name,
            connector_path=connector_path,
            legacy_path=legacy_path,
        )
        return res

    if modern_build_cmd:
        _, build_err = _run_shell_command(
            modern_build_cmd,
            working_dir,
            timeout_seconds,
            "modern_build_cmd",
            workspace_root=root,
            sandbox_backend=effective_sandbox,
            legacy_path=legacy_path,
            env=env_vars,
        )
        if build_err is not None:
            return _fail_with_summary(build_err, sandbox_val=effective_sandbox, runs_val=benchmark_runs)

    modern_run_env = dict(env_vars) if env_vars else {}
    if submit_cmd:
        modern_run_env["AMOHC_RUN_CMD"] = modern_cmd
    effective_env = modern_run_env or None

    first_run, run_err = _run_shell_command(
        effective_modern_cmd,
        working_dir,
        timeout_seconds,
        "submit_cmd" if submit_cmd else "modern_run_cmd",
        workspace_root=root,
        sandbox_backend=effective_sandbox,
        legacy_path=legacy_path,
        env=effective_env,
    )
    if run_err is not None:
        return _fail_with_summary(run_err, sandbox_val=effective_sandbox, runs_val=benchmark_runs)
    assert first_run is not None
    used_backend = first_run.sandbox_backend

    max_diff: float | None = None
    max_pct_error: float | None = None
    weighted_pct_sum = 0.0
    weighted_pct_count = 0
    matched_values = 0
    total_values = 0
    zero_ref_nonzero_total = 0
    per_file_lines: list[str] = []
    single_msg = ""

    for spec in output_specs:
        actual_text, read_err = _collect_actual_output(
            spec,
            first_run.stdout,
            root,
            working_dir,
            timeout_seconds,
            sandbox_backend=effective_sandbox,
            legacy_path=legacy_path,
            env=env_vars,
        )
        if read_err is not None:
            err_msg = f"{read_err} (output={spec.name})" if len(output_specs) > 1 else read_err
            cur_mean = (weighted_pct_sum / weighted_pct_count) if weighted_pct_count > 0 else None
            return _fail_with_summary(
                err_msg,
                max_diff_val=max_diff,
                max_pct_val=max_pct_error,
                mean_pct_val=cur_mean,
                matched_val=matched_values if total_values > 0 else None,
                total_val=total_values if total_values > 0 else None,
                modern_elapsed=first_run.elapsed_seconds,
                sandbox_val=used_backend,
                runs_val=benchmark_runs,
                zero_ref_count=zero_ref_nonzero_total,
            )
        assert actual_text is not None

        expected_text = spec.golden_path.read_text(encoding="utf-8")
        comp = _compare_outputs_detailed(expected_text, actual_text, spec.atol, spec.rtol)
        if comp.max_diff is not None:
            max_diff = comp.max_diff if max_diff is None else max(max_diff, comp.max_diff)
        if comp.max_pct_error is not None:
            max_pct_error = comp.max_pct_error if max_pct_error is None else max(max_pct_error, comp.max_pct_error)
        if comp.mean_pct_error is not None and comp.total_values > 0:
            weighted_pct_sum += comp.mean_pct_error * comp.total_values
            weighted_pct_count += comp.total_values
        matched_values += comp.matched_values
        total_values += comp.total_values
        zero_ref_nonzero_total += comp.zero_ref_nonzero_count

        if not comp.passed:
            fail_msg = f"{comp.message} (output={spec.name})" if len(output_specs) > 1 else comp.message
            cur_mean = (weighted_pct_sum / weighted_pct_count) if weighted_pct_count > 0 else comp.mean_pct_error
            return _fail_with_summary(
                fail_msg,
                max_diff_val=max_diff,
                max_pct_val=max_pct_error,
                mean_pct_val=cur_mean,
                matched_val=matched_values if total_values > 0 else None,
                total_val=total_values if total_values > 0 else None,
                modern_elapsed=first_run.elapsed_seconds,
                sandbox_val=used_backend,
                runs_val=benchmark_runs,
                zero_ref_count=zero_ref_nonzero_total,
            )

        single_msg = comp.message
        diff_display = f"{comp.max_diff:.3e}" if comp.max_diff is not None else "0.000e+00"
        pct_display = format_pct_error(comp.max_pct_error)
        per_file_lines.append(
            f"  - {spec.name}: max_diff={diff_display}, max_pct_error={pct_display} (atol={spec.atol:g}, rtol={spec.rtol:g})"
        )

    mean_pct_error: float | None = (
        weighted_pct_sum / weighted_pct_count
        if weighted_pct_count > 0
        else (0.0 if zero_ref_nonzero_total == 0 else None)
    )
    if len(output_specs) == 1:
        msg = single_msg
    else:
        overall_display = f"{max_diff:.3e}" if max_diff is not None else "0.000e+00"
        overall_pct = format_pct_error(max_pct_error)
        msg = (
            f"PASS: All {len(output_specs)} outputs matched within tolerance "
            f"(max_diff={overall_display}, max_pct_error={overall_pct}).\n"
            + "\n".join(per_file_lines)
        )

    modern_avg, bench_backend, bench_err = _benchmark_command(
        effective_modern_cmd,
        working_dir,
        timeout_seconds,
        benchmark_runs,
        "submit_cmd" if submit_cmd else "modern_run_cmd",
        initial_elapsed=first_run.elapsed_seconds,
        workspace_root=root,
        sandbox_backend=effective_sandbox,
        legacy_path=legacy_path,
        env=effective_env,
    )
    if bench_err is not None:
        return _fail_with_summary(
            bench_err,
            max_diff_val=max_diff,
            max_pct_val=max_pct_error,
            mean_pct_val=mean_pct_error,
            matched_val=matched_values if total_values > 0 else None,
            total_val=total_values if total_values > 0 else None,
            modern_elapsed=first_run.elapsed_seconds,
            sandbox_val=used_backend,
            runs_val=benchmark_runs,
            zero_ref_count=zero_ref_nonzero_total,
        )
    assert modern_avg is not None
    if bench_backend is not None:
        used_backend = bench_backend

    legacy_avg: float | None = None
    if legacy_cmd:
        if legacy_build_cmd:
            _, leg_build_err = _run_shell_command(
                legacy_build_cmd,
                working_dir,
                timeout_seconds,
                "legacy_build_cmd",
                workspace_root=root,
                sandbox_backend=effective_sandbox,
                legacy_path=legacy_path,
                env=env_vars,
            )
            if leg_build_err is not None:
                return _fail_with_summary(
                    leg_build_err,
                    max_diff_val=max_diff,
                    max_pct_val=max_pct_error,
                    mean_pct_val=mean_pct_error,
                    matched_val=matched_values if total_values > 0 else None,
                    total_val=total_values if total_values > 0 else None,
                    modern_elapsed=modern_avg,
                    sandbox_val=used_backend,
                    runs_val=benchmark_runs,
                    zero_ref_count=zero_ref_nonzero_total,
                )

        legacy_avg, leg_backend, leg_err = _benchmark_command(
            legacy_cmd,
            working_dir,
            timeout_seconds,
            benchmark_runs,
            "legacy_run_cmd",
            workspace_root=root,
            sandbox_backend=effective_sandbox,
            legacy_path=legacy_path,
            env=env_vars,
        )
        if leg_err is not None:
            return _fail_with_summary(
                leg_err,
                max_diff_val=max_diff,
                max_pct_val=max_pct_error,
                mean_pct_val=mean_pct_error,
                matched_val=matched_values if total_values > 0 else None,
                total_val=total_values if total_values > 0 else None,
                modern_elapsed=modern_avg,
                sandbox_val=used_backend,
                runs_val=benchmark_runs,
                zero_ref_count=zero_ref_nonzero_total,
            )
        if leg_backend is not None:
            used_backend = leg_backend

    sandbox_suffix = f", sandbox={used_backend}" if used_backend is not None else ""
    if legacy_avg is not None:
        speedup_str = f"{legacy_avg / modern_avg:.2f}x" if modern_avg > 0 else "N/A"
        speed_line = (
            f"SPEED: legacy_avg={legacy_avg:.4f}s modern_avg={modern_avg:.4f}s "
            f"speedup={speedup_str} (runs={benchmark_runs}{sandbox_suffix})"
        )
    else:
        speed_line = (
            f"SPEED: modern_avg={modern_avg:.4f}s "
            f"(runs={benchmark_runs}; legacy_run_cmd not set{sandbox_suffix})"
        )

    summary_block = _format_comparison_summary(
        passed=True,
        atol=atol,
        rtol=rtol,
        max_diff=max_diff,
        max_pct_error=max_pct_error,
        mean_pct_error=mean_pct_error,
        matched_values=matched_values if total_values > 0 else None,
        total_values=total_values if total_values > 0 else None,
        legacy_avg=legacy_avg,
        modern_avg=modern_avg,
        benchmark_runs=benchmark_runs,
        sandbox_backend=used_backend,
        legacy_configured=bool(legacy_cmd),
        zero_ref_nonzero_count=zero_ref_nonzero_total,
    )

    res = VerificationResult(
        passed=True,
        message=f"{msg}\n{speed_line}\n\n{summary_block}",
        max_diff=max_diff,
        legacy_avg_seconds=legacy_avg,
        modern_avg_seconds=modern_avg,
        max_pct_error=max_pct_error,
        mean_pct_error=mean_pct_error,
        matched_values=matched_values if total_values > 0 else None,
        total_values=total_values if total_values > 0 else None,
        sandbox_backend=used_backend,
        benchmark_runs=benchmark_runs,
    )
    _persist_project_benchmark_report(
        res,
        root=root,
        project_name=proj_name,
        connector_path=connector_path,
        legacy_path=legacy_path,
    )
    return res


def main(argv: list[str] | None = None) -> int:
    raw_args = sys.argv[1:] if argv is None else argv
    if not raw_args:
        print(
            "Usage: python tools/verify.py [--sandbox] [--sandbox-backend auto|docker|podman|wsl] "
            "[--json] [--report <path>] <path/to/connector.yaml>"
        )
        return 1

    parser = argparse.ArgumentParser(
        prog="verify.py",
        description="Verify converted modern code against golden output and measure speed.",
    )
    parser.add_argument("connector_path", help="Path to connector.yaml")
    parser.add_argument(
        "--sandbox",
        action="store_true",
        help="Run build and execution commands inside AMOHC sandbox (Docker/Podman/WSL)",
    )
    parser.add_argument(
        "--sandbox-backend",
        choices=ALL_BACKENDS,
        default=None,
        help="Explicit sandbox backend (implies --sandbox)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured verification, benchmark speedup, and percentage-error metrics as JSON.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Optional path inside workspace to write the JSON benchmark and error report.",
    )

    try:
        parsed = parser.parse_args(raw_args)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 1

    conn_path = Path(parsed.connector_path)
    sandbox_backend = parsed.sandbox_backend if parsed.sandbox_backend is not None else ("auto" if parsed.sandbox else None)
    result = verify_connector(conn_path, sandbox_backend=sandbox_backend)

    proj_name: str | None = None
    legacy_path: Path | None = None
    if conn_path.is_file():
        try:
            cfg = yaml.safe_load(conn_path.read_text(encoding="utf-8"))
            if isinstance(cfg, dict) and isinstance(cfg.get("project"), dict):
                proj_name = str(cfg["project"].get("name", "")).strip() or None
                raw_leg = str(cfg["project"].get("legacy_path", "")).strip()
                if raw_leg:
                    legacy_path = _resolve_path(raw_leg, Path.cwd())
        except (OSError, yaml.YAMLError):
            pass

    payload = result_to_dict(result, project_name=proj_name, connector_path=conn_path)
    if parsed.report is not None:
        report_target = _resolve_path(str(parsed.report), Path.cwd()).resolve()
        ws_root = Path.cwd().resolve()
        if legacy_path is not None and (report_target == legacy_path or report_target.is_relative_to(legacy_path)):
            print(f"FAIL: Refusing to write report inside read-only legacy_path: {report_target}")
            return 1
        if report_target != ws_root and not report_target.is_relative_to(ws_root):
            print(f"FAIL: Report output path must live inside workspace: {report_target}")
            return 1
        report_target.parent.mkdir(parents=True, exist_ok=True)
        report_target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    if parsed.json:
        print(json.dumps(payload, indent=2))
    else:
        print(result.message)
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
