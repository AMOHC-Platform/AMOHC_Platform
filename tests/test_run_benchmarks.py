"""Unit tests for tools/run_benchmarks.py discovery, anti-cheat checks, and CLI output."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import run_benchmarks  # noqa: E402
from tools.verify import VerificationResult  # noqa: E402


def _write_benchmark(
    root: Path,
    name: str,
    *,
    language: str = "c",
    golden_text: str = "1.0 2.0\n",
    modern_body: str = "print('1.0 2.0')\n",
    bug_body: str | None = "print('1.0 9.0')\n",
    license_confirmed: bool = True,
    bug_license_confirmed: bool = True,
) -> None:
    """Create an isolated benchmark connector and optional planted-bug fixture under root."""
    legacy_file = root / "examples" / name / "legacy" / f"{name}.src"
    legacy_file.parent.mkdir(parents=True, exist_ok=True)
    legacy_file.write_text("// legacy source\n", encoding="utf-8")

    modern_file = root / "examples" / name / "modern" / f"{name}.py"
    modern_file.parent.mkdir(parents=True, exist_ok=True)
    modern_file.write_text(modern_body, encoding="utf-8")

    tests_dir = root / "examples" / name / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    golden_file = tests_dir / "golden_output.txt"
    golden_file.write_text(golden_text, encoding="utf-8")

    conn_dir = root / "connectors" / name
    conn_dir.mkdir(parents=True, exist_ok=True)
    clean_cfg = {
        "project": {
            "name": name,
            "legacy_language": language,
            "target_language": "python",
            "legacy_path": f"examples/{name}/legacy/{name}.src",
            "modern_output_path": f"examples/{name}/modern",
            "license": "MIT",
            "license_confirmed": license_confirmed,
            "ai_sharing_allowed": True,
        },
        "execution": {
            "working_dir": ".",
            "legacy_build_cmd": "",
            "legacy_run_cmd": f'"{sys.executable}" -c "print(\'1.0 2.0\')"',
            "modern_build_cmd": "",
            "modern_run_cmd": f'"{sys.executable}" "{modern_file}"',
            "timeout_seconds": 10,
        },
        "verification": {
            "golden_output_path": f"examples/{name}/tests/golden_output.txt",
            "actual_output_path": "stdout",
            "atol": 1.0e-6,
            "rtol": 1.0e-6,
            "benchmark_runs": 1,
        },
    }
    (conn_dir / "connector.yaml").write_text(yaml.safe_dump(clean_cfg, sort_keys=False), encoding="utf-8")

    if bug_body is not None:
        bug_file = tests_dir / "planted_bug.py"
        bug_file.write_text(bug_body, encoding="utf-8")
        bug_cfg = {
            "project": {
                "name": f"{name}_planted_bug",
                "legacy_language": language,
                "target_language": "python",
                "legacy_path": f"examples/{name}/legacy/{name}.src",
                "modern_output_path": f"examples/{name}/tests",
                "license": "MIT",
                "license_confirmed": bug_license_confirmed,
                "ai_sharing_allowed": True,
            },
            "execution": {
                "working_dir": ".",
                "legacy_build_cmd": "",
                "legacy_run_cmd": f'"{sys.executable}" -c "print(\'1.0 2.0\')"',
                "modern_build_cmd": "",
                "modern_run_cmd": f'"{sys.executable}" "{bug_file}"',
                "timeout_seconds": 10,
            },
            "verification": {
                "golden_output_path": f"examples/{name}/tests/golden_output.txt",
                "actual_output_path": "stdout",
                "atol": 1.0e-6,
                "rtol": 1.0e-6,
                "benchmark_runs": 1,
            },
        }
        (tests_dir / "planted_bug_connector.yaml").write_text(
            yaml.safe_dump(bug_cfg, sort_keys=False), encoding="utf-8"
        )


def test_discover_benchmarks_skips_template_and_pairs_bugs(tmp_path: Path) -> None:
    """Discovery ignores _template and returns clean + planted_bug cases in sorted order."""
    template_dir = tmp_path / "connectors" / "_template"
    template_dir.mkdir(parents=True)
    (template_dir / "connector.yaml").write_text("project: {}\n", encoding="utf-8")

    _write_benchmark(tmp_path, "demo_c", language="c")
    _write_benchmark(tmp_path, "demo_f90", language="fortran")

    cases = run_benchmarks.discover_benchmarks(tmp_path)
    assert [(c.case_id, c.kind, c.language, c.expected_pass) for c in cases] == [
        ("demo_c", "clean", "c", True),
        ("demo_c_planted_bug", "planted_bug", "c", False),
        ("demo_f90", "clean", "fortran", True),
        ("demo_f90_planted_bug", "planted_bug", "fortran", False),
    ]


def test_suite_passes_with_zero_false_passes(tmp_path: Path) -> None:
    """Clean C/Fortran benchmarks must PASS while planted bugs FAIL -> suite PASS."""
    _write_benchmark(tmp_path, "demo_c", language="c", bug_body="print('1.0 9.0')\n")
    _write_benchmark(tmp_path, "demo_f90", language="fortran", bug_body="print('1.0 Inf')\n")

    suite = run_benchmarks.run_benchmark_suite(base_dir=tmp_path)
    assert suite.passed is True
    assert suite.clean_passed == 2
    assert suite.clean_total == 2
    assert suite.bugs_caught == 2
    assert suite.bugs_total == 2
    assert suite.false_passes == 0

    report = run_benchmarks.format_suite_report(suite)
    assert "status=PASS" in report
    assert "false_passes=0" in report


def test_false_pass_when_planted_bug_passes_fails_suite(tmp_path: Path) -> None:
    """If a planted-bug connector passes verification, false_passes > 0 must FAIL."""
    _write_benchmark(
        tmp_path,
        "demo_c",
        language="c",
        bug_body="print('1.0 2.0')\n",  # Accidentally matches golden output!
    )

    suite = run_benchmarks.run_benchmark_suite(base_dir=tmp_path)
    assert suite.passed is False
    assert suite.clean_passed == 1
    assert suite.bugs_caught == 0
    assert suite.false_passes == 1

    report = run_benchmarks.format_suite_report(suite)
    assert "FALSE PASS" in report
    assert "false_passes=1" in report
    assert "status=FAIL" in report


def test_clean_regression_and_invalid_bug_fixture_both_fail(tmp_path: Path) -> None:
    """A failing clean port or an invalid planted-bug config must both FAIL the suite."""
    _write_benchmark(
        tmp_path,
        "broken_clean",
        modern_body="print('99.0 2.0')\n",
        bug_body="print('1.0 9.0')\n",
    )
    suite_regressed = run_benchmarks.run_benchmark_suite(base_dir=tmp_path)
    assert suite_regressed.passed is False
    assert suite_regressed.clean_passed == 0
    assert suite_regressed.false_passes == 0

    bad_root = tmp_path / "invalid_bug"
    _write_benchmark(bad_root, "demo_c", bug_license_confirmed=False)
    suite_invalid = run_benchmarks.run_benchmark_suite(base_dir=bad_root)
    assert suite_invalid.passed is False
    assert suite_invalid.bugs_caught == 0


def test_missing_benchmarks_or_missing_planted_bugs_fail(tmp_path: Path) -> None:
    """Empty workspace or clean suite without planted-bug coverage must not pass."""
    empty_suite = run_benchmarks.run_benchmark_suite(base_dir=tmp_path)
    assert empty_suite.passed is False
    assert "no benchmark connectors" in (empty_suite.error or "").lower()

    no_bugs_root = tmp_path / "no_bugs"
    _write_benchmark(no_bugs_root, "only_clean", bug_body=None)
    no_bugs_suite = run_benchmarks.run_benchmark_suite(base_dir=no_bugs_root)
    assert no_bugs_suite.passed is False
    assert no_bugs_suite.clean_passed == 1
    assert "no planted-bug" in (no_bugs_suite.error or "").lower()


def test_cli_json_filter_and_sandbox_forwarding(tmp_path: Path, monkeypatch, capsys) -> None:
    """CLI forwards --sandbox-backend, supports --benchmark filtering, and outputs valid JSON."""
    _write_benchmark(tmp_path, "alpha", language="c")
    _write_benchmark(tmp_path, "beta", language="fortran")

    seen_backends: list[str | None] = []

    def fake_verify(connector_path: Path, base_dir: Path | None = None, sandbox_backend: str | None = None):
        seen_backends.append(sandbox_backend)
        is_planted = "planted_bug" in connector_path.name
        return VerificationResult(
            passed=not is_planted,
            message="FAIL: caught" if is_planted else "PASS: exact",
            max_diff=0.0 if not is_planted else 1.0,
            legacy_avg_seconds=0.1 if not is_planted else None,
            modern_avg_seconds=0.2 if not is_planted else None,
            max_pct_error=0.0 if not is_planted else 50.0,
            mean_pct_error=0.0 if not is_planted else 25.0,
        )

    monkeypatch.setattr(run_benchmarks, "verify_connector", fake_verify)
    monkeypatch.chdir(tmp_path)

    exit_code = run_benchmarks.main(["--sandbox-backend", "wsl", "--benchmark", "alpha", "--json"])
    assert exit_code == 0
    assert seen_backends == ["wsl", "wsl"]

    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True
    assert payload["sandbox_backend"] == "wsl"
    assert [case["case_id"] for case in payload["cases"]] == ["alpha", "alpha_planted_bug"]
    assert payload["cases"][0]["max_pct_error"] == 0.0
    assert payload["cases"][0]["speedup"] == 0.5
    assert payload["cases"][1]["max_pct_error"] == 50.0

    report = run_benchmarks.format_suite_report(
        run_benchmarks.run_benchmark_suite(base_dir=tmp_path, sandbox_backend="wsl", only_benchmarks={"alpha"})
    )
    assert "pct_err=0.0000%" in report
    assert "pct_err=50.0000%" in report

    missing_code = run_benchmarks.main(["--benchmark", "nonexistent"])
    assert missing_code == 1
    assert "no matching benchmark" in capsys.readouterr().out.lower()
