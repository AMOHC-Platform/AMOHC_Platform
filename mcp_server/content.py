"""Read-only content loaders for reviewed AMOHC skills, roles, workflows, templates, and docs."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import yaml

from mcp_server import DEFAULT_MCP_URL, FRAMEWORK_VERSION, KB_VERSION, SCHEMA_VERSION

REPO_ROOT = Path(__file__).resolve().parents[1]
SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
ALLOWED_TEMPLATE_PROFILES = ("default", "mpi")
DEFAULT_LESSON_SEARCH_LIMIT = 10
MAX_LESSON_SEARCH_LIMIT = 25


def _validate_slug(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"`{label}` must be a non-empty string.")
    cleaned = value.strip()
    if not SAFE_SLUG_RE.match(cleaned):
        raise ValueError(
            f"Invalid `{label}`: only letters, digits, hyphens, and underscores are allowed."
        )
    return cleaned


def _parse_skill_frontmatter(skill_path: Path) -> tuple[dict[str, Any], str]:
    text = skill_path.read_text(encoding="utf-8")
    if text.startswith("---\n"):
        parts = text.split("---\n", 2)
        if len(parts) == 3:
            meta = yaml.safe_load(parts[1]) or {}
            if isinstance(meta, dict):
                return meta, parts[2].strip()
    return {}, text.strip()


def _extract_markdown_heading(text: str, fallback: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return fallback


def get_mcp_url() -> str:
    """Return the configured public or self-hosted MCP endpoint URL."""
    configured = os.environ.get("AMOHC_MCP_URL", "").strip()
    return configured or DEFAULT_MCP_URL


def get_version() -> dict[str, Any]:
    """Return AMOHC framework, schema, knowledge-base versions, and read-only metadata."""
    return {
        "framework_version": FRAMEWORK_VERSION,
        "schema_version": SCHEMA_VERSION,
        "kb_version": KB_VERSION,
        "mcp_url": get_mcp_url(),
        "read_only": True,
    }


def list_skills() -> dict[str, Any]:
    """List all reviewed AMOHC skills from .agents/skills/."""
    skills_dir = REPO_ROOT / ".agents" / "skills"
    items: list[dict[str, str]] = []
    if skills_dir.is_dir():
        for entry in sorted(skills_dir.iterdir(), key=lambda p: p.name):
            skill_file = entry / "SKILL.md"
            if entry.is_dir() and skill_file.is_file():
                meta, _ = _parse_skill_frontmatter(skill_file)
                items.append(
                    {
                        "name": str(meta.get("name") or entry.name),
                        "description": str(meta.get("description") or "").strip(),
                    }
                )
    return {"skills": items}


def get_skill(name: str) -> dict[str, Any]:
    """Return the full SKILL.md playbook for a reviewed AMOHC skill."""
    slug = _validate_slug(name, "name")
    skill_file = REPO_ROOT / ".agents" / "skills" / slug / "SKILL.md"
    if not skill_file.is_file():
        raise FileNotFoundError(f"Unknown skill: {slug}")
    meta, body = _parse_skill_frontmatter(skill_file)
    return {
        "name": str(meta.get("name") or slug),
        "description": str(meta.get("description") or "").strip(),
        "content": body,
    }


def list_roles() -> dict[str, Any]:
    """List all reviewed specialist agent roles from .agents/roles/."""
    roles_dir = REPO_ROOT / ".agents" / "roles"
    items: list[dict[str, str]] = []
    if roles_dir.is_dir():
        for role_file in sorted(roles_dir.glob("*.md"), key=lambda p: p.name):
            if role_file.name.lower() == "readme.md":
                continue
            text = role_file.read_text(encoding="utf-8")
            items.append(
                {
                    "name": role_file.stem,
                    "title": _extract_markdown_heading(text, role_file.stem),
                }
            )
    return {"roles": items}


def get_role(name: str) -> dict[str, Any]:
    """Return the full role card (mission, permissions, boundaries) for a role."""
    slug = _validate_slug(name, "name")
    if slug.lower() == "readme":
        raise FileNotFoundError(f"Unknown role: {slug}")
    role_file = REPO_ROOT / ".agents" / "roles" / f"{slug}.md"
    if not role_file.is_file():
        raise FileNotFoundError(f"Unknown role: {slug}")
    text = role_file.read_text(encoding="utf-8")
    return {
        "name": slug,
        "title": _extract_markdown_heading(text, slug),
        "content": text,
    }


def get_workflow(name: str = "modernize-codebase") -> dict[str, Any]:
    """Return a reviewed workflow sequence from .agents/workflows/."""
    slug = _validate_slug(name, "name")
    workflow_file = REPO_ROOT / ".agents" / "workflows" / f"{slug}.md"
    if not workflow_file.is_file():
        raise FileNotFoundError(f"Unknown workflow: {slug}")
    text = workflow_file.read_text(encoding="utf-8")
    return {
        "name": slug,
        "title": _extract_markdown_heading(text, slug),
        "content": text,
    }


def get_connector_template(profile: str = "default") -> dict[str, Any]:
    """Return starter connector.yaml and progress_template.md templates."""
    cleaned = _validate_slug(profile, "profile").lower()
    if cleaned not in ALLOWED_TEMPLATE_PROFILES:
        raise ValueError(
            f"Unknown profile `{cleaned}`. Choose one of: {', '.join(ALLOWED_TEMPLATE_PROFILES)}."
        )
    tpl_dir = REPO_ROOT / "connectors" / "_template"
    connector_yaml = (tpl_dir / "connector.yaml").read_text(encoding="utf-8")
    progress_md = (tpl_dir / "progress_template.md").read_text(encoding="utf-8")
    result: dict[str, Any] = {
        "profile": cleaned,
        "connector_yaml": connector_yaml,
        "progress_template_md": progress_md,
    }
    if cleaned == "mpi":
        result["profile_notes"] = (
            "Set `execution.legacy_build_cmd` (e.g. 'make'), `execution.legacy_run_cmd` "
            "(e.g. 'mpirun -np 2 ./solver'), `execution.env` (e.g. OMP_NUM_THREADS), "
            "and list all output files under `verification.outputs`."
        )
    return result


def list_docs() -> dict[str, Any]:
    """List available AMOHC documentation slugs and titles."""
    docs_dir = REPO_ROOT / "docs"
    items: list[dict[str, str]] = []
    if docs_dir.is_dir():
        for doc_file in sorted(docs_dir.glob("*.md"), key=lambda p: p.name):
            text = doc_file.read_text(encoding="utf-8")
            items.append(
                {
                    "slug": doc_file.stem,
                    "title": _extract_markdown_heading(text, doc_file.stem),
                }
            )
    changelog_path = REPO_ROOT / "CHANGELOG.md"
    if changelog_path.is_file():
        text = changelog_path.read_text(encoding="utf-8")
        items.append(
            {
                "slug": "changelog",
                "title": _extract_markdown_heading(text, "Changelog"),
            }
        )
    return {"docs": items}


def get_doc(slug: str) -> dict[str, Any]:
    """Return markdown content for a reviewed documentation page or changelog."""
    cleaned = _validate_slug(slug, "slug")
    if cleaned.lower() == "changelog":
        doc_file = REPO_ROOT / "CHANGELOG.md"
    else:
        doc_file = REPO_ROOT / "docs" / f"{cleaned}.md"
    if not doc_file.is_file():
        raise FileNotFoundError(f"Unknown documentation slug: {cleaned}")
    text = doc_file.read_text(encoding="utf-8")
    return {
        "slug": cleaned,
        "title": _extract_markdown_heading(text, cleaned),
        "content": text,
    }


def _load_reviewed_lesson_index() -> list[dict[str, Any]]:
    index_path = REPO_ROOT / "knowledge_base" / "index.json"
    if not index_path.is_file():
        return []
    raw = json.loads(index_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return []
    lessons = raw.get("lessons", [])
    if not isinstance(lessons, list):
        return []
    return [entry for entry in lessons if isinstance(entry, dict) and entry.get("reviewed") is True]


def _load_lesson_file(rel_path: str) -> dict[str, Any] | None:
    lessons_dir = (REPO_ROOT / "knowledge_base" / "lessons").resolve()
    candidate = (REPO_ROOT / rel_path).resolve()
    try:
        candidate.relative_to(lessons_dir)
    except ValueError:
        return None
    if not candidate.is_file():
        return None
    data = yaml.safe_load(candidate.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("reviewed") is not True:
        return None
    return data


def search_lessons(
    language: str | None = None,
    topic: str | None = None,
    limit: int = DEFAULT_LESSON_SEARCH_LIMIT,
) -> dict[str, Any]:
    """Search reviewed Lesson Cards in knowledge_base/index.json by language and/or topic."""
    if language is not None and not isinstance(language, str):
        raise ValueError("`language` must be a string.")
    if topic is not None and not isinstance(topic, str):
        raise ValueError("`topic` must be a string.")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > MAX_LESSON_SEARCH_LIMIT:
        raise ValueError(f"`limit` must be an integer between 1 and {MAX_LESSON_SEARCH_LIMIT}.")

    lang_filter = language.strip().lower() if language else ""
    topic_filter = topic.strip().lower() if topic else ""

    matches: list[dict[str, Any]] = []
    for entry in _load_reviewed_lesson_index():
        entry_langs = [str(item).strip().lower() for item in entry.get("languages", []) if str(item).strip()]
        if lang_filter and lang_filter not in entry_langs:
            continue

        rel_file = str(entry.get("file", "")).strip()
        card = _load_lesson_file(rel_file) if rel_file else None
        if card is None:
            continue

        if topic_filter:
            haystack = " ".join(
                [
                    str(entry.get("id", "")),
                    str(entry.get("topic", "")),
                    str(card.get("symptom", "")),
                    str(card.get("root_cause", "")),
                    str(card.get("rule", "")),
                ]
            ).lower()
            if topic_filter not in haystack:
                continue

        matches.append(
            {
                "id": str(card.get("id") or entry.get("id", "")),
                "topic": str(card.get("topic") or entry.get("topic", "")),
                "languages": list(card.get("languages") or entry.get("languages", [])),
                "rule": str(card.get("rule", "")),
                "source_pr": str(card.get("source_pr", "")),
                "reviewed": True,
            }
        )

    return {
        "lessons": matches[:limit],
        "total": len(matches),
        "limit": limit,
    }


def get_lesson(lesson_id: str) -> dict[str, Any]:
    """Return a full reviewed Lesson Card by ID."""
    cleaned = _validate_slug(lesson_id, "id")
    for entry in _load_reviewed_lesson_index():
        if str(entry.get("id", "")).strip() == cleaned:
            rel_file = str(entry.get("file", "")).strip()
            card = _load_lesson_file(rel_file) if rel_file else None
            if card is not None:
                return {
                    "id": str(card.get("id") or cleaned),
                    "topic": str(card.get("topic", "")),
                    "languages": list(card.get("languages", [])),
                    "symptom": str(card.get("symptom", "")),
                    "root_cause": str(card.get("root_cause", "")),
                    "rule": str(card.get("rule", "")),
                    "regression_check": str(card.get("regression_check", "")),
                    "source_pr": str(card.get("source_pr", "")),
                    "reviewed": True,
                }
    raise FileNotFoundError(f"Unknown reviewed lesson: {cleaned}")
