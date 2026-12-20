"""Tests validating tools/registry.yaml, tools/_template.py contract, and docs/contributing-tools.md."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import _template  # noqa: E402


def test_registry_yaml_registers_all_core_tools_accurately() -> None:
    """Every script under tools/*.py must be registered in tools/registry.yaml with full metadata."""
    registry_path = REPO_ROOT / "tools" / "registry.yaml"
    assert registry_path.is_file(), "Missing tools/registry.yaml"

    data = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data.get("version") == 1

    contract = data.get("contract")
    assert isinstance(contract, dict)
    assert contract.get("schema_version") == "1.0"
    assert contract.get("template") == "tools/_template.py"
    assert contract.get("contributor_guide") == "docs/contributing-tools.md"
    assert set(contract.get("standard_exit_codes", {}).keys()) >= {0, 1, 2}

    entries = data.get("tools")
    assert isinstance(entries, list) and len(entries) >= 12

    seen_names: set[str] = set()
    seen_scripts: set[str] = set()
    for entry in entries:
        assert isinstance(entry, dict)
        for req_key in (
            "name",
            "script",
            "scope",
            "role",
            "capabilities",
            "purpose",
            "cli",
            "inputs",
            "outputs",
            "exit_codes",
        ):
            assert req_key in entry and entry[req_key], f"Missing `{req_key}` in registry entry: {entry}"

        name = str(entry["name"])
        script_rel = str(entry["script"])
        assert name not in seen_names, f"Duplicate registry tool name: {name}"
        assert script_rel not in seen_scripts, f"Duplicate registry script path: {script_rel}"
        seen_names.add(name)
        seen_scripts.add(script_rel)

        script_path = REPO_ROOT / script_rel
        assert script_path.is_file(), f"Registered tool script does not exist: {script_rel}"
        assert isinstance(entry["inputs"], list)
        assert isinstance(entry["outputs"], list)
        assert isinstance(entry["exit_codes"], dict) and 0 in entry["exit_codes"]

    actual_scripts = {f"tools/{p.name}" for p in (REPO_ROOT / "tools").glob("*.py")}
    assert actual_scripts == seen_scripts, (
        f"Mismatch between tools/*.py and tools/registry.yaml: "
        f"unregistered={sorted(actual_scripts - seen_scripts)}, "
        f"extra={sorted(seen_scripts - actual_scripts)}"
    )
    assert "tools/sandbox_run.py" in seen_scripts
    assert "tools/_template.py" in seen_scripts
    assert "tools/run_benchmarks.py" in seen_scripts
    assert "tools/eval_harness.py" in seen_scripts


def test_template_exit_code_0_and_json_via_cli(tmp_path: Path, capsys) -> None:
    """_template.py returns exit 0 and structured JSON on valid connectors and finite inputs."""
    connector = REPO_ROOT / "connectors" / "heat1d_c" / "connector.yaml"
    code = _template.main(["--connector", str(connector), "--json"])
    assert code == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == "1.0"
    assert payload["tool"] == "_template.py"
    assert payload["status"] == "PASS"
    assert payload["exit_code"] == 0
    assert payload["data"]["project"] == "heat1d_c"
    assert payload["data"]["legacy_read_only_enforced"] is True

    # Extensible custom flag hook for future domain tools
    custom_code = _template.execute_tool(
        ["--connector", str(connector), "--dataset", "u_field", "--sandbox-backend", "wsl", "--json"],
        configure_parser=lambda p: p.add_argument("--dataset", required=True),
        action=lambda args, _cfg, _leg: (
            "ok",
            {"dataset": args.dataset, "sandbox": _template.resolve_sandbox_choice(args)},
        ),
        base_dir=REPO_ROOT,
    )
    assert custom_code == 0
    custom_payload = json.loads(capsys.readouterr().out)
    assert custom_payload["data"] == {"dataset": "u_field", "sandbox": "wsl"}

    golden = REPO_ROOT / "examples" / "heat1d_c" / "tests" / "golden_output.txt"
    proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "tools" / "_template.py"),
            "--connector",
            str(connector),
            "--input",
            str(golden),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    cli_payload = json.loads(proc.stdout)
    assert cli_payload["status"] == "PASS"
    assert cli_payload["data"]["finite_number_count"] == 24


@pytest.mark.parametrize("bad_token", ["NaN", "Inf", "-Inf"])
def test_template_exit_code_1_rejects_non_finite_values(tmp_path: Path, capsys, bad_token: str) -> None:
    """_template.py must fail with exit code 1 whenever NaN or Inf values appear."""
    connector = REPO_ROOT / "connectors" / "heat1d_c" / "connector.yaml"
    bad_file = tmp_path / "bad_output.txt"
    bad_file.write_text(f"step=0 value={bad_token}\n", encoding="utf-8")

    code = _template.execute_tool(
        ["--connector", str(connector), "--input", str(bad_file), "--json"],
        base_dir=REPO_ROOT,
    )
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "FAIL"
    assert payload["exit_code"] == 1
    assert "non-finite" in payload["message"].lower()


def test_template_exit_code_1_enforces_readonly_legacy_and_timeout(tmp_path: Path, capsys) -> None:
    """_template.py blocks writes inside legacy_path and enforces execution timeouts (exit 1)."""
    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()
    connector = tmp_path / "connector.yaml"
    connector.write_text(
        yaml.safe_dump(
            {
                "project": {"name": "demo", "legacy_path": str(legacy_dir)},
                "execution": {},
                "verification": {},
            }
        ),
        encoding="utf-8",
    )

    bad_out = legacy_dir / "overwrite_attempt.py"
    code = _template.execute_tool(
        ["--connector", str(connector), "--output", str(bad_out), "--json"],
        base_dir=tmp_path,
    )
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "FAIL"
    assert "legacy_path" in payload["message"]

    escape_out = tmp_path.parent / "escape_outside_workspace.txt"
    escape_code = _template.execute_tool(
        ["--connector", str(connector), "--json"],
        action=lambda _args, _cfg, _leg: (_template.ensure_within_workspace(escape_out, tmp_path) or ("ok", {})),
        base_dir=tmp_path,
    )
    assert escape_code == 1
    assert "outside workspace" in json.loads(capsys.readouterr().out)["message"].lower()

    def slow_action(args, _config, _legacy_path):
        _template.run_command_with_timeout(
            [sys.executable, "-c", "import time; time.sleep(2)"],
            timeout_seconds=args.timeout,
        )
        return "done", {}

    timeout_code = _template.execute_tool(
        ["--connector", str(connector), "--timeout", "0.05", "--json"],
        action=slow_action,
        base_dir=tmp_path,
    )
    assert timeout_code == 1
    timeout_payload = json.loads(capsys.readouterr().out)
    assert timeout_payload["status"] == "FAIL"
    assert "timed out" in timeout_payload["message"].lower()

    bad_yaml = tmp_path / "broken_connector.yaml"
    bad_yaml.write_text("project: {}\n", encoding="utf-8")
    broken_code = _template.execute_tool(["--connector", str(bad_yaml), "--json"], base_dir=tmp_path)
    assert broken_code == 1
    assert json.loads(capsys.readouterr().out)["status"] == "FAIL"


def test_template_exit_code_2_for_usage_and_missing_dependencies(tmp_path: Path, capsys) -> None:
    """Missing CLI arguments, missing files, invalid timeout, or missing modules exit with code 2."""
    # Missing --connector flag
    usage_code = _template.main(["--json"])
    assert usage_code == 2
    usage_payload = json.loads(capsys.readouterr().out)
    assert usage_payload["status"] == "USAGE_ERROR"
    assert usage_payload["exit_code"] == 2

    # Missing connector path on disk
    missing_file = tmp_path / "does_not_exist.yaml"
    missing_code = _template.main(["--connector", str(missing_file), "--json"])
    assert missing_code == 2
    assert json.loads(capsys.readouterr().out)["exit_code"] == 2

    # Missing Python dependency
    connector = REPO_ROOT / "connectors" / "heat1d_c" / "connector.yaml"
    dep_code = _template.execute_tool(
        ["--connector", str(connector), "--json"],
        required_dependencies=("yaml", "missing_amohc_optional_pkg_xyz"),
        base_dir=REPO_ROOT,
    )
    assert dep_code == 2
    dep_payload = json.loads(capsys.readouterr().out)
    assert dep_payload["status"] == "USAGE_ERROR"
    assert "missing_amohc_optional_pkg_xyz" in dep_payload["message"]

    # Invalid timeout value
    bad_timeout = _template.main(["--connector", str(connector), "--timeout", "0", "--json"])
    assert bad_timeout == 2
    assert json.loads(capsys.readouterr().out)["exit_code"] == 2


def test_contributing_tools_guide_exists_and_documents_split() -> None:
    """docs/contributing-tools.md must clearly document adapter-local vs core tools and contract."""
    guide = REPO_ROOT / "docs" / "contributing-tools.md"
    assert guide.is_file()
    content = guide.read_text(encoding="utf-8")
    assert content.lstrip().startswith("# ")
    for required in (
        "connectors/<project>/tools/",
        "tools/",
        "tools/_template.py",
        "tools/registry.yaml",
        "--connector",
        "--json",
        "NaN",
        "legacy_path",
    ):
        assert required in content
