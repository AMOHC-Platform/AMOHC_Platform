"""Tests ensuring all portfolio-synced documentation files and CHANGELOG.md exist and are valid."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

REQUIRED_DOC_FILES = (
    "docs/overview.md",
    "docs/quickstart.md",
    "docs/adapter-setup.md",
    "docs/workflow.md",
    "docs/verification.md",
    "docs/mcp-tools.md",
    "docs/architecture.md",
)


def test_required_docs_exist_and_have_h1_headings() -> None:
    """All 7 upstream docs files required by nikhilchakravarthy.me/amohc must exist with H1 titles."""
    for rel_path in REQUIRED_DOC_FILES:
        doc_path = REPO_ROOT / rel_path
        assert doc_path.is_file(), f"Missing required doc: {rel_path}"
        content = doc_path.read_text(encoding="utf-8").strip()
        assert content.startswith("# "), f"{rel_path} must begin with a top-level '# ' Markdown heading"
        assert len(content.splitlines()) >= 15, f"{rel_path} looks unexpectedly short"


def test_quickstart_commands_match_heat1d_c_connectors() -> None:
    """Quickstart guide must reference the real heat1d_c and planted-bug connector paths."""
    quickstart = (REPO_ROOT / "docs" / "quickstart.md").read_text(encoding="utf-8")
    for expected_snippet in (
        "python tools/check_connector.py connectors/heat1d_c/connector.yaml",
        "python tools/verify.py connectors/heat1d_c/connector.yaml",
        "python tools/verify.py --sandbox connectors/heat1d_c/connector.yaml",
        "python tools/verify.py examples/heat1d_c/tests/planted_bug_connector.yaml",
    ):
        assert expected_snippet in quickstart


def test_changelog_follows_keep_a_changelog_with_v010() -> None:
    """CHANGELOG.md must exist, follow Keep a Changelog structure, and include 0.1.0."""
    changelog_path = REPO_ROOT / "CHANGELOG.md"
    assert changelog_path.is_file()
    content = changelog_path.read_text(encoding="utf-8")
    assert "# Changelog" in content
    assert "Keep a Changelog" in content
    assert "## [0.1.0]" in content
