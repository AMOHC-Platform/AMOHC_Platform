"""Sanity checks for core AMOHC skills and progress_template.md."""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


def _parse_frontmatter(skill_path: Path) -> tuple[dict, str]:
    text = skill_path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{skill_path} must start with YAML frontmatter"
    _, fm_text, body = text.split("---\n", 2)
    metadata = yaml.safe_load(fm_text)
    assert isinstance(metadata, dict)
    return metadata, body


def test_core_skills_exist_and_have_valid_frontmatter() -> None:
    """Core skills must have valid metadata, guardrails, and no hardcoded project names."""
    expected = {
        "setup-adapter": (
            "LICENSE",
            "license_confirmed",
            "ai_sharing_allowed",
            "Makefile",
            "CMakeLists.txt",
            ".f90",
            "setup_adapter.py",
            "check_connector.py",
            "progress_template.md",
            "onboarding_questions",
            "recommended_build_cmd",
            "interactive multiple-choice",
            "(Recommended)",
        ),
        "map-codebase": ("check_connector.py", "map_deps.py", "project.legacy_path"),
        "extract-knowledge": (
            "Open Questions",
            "check_knowledge.py",
            "project.legacy_path",
            "interactive multiple-choice",
            "mme_server.py",
        ),
        "plan-port": ("bottom-up", "needs_review", "Human Approved: no", "mme_server.py", "mme_board.py approve"),
        "port-routine": ("check_connector.py", "Human Approved", "mme_board.py"),
        "structure-mirror": (
            "check_connector.py",
            "check_structure_equivalence.py",
            "verify.py",
            "project.legacy_path",
            "Human Approved",
            "tools/sandbox_run.py",
            "verification.golden_output_path",
            "AGENTS.md",
        ),
        "verify-and-benchmark": ("check_connector.py", "verify.py", "NaN", "contribute_pr.py"),
        "mme-manager": (
            "check_connector.py",
            "mme_server.py",
            "wait-approved",
            "check-approved",
            "approved_by_human == true",
            "interactive multiple-choice",
            "contribute_pr.py",
        ),
        "create-tool": (
            "tools/registry.yaml",
            "tools/_template.py",
            "connectors/<project>/tools/",
            "extractor_cmd",
            "submit_cmd",
            "NaN",
            "tool_requests.json",
            "mme_server.py",
            "contribute_pr.py",
        ),
        "distill-lesson": (
            "tools/check_lesson.py",
            "tools/contribute_pr.py",
            "knowledge_base/index.json",
            "reviewed: true",
            "interactive multiple-choice",
            "mme_server.py",
        ),
    }
    for skill_name, required_phrases in expected.items():
        skill_path = REPO_ROOT / ".agents" / "skills" / skill_name / "SKILL.md"
        assert skill_path.is_file(), f"Missing skill: {skill_path}"
        meta, body = _parse_frontmatter(skill_path)
        assert meta.get("name") == skill_name
        assert isinstance(meta.get("description"), str) and meta["description"].strip()
        lowered = body.lower()
        assert "heat1d" not in lowered and "nscouette" not in lowered
        for phrase in required_phrases:
            assert phrase in body


def test_progress_template_has_mme_compatible_columns() -> None:
    """progress_template.md must include MME-compatible task, role, status, and approval columns."""
    template_path = REPO_ROOT / "connectors" / "_template" / "progress_template.md"
    assert template_path.is_file()
    content = template_path.read_text(encoding="utf-8")
    for required in (
        "Task ID",
        "Routine / Scope",
        "Source File & Lines",
        "Agent Role",
        "Status",
        "Human Approved",
        "Verify & Speed Result",
    ):
        assert required in content


