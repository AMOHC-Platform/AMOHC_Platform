"""Run all AMOHC C and Fortran benchmarks and planted-bug regression checks."""

from __future__ import annotations

import argparse
import json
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
    print("FAIL: Missing PyYAML. Install dev dependencies with: pip install -r requirements-dev.txt")
    sys.exit(1)

from tools.check_connector import validate_connector  # noqa: E402
from tools.sandbox_run import ALL_BACKENDS  # noqa: E402
from tools.verify import VerificationResult, format_pct_error, verify_connector  # noqa: E402


@dataclass(frozen=True)
class BenchmarkCase:
    """Single clean benchmark or planted-bug regression fixture to verify."""

    case_id: str
    benchmark: str
    kind: str  # "clean" | "planted_bug"
    language: str
    connector_path: Path
    expected_pass: bool


@dataclass(frozen=True)
class BenchmarkCaseResult:
    """Outcome of running one benchmark or planted-bug fixture."""

    case: BenchmarkCase
    passed: bool
    config_valid: bool
    verifier_passed: bool
    false_pass: bool
    summary: str
    message: str
    max_diff: float | None
    legacy_avg_seconds: float | None
    modern_avg_seconds: float | None
    wall_seconds: float
    max_pct_error: float | None = None
    mean_pct_error: float | None = None


@dataclass(frozen=True)
class BenchmarkSuiteResult:
    """Aggregated regression scoreboard across all discovered benchmarks."""

    results: tuple[BenchmarkCaseResult, ...]
    clean_passed: int
    clean_total: int
    bugs_caught: int
    bugs_total: int
    false_passes: int
    total_wall_seconds: float
    passed: bool
    sandbox_backend: str | None
    error: str | None = None


