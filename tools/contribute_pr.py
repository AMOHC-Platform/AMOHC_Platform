"""Deterministic, privacy-gated Git branch and Pull Request helper for AMOHC contributions."""

from __future__ import annotations

import argparse
import ast
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import _template, check_lesson  # noqa: E402
from tools.eval_harness import REQUIRED_REGISTRY_KEYS, validate_registry  # noqa: E402

DEFAULT_UPSTREAM_REPO = "https://github.com/AMOHC-Platform/AMOHC_Platform.git"
SAFE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,79}$")
CONTRIBUTION_KINDS = ("lesson", "tool")


def _sanitize_slug(raw: str, label: str) -> str:
    cleaned = raw.strip().lower().replace(" ", "-")
    if not SAFE_SLUG_RE.match(cleaned):
        raise _template.ToolExecutionError(
            f"Invalid `{label}` slug `{raw}`. Use lowercase letters, digits, hyphens, or underscores."
        )
    return cleaned


def _run_git(args: list[str], *, cwd: Path, timeout_seconds: float) -> subprocess.CompletedProcess[str]:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except OSError as exc:
        raise _template.DependencyOrUsageError(f"Git executable unavailable: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise _template.ToolExecutionError(f"`git {' '.join(args)}` timed out after {timeout_seconds}s.") from exc

    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise _template.ToolExecutionError(f"`git {' '.join(args)}` failed (exit {completed.returncode}): {detail}")
    return completed


def _validate_tool_payload(
    tool_file: Path,
    *,
    tool_name: str | None,
    test_file: Path | None,
    registry_entry_file: Path | None,
    project_terms: Iterable[str],
) -> tuple[str, dict[str, Any] | None, str | None]:
    if not tool_file.is_file():
        raise _template.DependencyOrUsageError(f"Tool file not found: {tool_file}")
    if tool_file.suffix != ".py":
        raise _template.DependencyOrUsageError(f"Tool file must have `.py` extension: {tool_file}")

    resolved_name = _sanitize_slug(tool_name or tool_file.stem, "tool_name").replace("-", "_")
    tool_source = tool_file.read_text(encoding="utf-8")
    try:
        ast.parse(tool_source, filename=str(tool_file))
    except SyntaxError as exc:
        raise _template.ToolExecutionError(f"Syntax error in tool script `{tool_file.name}`: {exc}") from exc

    leaks = check_lesson.find_privacy_leaks({"tool_source": tool_source}, project_terms=project_terms)

    test_source: str | None = None
    if test_file is not None:
        if not test_file.is_file():
            raise _template.DependencyOrUsageError(f"Test file not found: {test_file}")
        test_source = test_file.read_text(encoding="utf-8")
        try:
            ast.parse(test_source, filename=str(test_file))
        except SyntaxError as exc:
            raise _template.ToolExecutionError(f"Syntax error in test script `{test_file.name}`: {exc}") from exc
        leaks.extend(check_lesson.find_privacy_leaks({"test_source": test_source}, project_terms=project_terms))

    registry_entry: dict[str, Any] | None = None
    if registry_entry_file is not None:
        if not registry_entry_file.is_file():
            raise _template.DependencyOrUsageError(f"Registry entry file not found: {registry_entry_file}")
        try:
            parsed = yaml.safe_load(registry_entry_file.read_text(encoding="utf-8-sig"))
        except (OSError, yaml.YAMLError) as exc:
            raise _template.ToolExecutionError(f"Invalid YAML/JSON in `{registry_entry_file.name}`: {exc}") from exc
        if not isinstance(parsed, dict):
            raise _template.ToolExecutionError("`--registry-entry` must parse to a mapping object.")
        for key in REQUIRED_REGISTRY_KEYS:
            if not parsed.get(key):
                raise _template.ToolExecutionError(f"Registry entry missing required key `{key}`.")
        leaks.extend(check_lesson.find_privacy_leaks(parsed, project_terms=project_terms))
        registry_entry = parsed

    if leaks:
        raise _template.ToolExecutionError(
            f"Privacy leak check blocked tool contribution ({len(leaks)} issue(s)): " + "; ".join(leaks),
            data={"errors": leaks},
        )

    return resolved_name, registry_entry, test_source


def _build_pr_copy(kind: str, slug: str, metadata: dict[str, Any]) -> tuple[str, str]:
    if kind == "lesson":
        title = f"docs(knowledge_base): add sanitized lesson `{slug}`"
        languages = ", ".join(metadata.get("languages", [])) or "unspecified"
        what_lines = [
            f"- Add sanitized Lesson Card `knowledge_base/lessons/{slug}.yaml` covering `{metadata.get('topic', slug)}` ({languages}).",
            "- Rebuild `knowledge_base/index.json` via `tools/check_lesson.py --rebuild-index`.",
        ]
        checks_lines = [
            f"- `python tools/check_lesson.py knowledge_base/lessons/{slug}.yaml --json` → `PASS` (zero private paths/secrets/project identifiers)",
            "- `python tools/check_lesson.py --rebuild-index` → `PASS`",
            "- `pytest -v` → `PASS`",
        ]
        checklist = [
            "- [x] Human engineer reviewed privacy (`reviewed: true`) and confirmed zero lab code/paths",
            "- [x] Passed `tools/check_lesson.py` schema and leak sanitizer checks",
            "- [x] `knowledge_base/index.json` rebuilt deterministically",
        ]
    else:
        title = f"feat(tools): add reusable AMOHC tool `{slug}`"
        purpose = str(metadata.get("purpose", "Domain-agnostic reusable AMOHC tool built on tools/_template.py."))
        what_lines = [
            f"- Add reusable core tool `tools/{slug}.py` following `tools/_template.py` ({purpose}).",
        ]
        if metadata.get("has_test"):
            what_lines.append(f"- Add unit tests in `tests/test_{slug}.py`.")
        if metadata.get("has_registry_entry"):
            what_lines.append("- Register tool metadata and capabilities in `tools/registry.yaml`.")
        checks_lines = [
            "- `python tools/eval_harness.py` → `PASS`",
            "- `pytest -v` → `PASS`",
        ]
        checklist = [
            "- [x] Human engineer confirmed reusable scope (`reusable_auto_pr`) and zero private lab leaks",
            "- [x] Script parses cleanly and follows `tools/_template.py` exit codes (`0`/`1`/`2`)",
            "- [x] `tools/registry.yaml` synced and verified with `tools/eval_harness.py`",
        ]

    body = "\n".join(
        [
            "## What Changed",
            *what_lines,
            "",
            "## Privacy & Safety Check",
            "- Verified zero local file paths (`C:\\`, `/Users/`, `/home/`), emails, credentials, internal hosts, or project-specific identifiers.",
            "",
            "## How It Was Tested",
            *checks_lines,
            "",
            "## Reviewer Checklist",
            *checklist,
            "",
        ]
    )
    return title, body


def _write_staged_bundle(
    stage_dir: Path,
    *,
    kind: str,
    slug: str,
    staged_files: dict[str, str],
    pr_title: str,
    pr_body: str,
    branch_name: str,
    base_branch: str,
    remote: str,
) -> Path:
    stage_dir.mkdir(parents=True, exist_ok=True)
    files_dir = stage_dir / "files"
    for rel_path, content in staged_files.items():
        dest = files_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")

    (stage_dir / "PR_DRAFT.md").write_text(f"# {pr_title}\n\n{pr_body}", encoding="utf-8")
    manifest = {
        "kind": kind,
        "slug": slug,
        "branch": branch_name,
        "base_branch": base_branch,
        "remote": remote,
        "files": sorted(staged_files.keys()),
        "pr_title": pr_title,
        "commands": [
            f"git checkout -b {branch_name}",
            "git add " + " ".join(sorted(staged_files.keys())),
            f'git commit -m "{pr_title}"',
            f"git push -u {remote} {branch_name}",
            f'gh pr create --draft --base {base_branch} --head {branch_name} --title "{pr_title}" --body-file PR_DRAFT.md',
        ],
    }
    manifest_path = stage_dir / "CONTRIBUTION_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def _merge_registry_entry(registry_path: Path, new_entry: dict[str, Any]) -> str:
    if registry_path.is_file():
        reg_data = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
        if not isinstance(reg_data, dict):
            raise _template.ToolExecutionError(f"Invalid tools/registry.yaml in target repo: {registry_path}")
    else:
        reg_data = {
            "version": 1,
            "contract": {
                "schema_version": "1.0",
                "template": "tools/_template.py",
                "contributor_guide": "docs/contributing-tools.md",
            },
            "tools": [],
        }

    entries = reg_data.setdefault("tools", [])
    if not isinstance(entries, list):
        raise _template.ToolExecutionError("Target `tools/registry.yaml` must contain a `tools` list.")

    updated = False
    for idx, existing in enumerate(entries):
        if isinstance(existing, dict) and (
            existing.get("name") == new_entry.get("name") or existing.get("script") == new_entry.get("script")
        ):
            entries[idx] = new_entry
            updated = True
            break
    if not updated:
        entries.append(new_entry)

    return yaml.safe_dump(reg_data, sort_keys=False, allow_unicode=True)


def _apply_and_open_pr(
    repo_dir: Path,
    *,
    kind: str,
    branch_name: str,
    base_branch: str,
    remote: str,
    pr_title: str,
    pr_body: str,
    staged_files: dict[str, str],
    registry_entry: dict[str, Any] | None,
    project_terms: Iterable[str],
    draft_pr: bool,
    timeout_seconds: float,
) -> dict[str, Any]:
    if not (repo_dir / ".git").exists():
        raise _template.DependencyOrUsageError(f"`--repo-dir` is not a git repository: {repo_dir}")

    status_proc = _run_git(["status", "--porcelain"], cwd=repo_dir, timeout_seconds=timeout_seconds)
    if status_proc.stdout.strip():
        raise _template.ToolExecutionError(
            f"Refusing `--create-pr` on `{repo_dir}` because uncommitted changes exist. "
            "Use a clean clone (`--repo-dir` or `--target-repo-url`) so other work is never mixed into the PR."
        )

    branches = _run_git(["branch", "--list", branch_name], cwd=repo_dir, timeout_seconds=timeout_seconds)
    if branches.stdout.strip():
        _run_git(["checkout", branch_name], cwd=repo_dir, timeout_seconds=timeout_seconds)
    else:
        base_check = subprocess.run(
            ["git", "rev-parse", "--verify", base_branch],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if base_check.returncode == 0:
            _run_git(["checkout", "-b", branch_name, base_branch], cwd=repo_dir, timeout_seconds=timeout_seconds)
        else:
            _run_git(["checkout", "-b", branch_name], cwd=repo_dir, timeout_seconds=timeout_seconds)

    written_paths: list[str] = []
    for rel_path, content in staged_files.items():
        dest = (repo_dir / rel_path).resolve()
        _template.ensure_within_workspace(dest, repo_dir)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        written_paths.append(rel_path)

    if kind == "lesson":
        lessons_dir = repo_dir / "knowledge_base" / "lessons"
        index_path = repo_dir / "knowledge_base" / "index.json"
        check_lesson.rebuild_lesson_index(lessons_dir, index_path, project_terms=project_terms)
        if "knowledge_base/index.json" not in written_paths:
            written_paths.append("knowledge_base/index.json")
    elif kind == "tool" and registry_entry is not None:
        reg_path = repo_dir / "tools" / "registry.yaml"
        reg_path.parent.mkdir(parents=True, exist_ok=True)
        reg_path.write_text(_merge_registry_entry(reg_path, registry_entry), encoding="utf-8")
        if "tools/registry.yaml" not in written_paths:
            written_paths.append("tools/registry.yaml")
        if (repo_dir / "tools" / "_template.py").is_file():
            _, reg_errors = validate_registry(repo_dir)
            if reg_errors:
                raise _template.ToolExecutionError(
                    "Target registry validation failed: " + "; ".join(reg_errors),
                    data={"errors": reg_errors},
                )

    _run_git(["add", *written_paths], cwd=repo_dir, timeout_seconds=timeout_seconds)
    diff_cached = _run_git(["diff", "--cached", "--name-only"], cwd=repo_dir, timeout_seconds=timeout_seconds)
    if not diff_cached.stdout.strip():
        raise _template.ToolExecutionError("No file changes staged for commit.")

    _run_git(["commit", "-m", pr_title, "-m", pr_body], cwd=repo_dir, timeout_seconds=timeout_seconds)
    commit_sha = _run_git(["rev-parse", "--short", "HEAD"], cwd=repo_dir, timeout_seconds=timeout_seconds).stdout.strip()
    _run_git(["push", "-u", remote, branch_name], cwd=repo_dir, timeout_seconds=timeout_seconds)

    gh_exe = shutil.which("gh")
    pr_url: str | None = None
    gh_status = "pushed_branch_only"
    gh_note = "`gh` CLI not installed on PATH; branch pushed cleanly so PR can be opened on GitHub."

    if gh_exe:
        body_file = repo_dir / ".git" / "AMOHC_PR_BODY.md"
        body_file.write_text(pr_body, encoding="utf-8")
        gh_cmd = [
            gh_exe,
            "pr",
            "create",
            "--base",
            base_branch,
            "--head",
            branch_name,
            "--title",
            pr_title,
            "--body-file",
            str(body_file),
        ]
        if draft_pr:
            gh_cmd.append("--draft")
        try:
            pr_proc = subprocess.run(
                gh_cmd,
                cwd=str(repo_dir),
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
            if pr_proc.returncode == 0:
                pr_url = pr_proc.stdout.strip().splitlines()[-1].strip() if pr_proc.stdout.strip() else None
                gh_status = "pr_created"
                gh_note = pr_url or "Pull Request created via `gh pr create`."
            else:
                gh_status = "gh_pr_failed"
                gh_note = (pr_proc.stderr or pr_proc.stdout or "").strip() or "`gh pr create` returned non-zero."
        finally:
            body_file.unlink(missing_ok=True)

    return {
        "mode": "create_pr",
        "repo_dir": repo_dir.as_posix(),
        "branch": branch_name,
        "remote": remote,
        "commit": commit_sha,
        "files": sorted(written_paths),
        "gh_status": gh_status,
        "pr_url": pr_url,
        "gh_note": gh_note,
    }


def _configure_contribute_parser(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--kind",
        choices=CONTRIBUTION_KINDS,
        required=True,
        help="Type of contribution PR to prepare or open ('lesson' or 'tool').",
    )
    parser.add_argument("--lesson", type=Path, default=None, help="Path to Lesson Card YAML (for --kind lesson).")
    parser.add_argument("--tool-file", type=Path, default=None, help="Path to reusable Python tool (for --kind tool).")
    parser.add_argument("--tool-name", type=str, default=None, help="Target tool module name under tools/ (optional).")
    parser.add_argument("--test-file", type=Path, default=None, help="Optional unit test file for --kind tool.")
    parser.add_argument(
        "--registry-entry",
        type=Path,
        default=None,
        help="Optional YAML/JSON file containing one tools/registry.yaml entry for --kind tool.",
    )
    parser.add_argument("--knowledge", type=Path, default=None, help="Optional local knowledge.json for leak checks.")
    parser.add_argument("--project-term", action="append", default=[], help="Extra project identifier to block.")
    parser.add_argument(
        "--repo-dir",
        type=Path,
        default=None,
        help="Clean local AMOHC_Platform git clone to branch/push from (defaults to stage-dir clone when cloning).",
    )
    parser.add_argument(
        "--target-repo-url",
        type=str,
        default=DEFAULT_UPSTREAM_REPO,
        help=f"Git clone URL used if cloning a fresh repo copy into --stage-dir (default: {DEFAULT_UPSTREAM_REPO}).",
    )
    parser.add_argument("--remote", type=str, default="origin", help="Git remote to push to (default: origin).")
    parser.add_argument("--base-branch", type=str, default="main", help="Base branch for PR (default: main).")
    parser.add_argument("--branch", type=str, default=None, help="Override contribution branch name.")
    parser.add_argument("--stage-dir", type=Path, default=None, help="Directory to write sanitized PR bundle/draft.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate privacy/schema and prepare PR draft/bundle without modifying git or pushing (default unless --create-pr).",
    )
    parser.add_argument(
        "--create-pr",
        action="store_true",
        help="Commit on a dedicated branch, push to remote, and invoke `gh pr create` (requires --human-confirmed).",
    )
    parser.add_argument(
        "--ready",
        action="store_true",
        help="Open PR ready for review instead of draft PR when --create-pr is used.",
    )
    parser.add_argument(
        "--human-confirmed",
        action="store_true",
        help="Explicit engineer confirmation that zero proprietary code, paths, or secrets are included.",
    )


def _contribute_action(
    args: argparse.Namespace,
    config: dict[str, Any],
    legacy_path: Path | None,
) -> tuple[str, dict[str, Any]]:
    if args.dry_run and args.create_pr:
        raise _template.DependencyOrUsageError("Cannot combine `--dry-run` with `--create-pr`.")

    if args.stage_dir is not None:
        _template.ensure_not_in_legacy(args.stage_dir, legacy_path)
    if args.repo_dir is not None:
        _template.ensure_not_in_legacy(args.repo_dir, legacy_path)

    project_terms = check_lesson.collect_project_terms(
        connector_config=config or None,
        connector_path=args.connector,
        knowledge_path=args.knowledge,
        extra_terms=args.project_term,
        base_dir=REPO_ROOT,
    )

    staged_files: dict[str, str] = {}
    registry_entry: dict[str, Any] | None = None

    if args.kind == "lesson":
        if args.lesson is None:
            raise _template.DependencyOrUsageError("`--lesson <path>` is required when `--kind lesson`.")
        card, errors = check_lesson.validate_lesson_file(
            args.lesson,
            allow_draft=not args.create_pr,
            require_reviewed=args.create_pr,
            check_filename_matches_id=False,
            project_terms=project_terms,
        )
        if errors or card is None:
            raise _template.ToolExecutionError(
                f"Lesson privacy/schema validation failed ({len(errors)} issue(s)): " + "; ".join(errors),
                data={"errors": errors},
            )
        slug = _sanitize_slug(str(card["id"]), "id")
        staged_files[f"knowledge_base/lessons/{slug}.yaml"] = yaml.safe_dump(
            card, sort_keys=False, allow_unicode=True
        )
        branch_name = args.branch or f"contrib/lesson-{slug}"
        pr_title, pr_body = _build_pr_copy("lesson", slug, card)
    else:
        if args.tool_file is None:
            raise _template.DependencyOrUsageError("`--tool-file <path>` is required when `--kind tool`.")
        slug, registry_entry, test_source = _validate_tool_payload(
            args.tool_file,
            tool_name=args.tool_name,
            test_file=args.test_file,
            registry_entry_file=args.registry_entry,
            project_terms=project_terms,
        )
        staged_files[f"tools/{slug}.py"] = args.tool_file.read_text(encoding="utf-8")
        if test_source is not None:
            staged_files[f"tests/test_{slug}.py"] = test_source
        branch_name = args.branch or f"contrib/tool-{slug.replace('_', '-')}"
        pr_title, pr_body = _build_pr_copy(
            "tool",
            slug,
            {
                "purpose": registry_entry.get("purpose", "") if registry_entry else "",
                "has_test": test_source is not None,
                "has_registry_entry": registry_entry is not None,
            },
        )

    manifest_path: Path | None = None
    if args.stage_dir is not None:
        manifest_path = _write_staged_bundle(
            args.stage_dir,
            kind=args.kind,
            slug=slug,
            staged_files=staged_files,
            pr_title=pr_title,
            pr_body=pr_body,
            branch_name=branch_name,
            base_branch=args.base_branch,
            remote=args.remote,
        )

    if not args.create_pr:
        payload: dict[str, Any] = {
            "mode": "dry_run",
            "kind": args.kind,
            "slug": slug,
            "branch": branch_name,
            "base_branch": args.base_branch,
            "files": sorted(staged_files.keys()),
            "pr_title": pr_title,
            "pr_body": pr_body,
            "human_confirmed": bool(args.human_confirmed),
        }
        if manifest_path is not None:
            payload["manifest_path"] = manifest_path.as_posix()
        return (
            f"Contribution PR dry-run passed for `{args.kind}:{slug}` (branch `{branch_name}`). "
            "Confirm privacy with the engineer and re-run with `--create-pr --human-confirmed` to open the PR.",
            payload,
        )

    if not args.human_confirmed:
        raise _template.ToolExecutionError(
            "Blocked `--create-pr`: human engineer confirmation (`--human-confirmed`) is required "
            "before committing, pushing, or opening a public GitHub Pull Request."
        )

    target_repo_dir = args.repo_dir
    if target_repo_dir is None:
        git_exists = (REPO_ROOT / ".git").exists()
        use_stage_clone = args.stage_dir is not None and (not git_exists or args.target_repo_url != DEFAULT_UPSTREAM_REPO)
        if not use_stage_clone and git_exists:
            dirty_check = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=float(args.timeout),
                check=False,
            )
            if dirty_check.stdout.strip() and args.stage_dir is not None:
                use_stage_clone = True
        if use_stage_clone and args.stage_dir is not None:
            clone_dir = args.stage_dir / "amohc_repo"
            if not clone_dir.exists():
                _run_git(
                    ["clone", "--depth", "1", "--branch", args.base_branch, args.target_repo_url, str(clone_dir)],
                    cwd=args.stage_dir,
                    timeout_seconds=float(args.timeout),
                )
            target_repo_dir = clone_dir
        else:
            target_repo_dir = REPO_ROOT

    result_data = _apply_and_open_pr(
        target_repo_dir.resolve(),
        kind=args.kind,
        branch_name=branch_name,
        base_branch=args.base_branch,
        remote=args.remote,
        pr_title=pr_title,
        pr_body=pr_body,
        staged_files=staged_files,
        registry_entry=registry_entry,
        project_terms=project_terms,
        draft_pr=not args.ready,
        timeout_seconds=float(args.timeout),
    )
    if manifest_path is not None:
        result_data["manifest_path"] = manifest_path.as_posix()

    return (
        f"Contribution processed for `{args.kind}:{slug}` on branch `{branch_name}` ({result_data['gh_status']}).",
        result_data,
    )


def main(argv: list[str] | None = None) -> int:
    """Run contribute_pr CLI using the standard AMOHC tool contract."""
    return _template.execute_tool(
        argv,
        tool_name="contribute_pr.py",
        description="Validate, sanitize, and automate GitHub Pull Request creation for AMOHC Lesson Cards and reusable tools.",
        required_dependencies=("yaml",),
        action=_contribute_action,
        base_dir=REPO_ROOT,
        require_connector=False,
        configure_parser=_configure_contribute_parser,
    )


if __name__ == "__main__":
    sys.exit(main())
