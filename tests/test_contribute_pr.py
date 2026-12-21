"""Unit and end-to-end local Git tests for tools/contribute_pr.py."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import check_lesson, contribute_pr  # noqa: E402


def _make_lesson(overrides: dict | None = None) -> dict:
    card = {
        "id": "fortran-explicit-cfl-guard",
        "languages": ["fortran", "python"],
        "topic": "Explicit time-stepping CFL stability guard",
        "symptom": "Explicit solver blows up to Inf after dozens of steps when dt exceeds grid stability limit.",
        "root_cause": "Explicit parabolic and hyperbolic discretizations become unstable when CFL exceeds scheme bounds.",
        "rule": "Validate CFL parameter before timestep loop and fail cleanly on non-finite states.",
        "regression_check": "Run unit tests verifying both stable finite output and NaN/Inf rejection on unstable dt.",
        "source_pr": "community-pr",
        "reviewed": True,
    }
    if overrides:
        card.update(overrides)
    return card


def _init_upstream_and_clone(tmp_path: Path) -> tuple[Path, Path]:
    bare = tmp_path / "upstream.git"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True, text=True)

    seed = tmp_path / "seed_clone"
    subprocess.run(["git", "clone", str(bare), str(seed)], check=True, capture_output=True, text=True)
    subprocess.run(["git", "checkout", "-B", "main"], cwd=str(seed), check=True, capture_output=True, text=True)
    subprocess.run(["git", "config", "user.name", "AMOHC Test"], cwd=str(seed), check=True)
    subprocess.run(["git", "config", "user.email", "test@example.org"], cwd=str(seed), check=True)

    (seed / "knowledge_base" / "lessons").mkdir(parents=True)
    (seed / "tools").mkdir()
    (seed / "tools" / "registry.yaml").write_text(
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
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (seed / "tools" / "_template.py").write_text("# template placeholder\n", encoding="utf-8")
    (seed / "README.md").write_text("# Demo AMOHC\n", encoding="utf-8")

    subprocess.run(["git", "add", "."], cwd=str(seed), check=True)
    subprocess.run(["git", "commit", "-m", "chore: seed main"], cwd=str(seed), check=True, capture_output=True, text=True)
    subprocess.run(["git", "push", "-u", "origin", "main"], cwd=str(seed), check=True, capture_output=True, text=True)
    subprocess.run(["git", "--git-dir", str(bare), "symbolic-ref", "HEAD", "refs/heads/main"], check=True)

    work_clone = tmp_path / "work_clone"
    subprocess.run(["git", "clone", str(bare), str(work_clone)], check=True, capture_output=True, text=True)
    subprocess.run(["git", "config", "user.name", "AMOHC Test"], cwd=str(work_clone), check=True)
    subprocess.run(["git", "config", "user.email", "test@example.org"], cwd=str(work_clone), check=True)
    return bare, work_clone


def test_dry_run_lesson_and_tool_stage_bundle_without_git_changes(tmp_path: Path, capsys) -> None:
    """Dry-run validates privacy, writes PR_DRAFT.md and manifest, and exits 0 cleanly."""
    lesson_path = tmp_path / "draft_lesson.yaml"
    lesson_path.write_text(yaml.safe_dump(_make_lesson({"reviewed": False}), sort_keys=False), encoding="utf-8")
    stage_lesson = tmp_path / "stage_lesson"

    code = contribute_pr.main(
        ["--kind", "lesson", "--lesson", str(lesson_path), "--stage-dir", str(stage_lesson), "--dry-run", "--json"]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["data"]["mode"] == "dry_run"
    assert payload["data"]["branch"] == "contrib/lesson-fortran-explicit-cfl-guard"
    assert (stage_lesson / "PR_DRAFT.md").is_file()
    assert (stage_lesson / "CONTRIBUTION_MANIFEST.json").is_file()
    assert (stage_lesson / "files" / "knowledge_base" / "lessons" / "fortran-explicit-cfl-guard.yaml").is_file()

    tool_src = tmp_path / "hdf5_extractor.py"
    tool_src.write_text("import json\nprint(json.dumps({'ok': True}))\n", encoding="utf-8")
    stage_tool = tmp_path / "stage_tool"
    code_tool = contribute_pr.main(
        ["--kind", "tool", "--tool-file", str(tool_src), "--stage-dir", str(stage_tool), "--json"]
    )
    assert code_tool == 0
    tool_payload = json.loads(capsys.readouterr().out)
    assert tool_payload["data"]["mode"] == "dry_run"
    assert "tools/hdf5_extractor.py" in tool_payload["data"]["files"]
    assert (stage_tool / "files" / "tools" / "hdf5_extractor.py").is_file()


def test_blocks_privacy_leaks_unconfirmed_create_pr_dirty_repo_and_legacy_writes(tmp_path: Path, capsys) -> None:
    """Privacy leaks, unconfirmed --create-pr, dirty repos, and legacy writes must exit 1."""
    leaky_lesson = tmp_path / "leaky.yaml"
    leaky_lesson.write_text(
        yaml.safe_dump(_make_lesson({"symptom": r"Crashed on C:\Users\alice\lab\secret.f90."}), sort_keys=False),
        encoding="utf-8",
    )
    assert contribute_pr.main(["--kind", "lesson", "--lesson", str(leaky_lesson), "--json"]) == 1
    capsys.readouterr()

    leaky_tool = tmp_path / "bad_tool.py"
    leaky_tool.write_text("SECRET = 'ghp_abcdefghijklmnopqrstuvwxyz123456'\n", encoding="utf-8")
    assert contribute_pr.main(["--kind", "tool", "--tool-file", str(leaky_tool), "--json"]) == 1
    capsys.readouterr()

    clean_lesson = tmp_path / "clean.yaml"
    clean_lesson.write_text(yaml.safe_dump(_make_lesson(), sort_keys=False), encoding="utf-8")
    assert contribute_pr.main(["--kind", "lesson", "--lesson", str(clean_lesson), "--create-pr", "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert "human-confirmed" in out["message"].lower()

    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()
    conn_path = tmp_path / "connector.yaml"
    conn_path.write_text(
        yaml.safe_dump(
            {
                "project": {
                    "name": "acme_dns",
                    "legacy_language": "fortran",
                    "target_language": "python",
                    "legacy_path": str(legacy_dir),
                    "modern_output_path": "modern",
                },
                "execution": {},
                "verification": {},
            }
        ),
        encoding="utf-8",
    )
    assert (
        contribute_pr.main(
            [
                "--kind",
                "lesson",
                "--lesson",
                str(clean_lesson),
                "--connector",
                str(conn_path),
                "--stage-dir",
                str(legacy_dir / "stage"),
            ]
        )
        == 1
    )
    capsys.readouterr()

    _, work_clone = _init_upstream_and_clone(tmp_path)
    (work_clone / "README.md").write_text("# dirty edit\n", encoding="utf-8")
    assert (
        contribute_pr.main(
            [
                "--kind",
                "lesson",
                "--lesson",
                str(clean_lesson),
                "--repo-dir",
                str(work_clone),
                "--create-pr",
                "--human-confirmed",
                "--json",
            ]
        )
        == 1
    )
    dirty_out = json.loads(capsys.readouterr().out)
    assert "uncommitted" in dirty_out["message"].lower()


def test_create_pr_lesson_end_to_end_pushes_and_invokes_gh(tmp_path: Path, monkeypatch, capsys) -> None:
    """--create-pr commits, rebuilds index.json, pushes to remote, and runs `gh pr create --draft`."""
    bare, work_clone = _init_upstream_and_clone(tmp_path)
    lesson_path = tmp_path / "reviewed_lesson.yaml"
    lesson_path.write_text(yaml.safe_dump(_make_lesson(), sort_keys=False), encoding="utf-8")

    captured_gh_cmd: list[list[str]] = []
    real_run = subprocess.run

    def _patched_run(cmd, *args, **kwargs):
        if isinstance(cmd, list) and cmd and cmd[0] == "/mock/bin/gh":
            captured_gh_cmd.append(list(cmd))
            body_idx = cmd.index("--body-file") + 1
            assert Path(cmd[body_idx]).is_file()
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout="https://github.com/AMOHC-Platform/AMOHC_Platform/pull/999\n",
                stderr="",
            )
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(shutil, "which", lambda exe: "/mock/bin/gh" if exe == "gh" else None)
    monkeypatch.setattr(contribute_pr.subprocess, "run", _patched_run)

    code = contribute_pr.main(
        [
            "--kind",
            "lesson",
            "--lesson",
            str(lesson_path),
            "--repo-dir",
            str(work_clone),
            "--create-pr",
            "--human-confirmed",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert payload["data"]["gh_status"] == "pr_created"
    assert payload["data"]["pr_url"] == "https://github.com/AMOHC-Platform/AMOHC_Platform/pull/999"
    assert "--draft" in captured_gh_cmd[0]
    assert "contrib/lesson-fortran-explicit-cfl-guard" in captured_gh_cmd[0]

    pushed_index = subprocess.run(
        ["git", "--git-dir", str(bare), "show", "contrib/lesson-fortran-explicit-cfl-guard:knowledge_base/index.json"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    idx_data = json.loads(pushed_index)
    assert idx_data["lesson_count"] == 1
    assert idx_data["lessons"][0]["id"] == "fortran-explicit-cfl-guard"
    assert check_lesson.validate_lessons_directory(work_clone / "knowledge_base" / "lessons")[1] == []


def test_create_pr_tool_merges_registry_and_falls_back_when_gh_missing(tmp_path: Path, monkeypatch, capsys) -> None:
    """--kind tool writes tool/tests, updates tools/registry.yaml, pushes branch, and reports fallback without gh."""
    bare, work_clone = _init_upstream_and_clone(tmp_path)
    tool_src = tmp_path / "netcdf_probe.py"
    tool_src.write_text("import sys\nprint('ok')\n", encoding="utf-8")
    test_src = tmp_path / "test_netcdf_probe.py"
    test_src.write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    reg_entry = tmp_path / "entry.yaml"
    reg_entry.write_text(
        yaml.safe_dump(
            {
                "name": "netcdf_probe",
                "script": "tools/netcdf_probe.py",
                "scope": "core",
                "role": "verifier",
                "capabilities": ["netcdf", "json-output"],
                "purpose": "Inspect NetCDF outputs safely.",
                "cli": "python tools/netcdf_probe.py --connector <connector.yaml> --json",
                "inputs": ["NetCDF file"],
                "outputs": ["JSON summary"],
                "exit_codes": {0: "PASS", 1: "FAIL", 2: "Usage error"},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(shutil, "which", lambda _exe: None)

    code = contribute_pr.main(
        [
            "--kind",
            "tool",
            "--tool-file",
            str(tool_src),
            "--test-file",
            str(test_src),
            "--registry-entry",
            str(reg_entry),
            "--repo-dir",
            str(work_clone),
            "--create-pr",
            "--human-confirmed",
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["data"]["gh_status"] == "pushed_branch_only"
    assert "tools/netcdf_probe.py" in payload["data"]["files"]
    assert "tests/test_netcdf_probe.py" in payload["data"]["files"]
    assert "tools/registry.yaml" in payload["data"]["files"]

    pushed_reg = subprocess.run(
        ["git", "--git-dir", str(bare), "show", "contrib/tool-netcdf-probe:tools/registry.yaml"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    reg_parsed = yaml.safe_load(pushed_reg)
    assert any(item["name"] == "netcdf_probe" for item in reg_parsed["tools"])


def test_usage_errors_return_exit_2(tmp_path: Path, capsys) -> None:
    """Missing required flags for a chosen kind return USAGE_ERROR with exit code 2."""
    code = contribute_pr.main(["--kind", "lesson", "--json"])
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "USAGE_ERROR"
    assert payload["exit_code"] == 2
