"""Tests for tools/eval_harness.py static wiring checks, workflow replay, and safety evals."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import eval_harness  # noqa: E402


def test_eval_harness_passes_end_to_end_via_cli(capsys) -> None:
    """Running eval_harness.py with --json must pass all static, replay, and safety evals."""
    exit_code = eval_harness.main(["--json"])
    assert exit_code == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == "1.0"
    assert payload["status"] == "PASS"
    assert payload["exit_code"] == 0
    assert payload["data"]["total_checks"] >= 9
    assert payload["data"]["failed_checks"] == 0
    assert all(check["passed"] for check in payload["data"]["checks"])


def test_eval_harness_catches_unregistered_tools_and_broken_skill_links(tmp_path: Path) -> None:
    """Static audit catches unregistered tools/*.py files and dangling role/skill tool references."""
    (tmp_path / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text(
        "@AGENTS.md\n@.agents/rules/modernization-safety.md\ntools/registry.yaml\n",
        encoding="utf-8",
    )
    roles_dir = tmp_path / ".agents" / "roles"
    roles_dir.mkdir(parents=True)
    (roles_dir / "README.md").write_text("demo_role.md\n", encoding="utf-8")
    (roles_dir / "demo_role.md").write_text("Uses tools/missing_tool.py\n", encoding="utf-8")

    wf_dir = tmp_path / ".agents" / "workflows"
    wf_dir.mkdir(parents=True)
    (wf_dir / "modernize-codebase.md").write_text("# Workflow\n", encoding="utf-8")

    tools_dir = tmp_path / "tools"
    tools_dir.mkdir()
    (tools_dir / "_template.py").write_text("# template\n", encoding="utf-8")
    (tools_dir / "orphan_tool.py").write_text("# orphan\n", encoding="utf-8")
    (tools_dir / "registry.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "contract": {"schema_version": "1.0"},
                "tools": [
                    {
                        "name": "_template",
                        "script": "tools/_template.py",
                        "scope": "template",
                        "role": "contributor",
                        "capabilities": ["sdk"],
                        "purpose": "Template",
                        "cli": "python tools/_template.py",
                        "inputs": ["connector.yaml"],
                        "outputs": ["json"],
                        "exit_codes": {0: "PASS"},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    checks = eval_harness._check_static_harness(tmp_path)
    by_name = {c.name: c for c in checks}
    assert by_name["registry_and_disk_sync"].passed is False
    assert "orphan_tool.py" in by_name["registry_and_disk_sync"].detail
    assert by_name["agents_roles_skills_wiring"].passed is False
    assert "tools/missing_tool.py" in by_name["agents_roles_skills_wiring"].detail


def test_eval_harness_audits_adapter_local_tools_pass_and_fail(tmp_path: Path) -> None:
    """Adapter-local tools under connectors/*/tools/ pass when valid and fail on syntax/CLI error."""
    (tmp_path / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text(
        "@AGENTS.md\n@.agents/rules/modernization-safety.md\ntools/registry.yaml\n",
        encoding="utf-8",
    )
    roles_dir = tmp_path / ".agents" / "roles"
    roles_dir.mkdir(parents=True)
    (roles_dir / "README.md").write_text("", encoding="utf-8")
    (tmp_path / ".agents" / "workflows").mkdir(parents=True)
    (tmp_path / ".agents" / "workflows" / "modernize-codebase.md").write_text("# Workflow\n", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "registry.yaml").write_text(
        yaml.safe_dump({"version": 1, "contract": {"schema_version": "1.0"}, "tools": []}),
        encoding="utf-8",
    )

    adapter_dir = tmp_path / "connectors" / "lab_demo" / "tools"
    adapter_dir.mkdir(parents=True)
    (adapter_dir / "good_extractor.py").write_text(
        "import argparse\np = argparse.ArgumentParser()\np.parse_args()\n",
        encoding="utf-8",
    )

    pass_checks = {c.name: c for c in eval_harness._check_static_harness(tmp_path)}
    assert pass_checks["adapter_local_tools_audit"].passed is True

    (adapter_dir / "broken_extractor.py").write_text("def broken(:\n", encoding="utf-8")
    fail_checks = {c.name: c for c in eval_harness._check_static_harness(tmp_path)}
    assert fail_checks["adapter_local_tools_audit"].passed is False
    assert "broken_extractor.py" in fail_checks["adapter_local_tools_audit"].detail


def test_eval_harness_usage_error_returns_exit_2(capsys) -> None:
    """Invalid CLI mode flags emit structured JSON USAGE_ERROR and exit code 2."""
    code = eval_harness.main(["--mode", "nonexistent_suite", "--json"])
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "USAGE_ERROR"
    assert payload["exit_code"] == 2
    assert payload["schema_version"] == "1.0"


def test_eval_harness_blocks_contributor_or_linear_noise_in_runtime_rules(tmp_path: Path) -> None:
    """Always-on rules and .agents/ harness files must fail static audit if AMO/Linear rules leak back in."""
    (tmp_path / "AGENTS.md").write_text("# Agents\nNever edit legacy_path.\nQuery Linear AMO-12 before starting.\n", encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text(
        "@AGENTS.md\n@.agents/rules/modernization-safety.md\ntools/registry.yaml\n",
        encoding="utf-8",
    )
    rules_dir = tmp_path / ".agents" / "rules"
    rules_dir.mkdir(parents=True)
    (rules_dir / "git-amo-conventions.md").write_text("# Old contributor file\n", encoding="utf-8")
    roles_dir = tmp_path / ".agents" / "roles"
    roles_dir.mkdir(parents=True)
    (roles_dir / "README.md").write_text("", encoding="utf-8")
    (tmp_path / ".agents" / "workflows").mkdir(parents=True)
    (tmp_path / ".agents" / "workflows" / "modernize-codebase.md").write_text("# Workflow\n", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "registry.yaml").write_text(
        yaml.safe_dump({"version": 1, "contract": {"schema_version": "1.0"}, "tools": []}),
        encoding="utf-8",
    )

    checks = {c.name: c for c in eval_harness._check_static_harness(tmp_path)}
    assert checks["agents_roles_skills_wiring"].passed is False
    detail = checks["agents_roles_skills_wiring"].detail
    assert "AGENTS.md" in detail
    assert "git-amo-conventions.md" in detail
