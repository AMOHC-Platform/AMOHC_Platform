"""Unit tests for tools/check_connector.py."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.check_connector import main, validate_connector  # noqa: E402


def _write_valid_connector(tmp_path: Path, overrides: dict | None = None) -> Path:
    legacy_file = tmp_path / "legacy" / "heat1d.c"
    legacy_file.parent.mkdir(parents=True, exist_ok=True)
    legacy_file.write_text("int main(void) { return 0; }\n", encoding="utf-8")

    golden_file = tmp_path / "tests" / "golden_output.txt"
    golden_file.parent.mkdir(parents=True, exist_ok=True)
    golden_file.write_text("0.0\n", encoding="utf-8")

    config: dict = {
        "project": {
            "name": "heat1d_c",
            "legacy_language": "c",
            "target_language": "python",
            "legacy_path": str(legacy_file),
            "modern_output_path": str(tmp_path / "modern"),
            "license": "MIT",
            "license_confirmed": True,
            "ai_sharing_allowed": True,
        },
        "execution": {
            "working_dir": str(tmp_path),
            "legacy_build_cmd": "gcc legacy/heat1d.c -o heat1d.exe",
            "legacy_run_cmd": "./heat1d.exe",
            "modern_build_cmd": "",
            "modern_run_cmd": "python modern/heat1d.py",
            "timeout_seconds": 30,
        },
        "verification": {
            "golden_output_path": str(golden_file),
            "actual_output_path": "stdout",
            "atol": 1.0e-6,
            "rtol": 1.0e-6,
            "benchmark_runs": 3,
        },
        "notes": "",
    }

    if overrides:
        for section, values in overrides.items():
            config[section].update(values)

    connector_path = tmp_path / "connector.yaml"
    connector_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return connector_path


def test_valid_connector_passes(tmp_path: Path) -> None:
    """A complete, license-confirmed connector should pass with zero errors."""
    connector = _write_valid_connector(tmp_path)
    errors = validate_connector(connector, base_dir=tmp_path)
    assert errors == []
    assert main([str(connector)]) == 0


def test_missing_connector_file_fails(tmp_path: Path) -> None:
    """Missing connector path should report a clear file-not-found error."""
    missing = tmp_path / "does_not_exist.yaml"
    errors = validate_connector(missing, base_dir=tmp_path)
    assert len(errors) == 1
    assert "not found" in errors[0].lower()
    assert main([str(missing)]) == 1


def test_unconfirmed_license_and_ai_sharing_fail(tmp_path: Path) -> None:
    """Unconfirmed license or AI-sharing flags must be rejected."""
    connector = _write_valid_connector(
        tmp_path,
        overrides={
            "project": {
                "license_confirmed": False,
                "ai_sharing_allowed": "true",  # string instead of boolean true
            }
        },
    )
    errors = validate_connector(connector, base_dir=tmp_path)
    assert any("license_confirmed" in err for err in errors)
    assert any("ai_sharing_allowed" in err for err in errors)


def test_missing_legacy_path_and_golden_output_fail(tmp_path: Path) -> None:
    """Non-existent legacy_path or golden_output_path must fail clearly."""
    connector = _write_valid_connector(
        tmp_path,
        overrides={
            "project": {"legacy_path": "legacy/missing.c"},
            "verification": {"golden_output_path": "tests/missing_golden.txt"},
        },
    )
    errors = validate_connector(connector, base_dir=tmp_path)
    assert any("legacy_path" in err for err in errors)
    assert any("golden_output_path" in err for err in errors)


def test_invalid_tolerances_and_timeout_fail(tmp_path: Path) -> None:
    """Negative tolerances, string tolerances, booleans, and <=0 timeouts must fail."""
    connector = _write_valid_connector(
        tmp_path,
        overrides={
            "execution": {"timeout_seconds": 0},
            "verification": {"atol": -1.0e-6, "rtol": "1e-6", "benchmark_runs": True},
        },
    )
    errors = validate_connector(connector, base_dir=tmp_path)
    assert any("timeout_seconds" in err for err in errors)
    assert any("atol" in err for err in errors)
    assert any("rtol" in err for err in errors)
    assert any("benchmark_runs" in err for err in errors)


def test_template_shows_helpful_guidance(capsys) -> None:
    """Checking the blank starter template should fail with a copy-template tip."""
    template = REPO_ROOT / "connectors" / "_template" / "connector.yaml"
    exit_code = main([str(template)])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "FAIL:" in captured.out
    assert "Tip: You checked the blank starter template." in captured.out


def test_multifile_outputs_and_env_pass(tmp_path: Path) -> None:
    """Multi-file verification.outputs and execution.env should validate cleanly."""
    g1 = tmp_path / "tests" / "keThZ.dat"
    g2 = tmp_path / "tests" / "torque.dat"
    g1.parent.mkdir(parents=True, exist_ok=True)
    g1.write_text("1.0 2.0\n", encoding="utf-8")
    g2.write_text("3.0 4.0\n", encoding="utf-8")

    connector = _write_valid_connector(
        tmp_path,
        overrides={
            "execution": {"env": {"OMP_NUM_THREADS": "2", "TEST_FLAG": 1}},
            "verification": {
                "golden_output_path": "",
                "actual_output_path": "",
                "outputs": [
                    {
                        "name": "keThZ",
                        "golden_path": str(g1),
                        "actual_path": "keThZ.dat",
                        "atol": 1.0e-6,
                        "rtol": 1.0e-6,
                    },
                    {
                        "name": "torque",
                        "golden_path": str(g2),
                        "actual_path": "torque.dat",
                    },
                ],
            },
        },
    )
    errors = validate_connector(connector, base_dir=tmp_path)
    assert errors == []


def test_invalid_multifile_outputs_and_env_fail(tmp_path: Path) -> None:
    """Missing multi-file golden_path or invalid execution.env should fail clearly."""
    connector = _write_valid_connector(
        tmp_path,
        overrides={
            "execution": {"env": ["NOT_A_DICT"]},
            "verification": {
                "outputs": [
                    {
                        "name": "",
                        "golden_path": "tests/missing.dat",
                        "actual_path": "out.dat",
                        "atol": -1.0,
                    }
                ]
            },
        },
    )
    errors = validate_connector(connector, base_dir=tmp_path)
    assert any("execution.env" in err for err in errors)
    assert any("verification.outputs[0].name" in err for err in errors)
    assert any("verification.outputs[0].golden_path" in err for err in errors)
    assert any("verification.outputs[0].atol" in err for err in errors)


def test_adapter_tool_hooks_validation(tmp_path: Path) -> None:
    """Valid string submit_cmd/extractor_cmd pass while non-string hook values fail clearly."""
    g1 = tmp_path / "tests" / "golden.txt"
    g1.parent.mkdir(parents=True, exist_ok=True)
    g1.write_text("1.0\n", encoding="utf-8")

    ok_cfg = _write_valid_connector(
        tmp_path,
        overrides={
            "execution": {"submit_cmd": "sbatch --wait job.sbatch"},
            "verification": {"extractor_cmd": "python extract.py {actual_path}"},
        },
    )
    assert validate_connector(ok_cfg, base_dir=tmp_path) == []

    bad_root = tmp_path / "bad_hooks"
    bad_root.mkdir()
    bad_cfg = _write_valid_connector(
        bad_root,
        overrides={
            "execution": {"submit_cmd": ["not", "a", "string"]},
            "verification": {
                "extractor_cmd": 123,
                "outputs": [
                    {
                        "name": "probe",
                        "golden_path": str(g1),
                        "actual_path": "probe.bin",
                        "extractor_cmd": False,
                    }
                ],
            },
        },
    )
    bad_errors = validate_connector(bad_cfg, base_dir=bad_root)
    assert any("execution.submit_cmd" in err for err in bad_errors)
    assert any("verification.extractor_cmd" in err for err in bad_errors)
    assert any("verification.outputs[0].extractor_cmd" in err for err in bad_errors)
