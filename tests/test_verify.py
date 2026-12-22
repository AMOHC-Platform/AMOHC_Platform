"""Unit tests for strict verification and runtime timing in tools/verify.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.verify import main, verify_connector  # noqa: E402


def _make_connector(
    tmp_path: Path,
    golden_text: str,
    modern_script_body: str,
    *,
    legacy_script_body: str = "print('1.0 2.0')",
    actual_output_path: str = "stdout",
    atol: float = 1.0e-6,
    rtol: float = 1.0e-6,
    timeout_seconds: float = 5.0,
    benchmark_runs: int = 2,
) -> Path:
    """Create an isolated temporary connector.yaml with legacy, modern, and golden files."""
    legacy_file = tmp_path / "legacy.py"
    legacy_file.write_text(legacy_script_body, encoding="utf-8")

    modern_file = tmp_path / "modern.py"
    modern_file.write_text(modern_script_body, encoding="utf-8")

    golden_file = tmp_path / "golden_output.txt"
    golden_file.write_text(golden_text, encoding="utf-8")

    config = {
        "project": {
            "name": "verify_test",
            "legacy_language": "python",
            "target_language": "python",
            "legacy_path": str(legacy_file),
            "modern_output_path": str(modern_file),
            "license": "MIT",
            "license_confirmed": True,
            "ai_sharing_allowed": True,
        },
        "execution": {
            "working_dir": str(tmp_path),
            "legacy_build_cmd": "",
            "legacy_run_cmd": f'"{sys.executable}" "{legacy_file}"',
            "modern_build_cmd": "",
            "modern_run_cmd": f'"{sys.executable}" "{modern_file}"',
            "timeout_seconds": timeout_seconds,
        },
        "verification": {
            "golden_output_path": str(golden_file),
            "actual_output_path": actual_output_path,
            "atol": atol,
            "rtol": rtol,
            "benchmark_runs": benchmark_runs,
        },
    }

    connector_path = tmp_path / "connector.yaml"
    connector_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return connector_path


def test_exact_match_passes_and_reports_speedup(tmp_path: Path, capsys) -> None:
    """Exact numerical output should PASS and print legacy vs. modern speedup."""
    connector = _make_connector(
        tmp_path,
        golden_text="step=1 value=10.5\n",
        modern_script_body="print('step=1 value=10.5')\n",
        legacy_script_body="print('step=1 value=10.5')\n",
    )
    exit_code = main([str(connector)])
    out = capsys.readouterr().out
    assert exit_code == 0
    assert "PASS:" in out
    assert "SPEED: legacy_avg=" in out
    assert "modern_avg=" in out
    assert "speedup=" in out


def test_small_rounding_within_atol_and_rtol_passes(tmp_path: Path) -> None:
    """Small rounding differences inside |new - old| <= atol + rtol * |old| must PASS."""
    # For 1.0e8 with rtol=1e-6 and atol=1e-6, allowed diff is 100.000001; diff=50.0 passes.
    connector = _make_connector(
        tmp_path,
        golden_text="tiny=0.0 huge=100000000.0\n",
        modern_script_body="print('tiny=5e-7 huge=100000050.0')\n",
        legacy_script_body="print('tiny=0.0 huge=100000000.0')\n",
        atol=1.0e-6,
        rtol=1.0e-6,
    )
    result = verify_connector(connector, base_dir=tmp_path)
    assert result.passed is True
    assert result.message.startswith("PASS:")


def test_file_output_via_actual_output_path_passes(tmp_path: Path) -> None:
    """Verifier should read and pass numeric output written to actual_output_path."""
    connector = _make_connector(
        tmp_path,
        golden_text="1.25 2.50\n",
        modern_script_body=(
            "from pathlib import Path\n"
            "Path('out.txt').write_text('1.25 2.50\\n', encoding='utf-8')\n"
        ),
        actual_output_path="out.txt",
    )
    result = verify_connector(connector, base_dir=tmp_path)
    assert result.passed is True
    assert "PASS:" in result.message


def test_missing_actual_output_file_fails(tmp_path: Path) -> None:
    """Missing actual_output_path file must FAIL instead of falling back to stdout."""
    connector = _make_connector(
        tmp_path,
        golden_text="1.25 2.50\n",
        modern_script_body="print('1.25 2.50')\n",
        actual_output_path="missing_out.txt",
    )
    result = verify_connector(connector, base_dir=tmp_path)
    assert result.passed is False
    assert "not found" in result.message.lower()


@pytest.mark.parametrize(
    "bad_output",
    [
        "step=1 value=NaN\n",
        "step=1 value=nan\n",
        "step=1 value=Inf\n",
        "step=1 value=-Inf\n",
        "step=1 value=1e500\n",
    ],
)
def test_nan_inf_and_overflow_fail(tmp_path: Path, bad_output: str) -> None:
    """Any NaN, Inf, -Inf, or float overflow token must immediately FAIL."""
    connector = _make_connector(
        tmp_path,
        golden_text="step=1 value=1.0\n",
        modern_script_body=f"print({bad_output.strip()!r})\n",
    )
    result = verify_connector(connector, base_dir=tmp_path)
    assert result.passed is False
    assert "non-finite" in result.message.lower()


def test_empty_output_and_crash_fail(tmp_path: Path) -> None:
    """Empty stdout and non-zero exit codes must both FAIL."""
    empty_connector = _make_connector(
        tmp_path,
        golden_text="1.0\n",
        modern_script_body="pass\n",
    )
    empty_res = verify_connector(empty_connector, base_dir=tmp_path)
    assert empty_res.passed is False
    assert "empty" in empty_res.message.lower()

    crash_connector = _make_connector(
        tmp_path,
        golden_text="1.0\n",
        modern_script_body="import sys; sys.stderr.write('boom\\n'); sys.exit(2)\n",
    )
    crash_res = verify_connector(crash_connector, base_dir=tmp_path)
    assert crash_res.passed is False
    assert "exited with code 2" in crash_res.message


def test_count_mismatch_fails(tmp_path: Path) -> None:
    """Different number of printed values than golden output must FAIL."""
    connector = _make_connector(
        tmp_path,
        golden_text="1.0 2.0 3.0\n",
        modern_script_body="print('1.0 2.0')\n",
    )
    result = verify_connector(connector, base_dir=tmp_path)
    assert result.passed is False
    assert "count mismatch" in result.message.lower()


def test_value_outside_tolerance_fails(tmp_path: Path, capsys) -> None:
    """A wrong number outside atol + rtol * |old| must FAIL with exit code 1."""
    connector = _make_connector(
        tmp_path,
        golden_text="1.0 2.0\n",
        modern_script_body="print('1.0 2.5')\n",
        atol=1.0e-6,
        rtol=1.0e-6,
    )
    exit_code = main([str(connector)])
    out = capsys.readouterr().out
    assert exit_code == 1
    assert "FAIL: Value mismatch" in out


def test_timeout_fails(tmp_path: Path) -> None:
    """A process exceeding execution.timeout_seconds must FAIL cleanly."""
    connector = _make_connector(
        tmp_path,
        golden_text="1.0\n",
        modern_script_body="import time; time.sleep(2.0); print('1.0')\n",
        timeout_seconds=0.1,
    )
    result = verify_connector(connector, base_dir=tmp_path)
    assert result.passed is False
    assert "timed out" in result.message.lower()


def test_multifile_outputs_and_env_pass(tmp_path: Path) -> None:
    """Multi-file verification.outputs and execution.env must PASS when all files match."""
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True)
    golden_dir = tmp_path / "golden"
    golden_dir.mkdir(parents=True)
    (golden_dir / "keThZ.dat").write_text("2.0 4.0\n", encoding="utf-8")
    (golden_dir / "torque.dat").write_text("6.0\n", encoding="utf-8")

    script = work_dir / "run.py"
    script.write_text(
        "import os\n"
        "from pathlib import Path\n"
        "scale = float(os.environ['AMOHC_SCALE'])\n"
        "Path('keThZ.dat').write_text(f'{1.0 * scale} {2.0 * scale}\\n', encoding='utf-8')\n"
        "Path('torque.dat').write_text(f'{3.0 * scale}\\n', encoding='utf-8')\n",
        encoding="utf-8",
    )

    connector = tmp_path / "connector.yaml"
    connector.write_text(
        yaml.safe_dump(
            {
                "project": {"name": "multifile_demo", "legacy_language": "fortran", "target_language": "python"},
                "execution": {
                    "working_dir": str(work_dir),
                    "modern_run_cmd": f'"{sys.executable}" "{script}"',
                    "env": {"AMOHC_SCALE": "2"},
                    "timeout_seconds": 10,
                },
                "verification": {
                    "outputs": [
                        {
                            "name": "keThZ",
                            "golden_path": str(golden_dir / "keThZ.dat"),
                            "actual_path": "keThZ.dat",
                            "atol": 1.0e-6,
                            "rtol": 1.0e-6,
                        },
                        {
                            "name": "torque",
                            "golden_path": str(golden_dir / "torque.dat"),
                            "actual_path": "torque.dat",
                        },
                    ],
                    "atol": 1.0e-6,
                    "rtol": 1.0e-6,
                    "benchmark_runs": 1,
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    result = verify_connector(connector, base_dir=tmp_path)
    assert result.passed is True
    assert "All 2 outputs matched" in result.message
    assert "keThZ:" in result.message
    assert "torque:" in result.message
    assert "SPEED:" in result.message


def test_multifile_partial_missing_file_fails(tmp_path: Path) -> None:
    """Missing any single file in verification.outputs must FAIL."""
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True)
    golden_dir = tmp_path / "golden"
    golden_dir.mkdir(parents=True)
    (golden_dir / "keThZ.dat").write_text("1.0\n", encoding="utf-8")
    (golden_dir / "torque.dat").write_text("2.0\n", encoding="utf-8")

    script = work_dir / "run.py"
    script.write_text("from pathlib import Path\nPath('keThZ.dat').write_text('1.0\\n', encoding='utf-8')\n", encoding="utf-8")

    connector = tmp_path / "connector.yaml"
    connector.write_text(
        yaml.safe_dump(
            {
                "project": {"name": "partial_missing"},
                "execution": {
                    "working_dir": str(work_dir),
                    "modern_run_cmd": f'"{sys.executable}" "{script}"',
                    "timeout_seconds": 10,
                },
                "verification": {
                    "outputs": [
                        {
                            "name": "keThZ",
                            "golden_path": str(golden_dir / "keThZ.dat"),
                            "actual_path": "keThZ.dat",
                        },
                        {
                            "name": "torque",
                            "golden_path": str(golden_dir / "torque.dat"),
                            "actual_path": "torque.dat",
                        },
                    ],
                    "atol": 1.0e-6,
                    "rtol": 1.0e-6,
                    "benchmark_runs": 1,
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    result = verify_connector(connector, base_dir=tmp_path)
    assert result.passed is False
    assert "not found" in result.message.lower()
    assert "torque" in result.message


def test_multifile_per_file_tolerance_fails(tmp_path: Path) -> None:
    """A tight per-file tolerance in verification.outputs must FAIL even if defaults are looser."""
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True)
    golden_dir = tmp_path / "golden"
    golden_dir.mkdir(parents=True)
    (golden_dir / "keThZ.dat").write_text("1.0\n", encoding="utf-8")
    (golden_dir / "torque.dat").write_text("2.0\n", encoding="utf-8")

    script = work_dir / "run.py"
    script.write_text(
        "from pathlib import Path\n"
        "Path('keThZ.dat').write_text('1.0\\n', encoding='utf-8')\n"
        "Path('torque.dat').write_text('2.0001\\n', encoding='utf-8')\n",
        encoding="utf-8",
    )

    connector = tmp_path / "connector.yaml"
    connector.write_text(
        yaml.safe_dump(
            {
                "project": {"name": "tight_tol"},
                "execution": {
                    "working_dir": str(work_dir),
                    "modern_run_cmd": f'"{sys.executable}" "{script}"',
                    "timeout_seconds": 10,
                },
                "verification": {
                    "outputs": [
                        {
                            "name": "keThZ",
                            "golden_path": str(golden_dir / "keThZ.dat"),
                            "actual_path": "keThZ.dat",
                        },
                        {
                            "name": "torque",
                            "golden_path": str(golden_dir / "torque.dat"),
                            "actual_path": "torque.dat",
                            "atol": 1.0e-7,
                            "rtol": 1.0e-7,
                        },
                    ],
                    "atol": 1.0e-2,
                    "rtol": 1.0e-2,
                    "benchmark_runs": 1,
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    result = verify_connector(connector, base_dir=tmp_path)
    assert result.passed is False
    assert "torque" in result.message


def test_adapter_extractor_cmd_hook_passes_and_rejects_nan_or_bad_numbers(tmp_path: Path) -> None:
    """Adapter-local extractor_cmd converts custom binary outputs cleanly and still catches NaN/mismatch."""
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True)
    golden_file = tmp_path / "golden_output.txt"
    golden_file.write_text("p0=1.250000 p1=2.500000\n", encoding="utf-8")

    extractor_dir = tmp_path / "connectors" / "demo_bin" / "tools"
    extractor_dir.mkdir(parents=True)
    extractor_script = extractor_dir / "extract_probe.py"
    extractor_script.write_text(
        "\n".join(
            [
                "import struct, sys",
                "from pathlib import Path",
                "a, b = struct.unpack('<dd', Path(sys.argv[1]).read_bytes())",
                "print(f'p0={a:.6f} p1={b:.6f}')",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    modern_script = tmp_path / "write_probe.py"
    modern_script.write_text(
        "import struct\nfrom pathlib import Path\n"
        "Path('probe.bin').write_bytes(struct.pack('<dd', 1.25, 2.50))\n",
        encoding="utf-8",
    )

    connector = tmp_path / "connector.yaml"
    cfg = {
        "project": {"name": "demo_bin"},
        "execution": {
            "working_dir": str(work_dir),
            "modern_run_cmd": f'"{sys.executable}" "{modern_script}"',
            "timeout_seconds": 10,
        },
        "verification": {
            "golden_output_path": str(golden_file),
            "actual_output_path": "probe.bin",
            "extractor_cmd": f'"{sys.executable}" "{extractor_script}" "{{actual_path}}"',
            "atol": 1.0e-6,
            "rtol": 1.0e-6,
            "benchmark_runs": 1,
        },
    }
    connector.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")

    pass_res = verify_connector(connector, base_dir=tmp_path)
    assert pass_res.passed is True
    assert pass_res.max_diff == 0.0

    # Planted NaN inside binary probe must still FAIL
    modern_script.write_text(
        "import struct\nfrom pathlib import Path\n"
        "Path('probe.bin').write_bytes(struct.pack('<dd', 1.25, float('nan')))\n",
        encoding="utf-8",
    )
    nan_res = verify_connector(connector, base_dir=tmp_path)
    assert nan_res.passed is False
    assert "non-finite" in nan_res.message.lower()

    # Planted numeric drift inside binary probe must still FAIL
    modern_script.write_text(
        "import struct\nfrom pathlib import Path\n"
        "Path('probe.bin').write_bytes(struct.pack('<dd', 1.25, 9.99))\n",
        encoding="utf-8",
    )
    bad_res = verify_connector(connector, base_dir=tmp_path)
    assert bad_res.passed is False
    assert "mismatch" in bad_res.message.lower()


def test_submit_cmd_wrapper_and_multifile_extractor_cmd(tmp_path: Path) -> None:
    """execution.submit_cmd wraps modern_run_cmd and per-output extractor_cmd verifies multiple files."""
    work_dir = tmp_path / "work"
    work_dir.mkdir(parents=True)
    golden_dir = tmp_path / "golden"
    golden_dir.mkdir(parents=True)
    (golden_dir / "a.txt").write_text("10.0\n", encoding="utf-8")
    (golden_dir / "b.txt").write_text("20.0\n", encoding="utf-8")

    wrapper = tmp_path / "submit_wrapper.py"
    wrapper.write_text(
        "import os, subprocess, sys\nfrom pathlib import Path\n"
        "Path('submitted.flag').write_text(os.environ.get('AMOHC_RUN_CMD', ''), encoding='utf-8')\n"
        "sys.exit(subprocess.call(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    modern = tmp_path / "run_sim.py"
    modern.write_text(
        "from pathlib import Path\n"
        "Path('a.raw').write_text('RAW:10.0\\n', encoding='utf-8')\n"
        "Path('b.raw').write_text('RAW:20.0\\n', encoding='utf-8')\n",
        encoding="utf-8",
    )
    ext = tmp_path / "strip_prefix.py"
    ext.write_text(
        "import sys\nfrom pathlib import Path\n"
        "print(Path(sys.argv[1]).read_text(encoding='utf-8').split(':', 1)[1].strip())\n",
        encoding="utf-8",
    )

    connector = tmp_path / "connector.yaml"
    connector.write_text(
        yaml.safe_dump(
            {
                "project": {"name": "hooks_demo"},
                "execution": {
                    "working_dir": str(work_dir),
                    "modern_run_cmd": f'"{sys.executable}" "{modern}"',
                    "submit_cmd": f'"{sys.executable}" "{wrapper}" {{cmd}}',
                    "timeout_seconds": 10,
                },
                "verification": {
                    "outputs": [
                        {
                            "name": "field_a",
                            "golden_path": str(golden_dir / "a.txt"),
                            "actual_path": "a.raw",
                            "extractor_cmd": f'"{sys.executable}" "{ext}" "{{actual_path}}"',
                        },
                        {
                            "name": "field_b",
                            "golden_path": str(golden_dir / "b.txt"),
                            "actual_path": "b.raw",
                            "extractor_cmd": f'"{sys.executable}" "{ext}" "{{actual_path}}"',
                        },
                    ],
                    "atol": 1.0e-6,
                    "rtol": 1.0e-6,
                    "benchmark_runs": 1,
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    result = verify_connector(connector, base_dir=tmp_path)
    assert result.passed is True
    assert (work_dir / "submitted.flag").is_file()


def test_percentage_error_comparison_json_report_and_work_persistence(tmp_path: Path, monkeypatch, capsys) -> None:
    """verify.py reports max/mean % error, comparison summary on PASS and FAIL, JSON, and persists work report."""
    # 1. Exact PASS within tolerance with nonzero tiny drift -> verifies % error math & persisted work/<proj>/benchmark_report.json
    pass_ws = tmp_path / "ws_pass"
    work_dir = pass_ws / "work" / "verify_test"
    work_dir.mkdir(parents=True)
    conn_pass = _make_connector(
        pass_ws,
        golden_text="100.0 200.0\n",
        modern_script_body="print('100.00001 200.0')\n",
        legacy_script_body="print('100.0 200.0')\n",
        atol=1.0e-4,
        rtol=1.0e-4,
    )
    monkeypatch.chdir(pass_ws)
    assert main(["--json", "--report", "work/verify_test/custom_report.json", str(conn_pass)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["passed"] is True
    assert payload["max_pct_error"] == pytest.approx(1.0e-5, rel=1.0e-4)
    assert payload["mean_pct_error"] == pytest.approx(5.0e-6, rel=1.0e-4)
    assert payload["matched_values"] == 2
    assert payload["total_values"] == 2
    assert "BENCHMARK & ERROR COMPARISON (Legacy vs. Modernized)" in payload["message"]
    assert "Modern % Error" in payload["message"]
    assert (work_dir / "benchmark_report.json").is_file()
    assert (work_dir / "custom_report.json").is_file()

    # 2. FAIL value mismatch -> reports failing index % error + max/mean % error + comparison block
    fail_ws = tmp_path / "ws_fail"
    fail_ws.mkdir()
    conn_fail = _make_connector(
        fail_ws,
        golden_text="10.0 20.0\n",
        modern_script_body="print('10.0 25.0')\n",
        legacy_script_body="print('10.0 20.0')\n",
        atol=1.0e-6,
        rtol=1.0e-6,
    )
    monkeypatch.chdir(fail_ws)
    assert main([str(conn_fail)]) == 1
    fail_out = capsys.readouterr().out
    assert "pct_error=25.0000%" in fail_out
    assert "BENCHMARK & ERROR COMPARISON (Legacy vs. Modernized)" in fail_out
    assert "max=25.0000%, mean=12.5000%" in fail_out

    # 3. Zero-reference mismatch -> handles expected=0 without emitting NaN/Inf tokens
    zero_ws = tmp_path / "ws_zero"
    zero_ws.mkdir()
    conn_zero = _make_connector(
        zero_ws,
        golden_text="0.0 10.0\n",
        modern_script_body="print('1.0 10.0')\n",
        legacy_script_body="print('0.0 10.0')\n",
        atol=1.0e-6,
        rtol=1.0e-6,
    )
    zero_res = verify_connector(conn_zero, base_dir=zero_ws)
    assert zero_res.passed is False
    assert "N/A (expected=0)" in zero_res.message
    assert zero_res.max_pct_error is None

    # 4. Report path guard refuses writing inside legacy_path
    assert main(["--report", str(fail_ws / "legacy.py"), str(conn_fail)]) == 1
    assert "read-only legacy_path" in capsys.readouterr().out.lower()
