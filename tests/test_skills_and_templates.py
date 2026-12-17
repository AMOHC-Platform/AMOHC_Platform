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
        "port-routine": ("check_connector.py", "Human Approved", "mme_board.py"),
        "verify-and-benchmark": ("check_connector.py", "verify.py", "NaN"),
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