def test_roles_and_workflows_folders_are_separated() -> None:
    """Roles (.agents/roles/) and workflows (.agents/workflows/) must exist with clear boundaries."""
    workflow_path = REPO_ROOT / ".agents" / "workflows" / "modernize-codebase.md"
    assert workflow_path.is_file()
    workflow_text = workflow_path.read_text(encoding="utf-8")
    assert "Human Approved: yes" in workflow_text
    assert "Porter" in workflow_text and "Verifier" in workflow_text and "Structurer" in workflow_text

    roles_readme = REPO_ROOT / ".agents" / "roles" / "README.md"
    assert roles_readme.is_file()
    assert "structurer.md" in roles_readme.read_text(encoding="utf-8")

    template_text = (REPO_ROOT / "connectors" / "_template" / "progress_template.md").read_text(encoding="utf-8")
    assert "`structurer`" in template_text

    for role_file, required_phrases in (
        ("mapper.md", ("Permissions & Boundaries", "map-codebase/SKILL.md", "project.legacy_path")),
        ("extractor.md", ("Permissions & Boundaries", "extract-knowledge/SKILL.md", "project.legacy_path")),
        ("porter.md", ("Permissions & Boundaries", "port-routine/SKILL.md", "project.legacy_path")),
        ("verifier.md", ("Permissions & Boundaries", "verify-and-benchmark/SKILL.md", "tools/verify.py")),
        ("optimizer.md", ("Permissions & Boundaries", "verify-and-benchmark/SKILL.md", "Verifier")),
        (
            "manager.md",
            (
                "Permissions & Boundaries",
                "mme-manager/SKILL.md",
                "Zero self-approval",
                "wait-approved",
                "mme_server.py",
            ),
        ),
        (
            "structurer.md",
            (
                "Permissions & Boundaries",
                "structure-mirror/SKILL.md",
                "Zero logic or math edits",
                "project.legacy_path",
                "tools/verify.py",
                "tools/sandbox_run.py",
                "tools/check_structure_equivalence.py",
                "verification.golden_output_path",
                "AGENTS.md",
                "Human Approved: yes",
            ),
        ),
    ):
        role_path = REPO_ROOT / ".agents" / "roles" / role_file
        assert role_path.is_file(), f"Missing role card: {role_path}"
        text = role_path.read_text(encoding="utf-8")
        assert "heat1d" not in text.lower() and "nscouette" not in text.lower()
        for phrase in required_phrases:
            assert phrase in text


def test_claude_md_bridges_to_agents_without_hardcoding() -> None:
    """CLAUDE.md must point Claude Code cleanly to AGENTS.md and runtime rules without dev/project noise."""
    claude_md = REPO_ROOT / "CLAUDE.md"
    assert claude_md.is_file()
    content = claude_md.read_text(encoding="utf-8")
    assert "@AGENTS.md" in content
    assert "@.agents/rules/modernization-safety.md" in content
    assert "git-amo-conventions" not in content
    assert ".agents/skills/" in content
    assert "distill-lesson" in content
    assert "--sandbox" in content
    assert "mme_server.py" in content
    lowered = content.lower()
    assert "interactive multiple-choice" in lowered
    assert "heat1d" not in lowered and "nscouette" not in lowered
    assert "amo-" not in lowered and "linear" not in lowered


def test_runtime_harness_separated_from_contributor_docs() -> None:
    """Always-on runtime harness files must stay free of contributor AMO/Linear workflow clutter."""
    assert (REPO_ROOT / "CONTRIBUTING.md").is_file()
    assert not (REPO_ROOT / ".agents" / "rules" / "git-amo-conventions.md").exists()
    assert (REPO_ROOT / ".agents" / "rules" / "modernization-safety.md").is_file()

    runtime_files = [
        REPO_ROOT / "AGENTS.md",
        REPO_ROOT / "CLAUDE.md",
        *(REPO_ROOT / ".agents" / "rules").glob("*.md"),
        *(REPO_ROOT / ".agents" / "roles").glob("*.md"),
        *(REPO_ROOT / ".agents" / "workflows").glob("*.md"),
        *(REPO_ROOT / ".agents" / "skills").glob("*/SKILL.md"),
    ]
    for path in runtime_files:
        text = path.read_text(encoding="utf-8").lower()
        assert "amo-" not in text, f"Unexpected contributor ticket ref in {path}"
        assert "linear" not in text, f"Unexpected Linear reference in {path}"
        assert "git-amo-conventions" not in text, f"Stale dev rule reference in {path}"
        assert "heat1d" not in text and "nscouette" not in text, f"Hardcoded project in {path}"
