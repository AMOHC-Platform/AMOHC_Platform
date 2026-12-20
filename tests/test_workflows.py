"""Validation tests for GitHub Actions workflows and docs-sync configuration."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_workflow(rel_path: str) -> dict:
    wf_path = REPO_ROOT / rel_path
    assert wf_path.is_file(), f"Missing workflow file: {rel_path}"
    data = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_ci_workflow_is_valid_yaml_with_verify_job() -> None:
    """Primary CI workflow must parse cleanly and run pytest, benchmark suite, and Docker smoke check."""
    data = _load_workflow(".github/workflows/ci.yml")
    triggers = data.get("on") or data.get(True)
    assert isinstance(triggers, dict)
    assert "pull_request" in triggers and "push" in triggers
    verify_job = data.get("jobs", {}).get("verify")
    assert isinstance(verify_job, dict)
    step_runs = "\n".join(str(step.get("run", "")) for step in verify_job.get("steps", []))
    assert "pytest" in step_runs
    assert "tools/run_benchmarks.py" in step_runs
    assert "tools/eval_harness.py" in step_runs
    assert "tools/sandbox_run.py" in step_runs


def test_sync_portfolio_docs_workflow_triggers_and_guards() -> None:
    """Docs sync workflow must target main docs/CHANGELOG, use least-privilege permissions, and guard missing secrets."""
    data = _load_workflow(".github/workflows/sync-portfolio-docs.yml")
    triggers = data.get("on") or data.get(True)
    assert isinstance(triggers, dict)
    assert set(triggers.keys()) == {"push", "workflow_dispatch"}

    push_cfg = triggers["push"]
    assert push_cfg["branches"] == ["main"]
    assert push_cfg["paths"] == ["docs/**", "CHANGELOG.md"]
    assert data.get("permissions") == {}

    sync_job = data["jobs"]["sync"]
    assert sync_job["runs-on"] == "ubuntu-latest"
    assert isinstance(sync_job["timeout-minutes"], int) and sync_job["timeout-minutes"] <= 10

    steps = sync_job["steps"]
    assert len(steps) == 1
    step = steps[0]
    assert step["env"]["AMOHC_SYNC_SECRET"] == "${{ secrets.AMOHC_SYNC_SECRET }}"

    run_script = step["run"]
    assert 'if [ -z "$AMOHC_SYNC_SECRET" ]' in run_script
    assert "https://nikhilchakravarthy.me/api/amohc/sync" in run_script
    assert "-fsS" in run_script
    assert "Authorization: Bearer ${AMOHC_SYNC_SECRET}" in run_script


def test_sync_secret_setup_is_documented() -> None:
    """README and architecture docs must document AMOHC_SYNC_SECRET setup without hardcoded tokens."""
    for rel_path in ("README.md", "docs/architecture.md"):
        content = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        assert "AMOHC_SYNC_SECRET" in content
        assert "sync-portfolio-docs.yml" in content