def _read_legacy_language(connector_path: Path, default: str = "unknown") -> str:
    """Best-effort read of project.legacy_language; validation checks report malformed YAML."""
    try:
        data = yaml.safe_load(connector_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return default
    if not isinstance(data, dict):
        return default
    project = data.get("project")
    if not isinstance(project, dict):
        return default
    lang = project.get("legacy_language")
    return lang.strip().lower() if isinstance(lang, str) and lang.strip() else default


def discover_benchmarks(
    base_dir: Path | None = None,
    only_benchmarks: set[str] | None = None,
) -> list[BenchmarkCase]:
    """Discover clean connector benchmarks and paired planted-bug regression fixtures."""
    root = base_dir if base_dir is not None else Path.cwd()
    connectors_dir = root / "connectors"
    examples_dir = root / "examples"
    if not connectors_dir.is_dir():
        return []

    cases: list[BenchmarkCase] = []
    for entry in sorted(connectors_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or entry.name.startswith(("_", ".")):
            continue
        if only_benchmarks is not None and entry.name not in only_benchmarks:
            continue

        connector_path = entry / "connector.yaml"
        if not connector_path.is_file():
            continue

        lang = _read_legacy_language(connector_path)
        cases.append(
            BenchmarkCase(
                case_id=entry.name,
                benchmark=entry.name,
                kind="clean",
                language=lang,
                connector_path=connector_path,
                expected_pass=True,
            )
        )

        tests_dir = examples_dir / entry.name / "tests"
        if not tests_dir.is_dir():
            continue
        for bug_cfg in sorted(tests_dir.glob("planted_bug*connector*.yaml"), key=lambda p: p.name):
            suffix = "planted_bug" if bug_cfg.stem == "planted_bug_connector" else bug_cfg.stem
            bug_lang = _read_legacy_language(bug_cfg, default=lang)
            cases.append(
                BenchmarkCase(
                    case_id=f"{entry.name}_{suffix}",
                    benchmark=entry.name,
                    kind="planted_bug",
                    language=bug_lang,
                    connector_path=bug_cfg,
                    expected_pass=False,
                )
            )

    return cases


def _first_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[0] if lines else ""


def run_benchmark_case(
    case: BenchmarkCase,
    base_dir: Path,
    *,
    sandbox_backend: str | None = None,
) -> BenchmarkCaseResult:
    """Validate and execute one benchmark case, guarding against broken configs or false passes."""
    start = time.perf_counter()
    validation_errors = validate_connector(case.connector_path, base_dir=base_dir)
    if validation_errors:
        elapsed = time.perf_counter() - start
        msg = f"FAIL: Invalid connector config ({len(validation_errors)} error(s)): {validation_errors[0]}"
        return BenchmarkCaseResult(
            case=case,
            passed=False,
            config_valid=False,
            verifier_passed=False,
            false_pass=False,
            summary=msg,
            message="\n".join([msg, *validation_errors]),
            max_diff=None,
            legacy_avg_seconds=None,
            modern_avg_seconds=None,
            wall_seconds=elapsed,
        )

    result: VerificationResult = verify_connector(
        case.connector_path,
        base_dir=base_dir,
        sandbox_backend=sandbox_backend,
    )
    elapsed = time.perf_counter() - start

    if case.expected_pass:
        case_passed = result.passed
        false_pass = False
    else:
        false_pass = result.passed
        case_passed = not result.passed

    summary = _first_line(result.message)
    if false_pass:
        summary = f"FALSE PASS (expected FAIL): {summary}"

    return BenchmarkCaseResult(
        case=case,
        passed=case_passed,
        config_valid=True,
        verifier_passed=result.passed,
        false_pass=false_pass,
        summary=summary,
        message=result.message,
        max_diff=result.max_diff,
        legacy_avg_seconds=result.legacy_avg_seconds,
        modern_avg_seconds=result.modern_avg_seconds,
        wall_seconds=elapsed,
        max_pct_error=result.max_pct_error,
        mean_pct_error=result.mean_pct_error,
    )


def run_benchmark_suite(
    base_dir: Path | None = None,
    *,
    sandbox_backend: str | None = None,
    only_benchmarks: set[str] | None = None,
    require_planted_bug: bool = True,
) -> BenchmarkSuiteResult:
    """Run all discovered clean benchmarks and planted-bug checks and aggregate the scoreboard."""
    root = base_dir if base_dir is not None else Path.cwd()
    cases = discover_benchmarks(root, only_benchmarks=only_benchmarks)

    if not cases:
        if only_benchmarks:
            names = ", ".join(sorted(only_benchmarks))
            empty_msg = f"FAIL: No matching benchmark connectors found for --benchmark ({names})."
        else:
            empty_msg = "FAIL: No benchmark connectors discovered under connectors/*/connector.yaml."
        return BenchmarkSuiteResult(
            results=(),
            clean_passed=0,
            clean_total=0,
            bugs_caught=0,
            bugs_total=0,
            false_passes=0,
            total_wall_seconds=0.0,
            passed=False,
            sandbox_backend=sandbox_backend,
            error=empty_msg,
        )

    suite_start = time.perf_counter()
    results = tuple(
        run_benchmark_case(case, root, sandbox_backend=sandbox_backend)
        for case in cases
    )
    total_wall = time.perf_counter() - suite_start

    clean_results = [res for res in results if res.case.expected_pass]
    bug_results = [res for res in results if not res.case.expected_pass]

    clean_total = len(clean_results)
    clean_passed = sum(1 for res in clean_results if res.passed)
    bugs_total = len(bug_results)
    bugs_caught = sum(1 for res in bug_results if res.passed)
    false_passes = sum(1 for res in results if res.false_pass)

    error: str | None = None
    if clean_total == 0:
        error = "FAIL: No clean benchmark cases were executed."
    elif require_planted_bug and bugs_total == 0:
        error = "FAIL: No planted-bug regression fixtures were found; anti-cheat coverage cannot be verified."

    suite_passed = (
        error is None
        and clean_passed == clean_total
        and bugs_caught == bugs_total
        and false_passes == 0
    )

    return BenchmarkSuiteResult(
        results=results,
        clean_passed=clean_passed,
        clean_total=clean_total,
        bugs_caught=bugs_caught,
        bugs_total=bugs_total,
        false_passes=false_passes,
        total_wall_seconds=total_wall,
        passed=suite_passed,
        sandbox_backend=sandbox_backend,
        error=error,
    )


def _format_timing(res: BenchmarkCaseResult) -> str:
    if res.legacy_avg_seconds is not None and res.modern_avg_seconds is not None and res.modern_avg_seconds > 0:
        speedup = res.legacy_avg_seconds / res.modern_avg_seconds
        return (
            f"legacy={res.legacy_avg_seconds:.4f}s "
            f"modern={res.modern_avg_seconds:.4f}s "
            f"({speedup:.2f}x)"
        )
    if res.modern_avg_seconds is not None:
        return f"modern={res.modern_avg_seconds:.4f}s"
    return "-"


def format_suite_report(suite: BenchmarkSuiteResult) -> str:
    """Format a human-readable benchmark scoreboard and summary."""
    if suite.error and not suite.results:
        return suite.error

    mode_label = f"sandbox={suite.sandbox_backend}" if suite.sandbox_backend else "native"
    lines = [f"AMOHC Benchmark Suite ({len(suite.results)} case(s), mode={mode_label})"]

    needs_sandbox_hint = False
    for res in suite.results:
        status_tag = "PASS" if res.passed else "FAIL"
        expected_label = "expected PASS" if res.case.expected_pass else "expected FAIL"
        actual_label = "PASS" if res.verifier_passed else "FAIL"
        diff_label = f"{res.max_diff:.2e}" if res.max_diff is not None else "-"
        pct_label = format_pct_error(res.max_pct_error) if (res.max_pct_error is not None or res.max_diff is not None) else "-"
        timing_label = _format_timing(res)
        lines.append(
            f"[{status_tag}] {res.case.case_id} ({res.case.language}, {res.case.kind}): "
            f"verifier={actual_label} ({expected_label}) | max_diff={diff_label} | "
            f"pct_err={pct_label} | timing={timing_label} | wall={res.wall_seconds:.2f}s"
        )
        lines.append(f"       {res.summary}")
        if not res.passed and suite.sandbox_backend is None:
            lowered = res.message.lower()
            if "winerror 4551" in lowered or "not recognized as an internal or external command" in lowered or "exited with code 1" in lowered:
                needs_sandbox_hint = True

    if suite.error:
        lines.append(suite.error)

    overall_tag = "PASS" if suite.passed else "FAIL"
    lines.append(
        f"SUMMARY: clean={suite.clean_passed}/{suite.clean_total} PASS | "
        f"planted_bugs_caught={suite.bugs_caught}/{suite.bugs_total} | "
        f"false_passes={suite.false_passes} | "
        f"wall={suite.total_wall_seconds:.2f}s | status={overall_tag}"
    )
    if not suite.passed and needs_sandbox_hint:
        lines.append(
            "Tip: Pass --sandbox (or --sandbox-backend wsl|docker|podman) when running compiled C/Fortran binaries on Windows."
        )
    return "\n".join(lines)


def _display_connector_path(path: Path, base_dir: Path | None) -> str:
    if base_dir is not None:
        try:
            return path.resolve().relative_to(base_dir.resolve()).as_posix()
        except ValueError:
            pass
    return path.as_posix()


def suite_to_dict(suite: BenchmarkSuiteResult, base_dir: Path | None = None) -> dict[str, Any]:
    """Serialize a BenchmarkSuiteResult to a JSON-friendly dictionary."""
    return {
        "passed": suite.passed,
        "clean_passed": suite.clean_passed,
        "clean_total": suite.clean_total,
        "bugs_caught": suite.bugs_caught,
        "bugs_total": suite.bugs_total,
        "false_passes": suite.false_passes,
        "total_wall_seconds": round(suite.total_wall_seconds, 4),
        "sandbox_backend": suite.sandbox_backend,
        "error": suite.error,
        "cases": [
            {
                "case_id": res.case.case_id,
                "benchmark": res.case.benchmark,
                "kind": res.case.kind,
                "language": res.case.language,
                "connector_path": _display_connector_path(res.case.connector_path, base_dir),
                "expected_pass": res.case.expected_pass,
                "passed": res.passed,
                "config_valid": res.config_valid,
                "verifier_passed": res.verifier_passed,
                "false_pass": res.false_pass,
                "summary": res.summary,
                "max_diff": res.max_diff,
                "max_pct_error": res.max_pct_error,
                "mean_pct_error": res.mean_pct_error,
                "legacy_avg_seconds": res.legacy_avg_seconds,
                "modern_avg_seconds": res.modern_avg_seconds,
                "speedup": (
                    round(res.legacy_avg_seconds / res.modern_avg_seconds, 4)
                    if (res.legacy_avg_seconds is not None and res.modern_avg_seconds is not None and res.modern_avg_seconds > 0)
                    else None
                ),
                "wall_seconds": round(res.wall_seconds, 4),
            }
            for res in suite.results
        ],
    }


def _resolve_default_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "connectors").is_dir():
        return cwd
    return REPO_ROOT


def main(argv: list[str] | None = None) -> int:
    raw_args = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(
        prog="run_benchmarks.py",
        description="Run all C and Fortran AMOHC benchmarks and planted-bug anti-cheat checks.",
    )
    parser.add_argument(
        "--sandbox",
        action="store_true",
        help="Run verification inside AMOHC sandbox (Docker/Podman/WSL)",
    )
    parser.add_argument(
        "--sandbox-backend",
        choices=ALL_BACKENDS,
        default=None,
        help="Explicit sandbox backend (implies --sandbox)",
    )
    parser.add_argument(
        "--benchmark",
        action="append",
        default=None,
        help="Filter to specific benchmark name(s) under connectors/ (repeatable)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print structured JSON summary instead of human-readable table",
    )

    try:
        parsed = parser.parse_args(raw_args)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 1

    sandbox_backend = (
        parsed.sandbox_backend
        if parsed.sandbox_backend is not None
        else ("auto" if parsed.sandbox else None)
    )
    only = set(parsed.benchmark) if parsed.benchmark else None
    root = _resolve_default_root()
    suite = run_benchmark_suite(
        base_dir=root,
        sandbox_backend=sandbox_backend,
        only_benchmarks=only,
    )
    if parsed.json:
        print(json.dumps(suite_to_dict(suite, base_dir=root), indent=2))
    else:
        print(format_suite_report(suite))
    return 0 if suite.passed else 1


if __name__ == "__main__":
    sys.exit(main())
