"""Sanitizer and validator for AMOHC Shared Central Brain Lesson Cards (`knowledge_base/lessons/*.yaml`)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import _template  # noqa: E402

REQUIRED_LESSON_FIELDS = (
    "id",
    "languages",
    "topic",
    "symptom",
    "root_cause",
    "rule",
    "regression_check",
)

TEXT_MIN_LENGTHS = {
    "topic": 5,
    "symptom": 10,
    "root_cause": 10,
    "rule": 10,
    "regression_check": 10,
}

KEBAB_CASE_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DEFAULT_INDEX_VERSION = "0.1.0"

BUNDLED_PROJECT_IDENTIFIERS = (
    "heat1d",
    "heat1d_c",
    "heat1d_f90",
    "nscouette",
    "tc0040",
    "step_heat",
    "compute_l2_norm",
)

_GENERIC_TERM_ALLOWLIST = frozenset(
    {
        "legacy",
        "modern",
        "source",
        "sources",
        "src",
        "test",
        "tests",
        "work",
        "main",
        "init",
        "solver",
        "solve",
        "utils",
        "util",
        "helper",
        "helpers",
        "kernel",
        "kernels",
        "module",
        "driver",
        "program",
        "script",
        "scripts",
        "output",
        "outputs",
        "input",
        "inputs",
        "data",
        "config",
        "default",
        "build",
        "python",
        "fortran",
        "cuda",
        "cmake",
        "make",
        "yaml",
        "json",
        "mpi",
        "openmp",
        "slurm",
        "code",
        "file",
        "files",
    }
)

_LEAK_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "Windows local or UNC file path",
        re.compile(
            r"(?<![A-Za-z0-9_])[A-Za-z]:(?:\\[^\s\"'`,;)]*|/(?!/)[^\s\"'`,;)]*)"
            r"|(?<!\S)\\\\[A-Za-z0-9._-]+\\[^\s\"']+"
        ),
        "<LOCAL_PATH>",
    ),
    (
        "Unix/macOS local or home directory path",
        re.compile(
            r"(?<![A-Za-z0-9_./~])~(?:\\|/)[^\s\"'`,;)]+"
            r"|(?:\$HOME|\$\{HOME\}|%USERPROFILE%|%HOMEPATH%|%USERNAME%)(?:[\\/][^\s\"'`,;)]*)?"
            r"|(?<![A-Za-z0-9_./-])/(?:Users|home|root|scratch|gpfs|lustre|mnt|Volumes|private|var|etc|opt|tmp|cygdrive)/(?:[^\s\"'`,;)]*)"
            r"|(?<![A-Za-z0-9_.:/-])/[A-Za-z0-9._-]+/[A-Za-z0-9._/-]+"
        ),
        "<LOCAL_PATH>",
    ),
    (
        "email address",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "<REDACTED_EMAIL>",
    ),
    (
        "PEM private key block",
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
        "<REDACTED_SECRET>",
    ),
    (
        "URL with embedded credentials",
        re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*://[^\s/@:]+:[^\s/@]+@[^\s\"']+"),
        "<REDACTED_SECRET>",
    ),
    (
        "API key, token, or credential",
        re.compile(
            r"\b(?:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,}"
            r"|sk-(?:proj-|ant-[A-Za-z0-9_-]*-)?[A-Za-z0-9_-]{16,}"
            r"|lin_api_[A-Za-z0-9]{16,}"
            r"|(?:AKIA|ASIA)[0-9A-Z]{16}"
            r"|xox[baprs]-[A-Za-z0-9-]{10,}"
            r"|AIza[0-9A-Za-z_-]{20,}"
            r"|(?:hf|pypi|npm)_[A-Za-z0-9_-]{16,}"
            r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})\b"
            r"|\bBearer\s+[A-Za-z0-9._~+/=-]{12,}"
        ),
        "<REDACTED_SECRET>",
    ),
    (
        "hardcoded secret or password assignment",
        re.compile(
            r"\b(?:api_?key|secret_?key|access_?token|auth_?token|client_?secret|password|passwd|private_?key)\s*[:=]\s*[\"']?[A-Za-z0-9/+=._-]{6,}[\"']?",
            re.IGNORECASE,
        ),
        "<REDACTED_SECRET>",
    ),
    (
        "private IPv4 address or internal cluster hostname",
        re.compile(
            r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}"
            r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|169\.254\.\d{1,3}\.\d{1,3})\b"
            r"|\b[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.(?:internal|local|corp|lan|hpc\.local)\b"
        ),
        "<REDACTED_HOST>",
    ),
)

_UNRESOLVED_PLACEHOLDERS = (
    "<LOCAL_PATH>",
    "<REDACTED_EMAIL>",
    "<REDACTED_SECRET>",
    "<REDACTED_HOST>",
    "<PROJECT_IDENTIFIER>",
)


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _compile_term_pattern(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(term)}(?![A-Za-z0-9_])", re.IGNORECASE)


def _maybe_add_path_stem(raw_path: Any, terms: set[str], blocked_lower: set[str]) -> None:
    if not _is_non_empty_str(raw_path):
        return
    p = Path(str(raw_path).strip())
    for candidate in (p.stem, p.name if "." in p.name else ""):
        cleaned = candidate.strip()
        if len(cleaned) >= 4 and cleaned.lower() not in _GENERIC_TERM_ALLOWLIST and cleaned.lower() not in blocked_lower:
            terms.add(cleaned)


def collect_project_terms(
    *,
    connector_config: dict[str, Any] | None = None,
    connector_path: Path | None = None,
    knowledge_path: Path | None = None,
    extra_terms: Iterable[str] = (),
    base_dir: Path | None = None,
) -> list[str]:
    """Collect project-specific identifiers that must never leak into shared Lesson Cards."""
    terms: set[str] = set(BUNDLED_PROJECT_IDENTIFIERS)
    blocked_lower: set[str] = set()

    if connector_config and isinstance(connector_config.get("project"), dict):
        proj = connector_config["project"]
        for lang_key in ("legacy_language", "target_language"):
            if _is_non_empty_str(proj.get(lang_key)):
                blocked_lower.add(str(proj[lang_key]).strip().lower())

        proj_name = proj.get("name")
        if _is_non_empty_str(proj_name):
            cleaned_name = str(proj_name).strip()
            if cleaned_name.lower() not in blocked_lower:
                terms.add(cleaned_name)

            if knowledge_path is None and base_dir is not None:
                auto_knowledge = base_dir / "work" / cleaned_name / "knowledge" / "knowledge.json"
                if auto_knowledge.is_file():
                    knowledge_path = auto_knowledge

        _maybe_add_path_stem(proj.get("legacy_path"), terms, blocked_lower)
        _maybe_add_path_stem(proj.get("modern_output_path"), terms, blocked_lower)

        if connector_path is not None:
            tools_dir = connector_path.resolve().parent / "tools"
            if tools_dir.is_dir():
                for py_file in tools_dir.glob("*.py"):
                    _maybe_add_path_stem(py_file.name, terms, blocked_lower)

    if knowledge_path is not None:
        if not knowledge_path.is_file():
            raise _template.DependencyOrUsageError(f"Knowledge file not found: {knowledge_path}")
        try:
            kdata = json.loads(knowledge_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise _template.DependencyOrUsageError(f"Could not parse knowledge file {knowledge_path}: {exc}") from exc

        if isinstance(kdata, dict):
            if _is_non_empty_str(kdata.get("legacy_language")):
                blocked_lower.add(str(kdata["legacy_language"]).strip().lower())
            if _is_non_empty_str(kdata.get("project")):
                proj_str = str(kdata["project"]).strip()
                if proj_str.lower() not in blocked_lower:
                    terms.add(proj_str)
            routines = kdata.get("routines")
            if isinstance(routines, list):
                for entry in routines:
                    if not isinstance(entry, dict):
                        continue
                    _maybe_add_path_stem(entry.get("file"), terms, blocked_lower)
                    rid = entry.get("routine_id")
                    if _is_non_empty_str(rid):
                        rid_text = str(rid).strip()
                        short_name = rid_text.split("::")[-1].strip()
                        for cand in (rid_text, short_name):
                            if (
                                len(cand) >= 4
                                and cand.lower() not in _GENERIC_TERM_ALLOWLIST
                                and cand.lower() not in blocked_lower
                            ):
                                terms.add(cand)

    for extra in extra_terms:
        if _is_non_empty_str(extra):
            terms.add(str(extra).strip())

    return sorted(terms, key=lambda item: (-len(item), item.lower()))


def sanitize_text(text: str, project_terms: Iterable[str] = ()) -> tuple[str, list[dict[str, str]]]:
    """Strip sensitive paths, emails, tokens, hosts, and project terms from text."""
    findings: list[dict[str, str]] = []
    redacted = text

    for label, pattern, replacement in _LEAK_RULES:
        def _replace(match: re.Match[str], _label: str = label, _rep: str = replacement) -> str:
            findings.append({"category": _label, "match": match.group(0)})
            return _rep

        redacted = pattern.sub(_replace, redacted)

    ordered_terms = sorted({t.strip() for t in project_terms if _is_non_empty_str(t)}, key=lambda s: (-len(s), s.lower()))
    for term in ordered_terms:
        term_re = _compile_term_pattern(term)

        def _replace_term(match: re.Match[str], _term: str = term) -> str:
            findings.append({"category": f"project-specific identifier `{_term}`", "match": match.group(0)})
            return "<PROJECT_IDENTIFIER>"

        redacted = term_re.sub(_replace_term, redacted)

    return redacted, findings


def sanitize_lesson_data(card: dict[str, Any], project_terms: Iterable[str] = ()) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Return a deep-sanitized copy of a Lesson Card dict plus detected privacy findings."""
    all_findings: list[dict[str, str]] = []
    cleaned: dict[str, Any] = {}
    for key, val in card.items():
        if isinstance(val, str):
            redacted, found = sanitize_text(val, project_terms=project_terms)
            cleaned[key] = redacted
            for item in found:
                all_findings.append({"field": str(key), **item})
        elif isinstance(val, list):
            new_list: list[Any] = []
            for idx, elem in enumerate(val):
                if isinstance(elem, str):
                    redacted, found = sanitize_text(elem, project_terms=project_terms)
                    new_list.append(redacted)
                    for item in found:
                        all_findings.append({"field": f"{key}[{idx}]", **item})
                else:
                    new_list.append(elem)
            cleaned[key] = new_list
        else:
            cleaned[key] = val
    return cleaned, all_findings


def _iter_card_strings(card: dict[str, Any]) -> Iterable[tuple[str, str]]:
    for key, val in card.items():
        if isinstance(val, str):
            yield str(key), val
        elif isinstance(val, list):
            for idx, elem in enumerate(val):
                if isinstance(elem, str):
                    yield f"{key}[{idx}]", elem


def find_privacy_leaks(card: dict[str, Any], *, project_terms: Iterable[str] = ()) -> list[str]:
    """Detect local paths, emails, secrets, internal hosts, and project terms in a Lesson Card."""
    errors: list[str] = []
    ordered_terms = sorted({t.strip() for t in project_terms if _is_non_empty_str(t)}, key=lambda s: (-len(s), s.lower()))

    for field_name, text in _iter_card_strings(card):
        for marker in _UNRESOLVED_PLACEHOLDERS:
            if marker in text:
                errors.append(
                    f"Field `{field_name}` contains unresolved sanitization placeholder `{marker}`. "
                    "Rewrite it into a universal, path-free statement."
                )

        for label, pattern, _ in _LEAK_RULES:
            for match in pattern.finditer(text):
                snippet = match.group(0)
                if len(snippet) > 48:
                    snippet = snippet[:45] + "..."
                errors.append(f"Privacy leak in `{field_name}` ({label}): `{snippet}`.")

        for term in ordered_terms:
            if _compile_term_pattern(term).search(text):
                errors.append(
                    f"Project-specific identifier `{term}` leaked in `{field_name}`. "
                    "Generalize to universal language/pattern wording."
                )

    return errors


def validate_lesson_data(
    card: Any,
    *,
    expected_id: str | None = None,
    allow_draft: bool = False,
    require_reviewed: bool = False,
    project_terms: Iterable[str] = (),
) -> list[str]:
    """Validate a parsed Lesson Card dict for required schema and zero privacy leaks."""
    if not isinstance(card, dict):
        return [f"Lesson Card must be a YAML mapping, got {type(card).__name__}."]

    errors: list[str] = []

    for req_key in REQUIRED_LESSON_FIELDS:
        if req_key not in card or card[req_key] is None:
            errors.append(f"Missing required field `{req_key}`.")

    lesson_id = card.get("id")
    if lesson_id is not None:
        if not _is_non_empty_str(lesson_id) or not KEBAB_CASE_ID_RE.match(lesson_id.strip()) or len(lesson_id.strip()) > 80:
            errors.append("`id` must be a non-empty kebab-case slug (lowercase letters, digits, hyphens, <= 80 chars).")
        elif expected_id is not None and lesson_id.strip() != expected_id:
            errors.append(f"`id` (`{lesson_id.strip()}`) must match filename stem (`{expected_id}`).")

    languages = card.get("languages")
    if languages is not None:
        if not isinstance(languages, list) or not languages:
            errors.append("`languages` must be a non-empty list of language strings (e.g. `['fortran', 'python']`).")
        else:
            seen_langs: set[str] = set()
            for idx, lang in enumerate(languages):
                if not _is_non_empty_str(lang):
                    errors.append(f"`languages[{idx}]` must be a non-empty string.")
                    continue
                cleaned_lang = lang.strip().lower()
                if cleaned_lang != lang.strip():
                    errors.append(f"`languages[{idx}]` (`{lang}`) should be lowercase (`{cleaned_lang}`).")
                if cleaned_lang in seen_langs:
                    errors.append(f"Duplicate language entry in `languages`: `{cleaned_lang}`.")
                seen_langs.add(cleaned_lang)

    for text_field, min_len in TEXT_MIN_LENGTHS.items():
        if text_field not in card or card[text_field] is None:
            continue
        val = card[text_field]
        if not _is_non_empty_str(val):
            errors.append(f"`{text_field}` must be a non-empty string.")
        elif len(val.strip()) < min_len:
            errors.append(f"`{text_field}` is too short ({len(val.strip())} chars, min {min_len}).")

    if "source_pr" in card and card["source_pr"] is not None:
        if not _is_non_empty_str(card["source_pr"]):
            errors.append("`source_pr` must be a non-empty string when provided (e.g. `'AMO-31'`).")
    elif require_reviewed:
        errors.append("Missing required `source_pr` for Central Brain inclusion.")

    reviewed = card.get("reviewed")
    if "reviewed" in card and reviewed is not None:
        if not isinstance(reviewed, bool):
            errors.append("`reviewed` must be boolean `true` or `false`.")
        elif reviewed is False and not allow_draft:
            errors.append(
                "`reviewed` is `false`. Confirm zero private code/paths with the human engineer and set `reviewed: true` "
                "(or pass `--draft` while drafting locally)."
            )
    elif require_reviewed:
        errors.append("`reviewed: true` is required before adding a Lesson Card to the Central Brain index.")

    errors.extend(find_privacy_leaks(card, project_terms=project_terms))
    return errors


def validate_lesson_file(
    card_path: Path,
    *,
    allow_draft: bool = False,
    require_reviewed: bool = False,
    check_filename_matches_id: bool = False,
    project_terms: Iterable[str] = (),
) -> tuple[dict[str, Any] | None, list[str]]:
    """Load and validate one Lesson Card YAML file."""
    if not card_path.exists():
        raise _template.DependencyOrUsageError(f"Lesson Card file not found: {card_path}")
    if not card_path.is_file():
        raise _template.DependencyOrUsageError(f"Lesson Card path is not a file: {card_path}")

    try:
        raw_text = card_path.read_text(encoding="utf-8-sig")
        data = yaml.safe_load(raw_text)
    except (OSError, yaml.YAMLError) as exc:
        return None, [f"Could not parse YAML in {card_path.name}: {exc}"]

    expected_id = card_path.stem if check_filename_matches_id else None
    errors = validate_lesson_data(
        data,
        expected_id=expected_id,
        allow_draft=allow_draft,
        require_reviewed=require_reviewed,
        project_terms=project_terms,
    )
    return (data if isinstance(data, dict) else None), errors


def _format_index_file_ref(card_path: Path, index_path: Path) -> str:
    resolved_card = card_path.resolve()
    try:
        return resolved_card.relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        try:
            return resolved_card.relative_to(index_path.resolve().parent).as_posix()
        except ValueError:
            return card_path.name


def validate_lessons_directory(
    lessons_dir: Path,
    *,
    allow_draft: bool = False,
    require_reviewed: bool = True,
    project_terms: Iterable[str] = (),
) -> tuple[list[tuple[Path, dict[str, Any]]], list[str]]:
    """Validate all Lesson Card YAML files inside a lessons directory."""
    if not lessons_dir.is_dir():
        raise _template.DependencyOrUsageError(f"Lessons directory not found: {lessons_dir}")

    yaml_files = sorted(
        [*lessons_dir.glob("*.yaml"), *lessons_dir.glob("*.yml")],
        key=lambda p: p.name.lower(),
    )
    if not yaml_files:
        return [], [f"No Lesson Card YAML files found in {lessons_dir}."]

    valid_cards: list[tuple[Path, dict[str, Any]]] = []
    errors: list[str] = []
    seen_ids: set[str] = set()

    for card_path in yaml_files:
        card, card_errors = validate_lesson_file(
            card_path,
            allow_draft=allow_draft,
            require_reviewed=require_reviewed,
            check_filename_matches_id=True,
            project_terms=project_terms,
        )
        if card_errors:
            for err in card_errors:
                errors.append(f"{card_path.name}: {err}")
            continue
        assert card is not None
        cid = str(card["id"]).strip()
        if cid in seen_ids:
            errors.append(f"{card_path.name}: Duplicate Lesson Card id `{cid}`.")
            continue
        seen_ids.add(cid)
        valid_cards.append((card_path, card))

    return valid_cards, errors


def build_lesson_index(
    cards: list[tuple[Path, dict[str, Any]]],
    index_path: Path,
    *,
    version: str = DEFAULT_INDEX_VERSION,
) -> dict[str, Any]:
    """Build deterministic knowledge_base/index.json payload from validated cards."""
    entries = []
    for card_path, card in sorted(cards, key=lambda item: str(item[1]["id"])):
        entries.append(
            {
                "id": str(card["id"]).strip(),
                "topic": str(card["topic"]).strip(),
                "languages": [str(lang).strip().lower() for lang in card["languages"]],
                "file": _format_index_file_ref(card_path, index_path),
                "reviewed": bool(card.get("reviewed", False)),
            }
        )
    return {
        "version": version,
        "lesson_count": len(entries),
        "lessons": entries,
    }


def validate_index_sync(
    cards: list[tuple[Path, dict[str, Any]]],
    index_path: Path,
) -> list[str]:
    """Verify an existing knowledge_base/index.json matches validated Lesson Cards."""
    if not index_path.is_file():
        return [f"Missing lesson index file: {index_path}. Run with `--rebuild-index` to generate it."]
    try:
        actual = json.loads(index_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"Could not parse lesson index {index_path}: {exc}"]

    if not isinstance(actual, dict):
        return [f"Lesson index {index_path} must be a JSON object."]

    expected = build_lesson_index(cards, index_path, version=str(actual.get("version") or DEFAULT_INDEX_VERSION))
    actual_lessons = actual.get("lessons")
    if actual.get("lesson_count") != expected["lesson_count"] or not isinstance(actual_lessons, list):
        return [
            f"Stale `lesson_count` in {index_path} (got {actual.get('lesson_count')}, expected {expected['lesson_count']}). "
            "Run `python tools/check_lesson.py --rebuild-index`."
        ]

    expected_by_id = {entry["id"]: entry for entry in expected["lessons"]}
    actual_by_id: dict[str, Any] = {}
    for idx, entry in enumerate(actual_lessons):
        if not isinstance(entry, dict) or not _is_non_empty_str(entry.get("id")):
            return [f"Invalid entry at lessons[{idx}] in {index_path}."]
        actual_by_id[str(entry["id"])] = entry

    if set(actual_by_id.keys()) != set(expected_by_id.keys()) or actual_by_id != expected_by_id:
        return [f"Lesson index {index_path} is out of sync with Lesson Cards. Run `python tools/check_lesson.py --rebuild-index`."]
    return []


def rebuild_lesson_index(
    lessons_dir: Path,
    index_path: Path,
    *,
    project_terms: Iterable[str] = (),
    legacy_path: Path | None = None,
) -> dict[str, Any]:
    """Validate all Lesson Cards in lessons_dir and write knowledge_base/index.json safely."""
    _template.ensure_not_in_legacy(index_path, legacy_path)
    cards, errors = validate_lessons_directory(
        lessons_dir,
        allow_draft=False,
        require_reviewed=True,
        project_terms=project_terms,
    )
    if errors:
        raise _template.ToolExecutionError(
            f"Lesson validation failed ({len(errors)} issue(s)); index not updated: " + "; ".join(errors),
            data={"errors": errors},
        )

    version = DEFAULT_INDEX_VERSION
    if index_path.is_file():
        try:
            existing = json.loads(index_path.read_text(encoding="utf-8-sig"))
            if isinstance(existing, dict) and _is_non_empty_str(existing.get("version")):
                version = str(existing["version"]).strip()
        except (OSError, json.JSONDecodeError):
            pass

    payload = build_lesson_index(cards, index_path, version=version)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def _configure_lesson_parser(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Lesson Card YAML file(s) or directory to validate (defaults to knowledge_base/lessons).",
    )
    parser.add_argument(
        "--lessons-dir",
        type=Path,
        default=None,
        help="Lessons directory to validate or index (default: knowledge_base/lessons).",
    )
    parser.add_argument(
        "--index-path",
        type=Path,
        default=None,
        help="Path to index.json to verify or rebuild (default: knowledge_base/index.json).",
    )
    parser.add_argument(
        "--rebuild-index",
        action="store_true",
        help="Validate all reviewed Lesson Cards and regenerate knowledge_base/index.json.",
    )
    parser.add_argument(
        "--draft",
        action="store_true",
        help="Allow `reviewed: false` while checking schema and privacy sanitization on a local draft.",
    )
    parser.add_argument(
        "--require-reviewed",
        action="store_true",
        help="Require explicit `reviewed: true` and `source_pr` on every checked Lesson Card.",
    )
    parser.add_argument(
        "--knowledge",
        type=Path,
        default=None,
        help="Optional local knowledge.json whose project, file, and routine names must be stripped.",
    )
    parser.add_argument(
        "--project-term",
        action="append",
        default=[],
        help="Additional project-specific identifier to forbid (repeatable).",
    )
    parser.add_argument(
        "--sanitize-out",
        type=Path,
        default=None,
        help="Write a redacted YAML draft of a single input Lesson Card (blocked inside legacy_path).",
    )


def _lesson_action(
    args: argparse.Namespace,
    config: dict[str, Any],
    legacy_path: Path | None,
) -> tuple[str, dict[str, Any]]:
    if args.draft and args.rebuild_index:
        raise _template.DependencyOrUsageError("Cannot combine `--draft` with `--rebuild-index` (index requires reviewed cards).")

    project_terms = collect_project_terms(
        connector_config=config or None,
        connector_path=args.connector,
        knowledge_path=args.knowledge,
        extra_terms=args.project_term,
        base_dir=REPO_ROOT,
    )

    if args.rebuild_index:
        if args.paths or args.input is not None:
            raise _template.DependencyOrUsageError("Do not pass positional paths with `--rebuild-index`; use `--lessons-dir`.")
        lessons_dir = (args.lessons_dir or (REPO_ROOT / "knowledge_base" / "lessons")).resolve()
        index_path = (args.index_path or (lessons_dir.parent / "index.json")).resolve()
        index_data = rebuild_lesson_index(
            lessons_dir,
            index_path,
            project_terms=project_terms,
            legacy_path=legacy_path,
        )
        return (
            f"Validated {index_data['lesson_count']} Lesson Card(s) and rebuilt {index_path.name}.",
            {
                "lessons_dir": lessons_dir.as_posix(),
                "index_path": index_path.as_posix(),
                "lesson_count": index_data["lesson_count"],
                "ids": [item["id"] for item in index_data["lessons"]],
            },
        )

    targets: list[Path] = list(args.paths)
    if args.input is not None:
        targets.append(args.input)
    if not targets:
        lessons_dir = (args.lessons_dir or (REPO_ROOT / "knowledge_base" / "lessons")).resolve()
        targets = [lessons_dir]
    elif args.lessons_dir is not None:
        raise _template.DependencyOrUsageError("Pass either positional paths or `--lessons-dir`, not both.")

    if args.sanitize_out is not None:
        if len(targets) != 1 or targets[0].is_dir():
            raise _template.DependencyOrUsageError("`--sanitize-out` requires exactly one input Lesson Card file.")
        _template.ensure_not_in_legacy(args.sanitize_out, legacy_path)
        card, parse_errors = validate_lesson_file(
            targets[0],
            allow_draft=True,
            require_reviewed=False,
            check_filename_matches_id=False,
            project_terms=project_terms,
        )
        if card is None:
            raise _template.ToolExecutionError(
                f"Cannot sanitize {targets[0].name}: {'; '.join(parse_errors)}",
                data={"errors": parse_errors},
            )
        cleaned, findings = sanitize_lesson_data(card, project_terms=project_terms)
        out_path = args.sanitize_out
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(yaml.safe_dump(cleaned, sort_keys=False, allow_unicode=True), encoding="utf-8")
        if parse_errors:
            raise _template.ToolExecutionError(
                f"Source card `{targets[0].name}` failed validation ({len(parse_errors)} issue(s)); "
                f"wrote redacted draft to {out_path} for manual cleanup: {'; '.join(parse_errors)}",
                data={
                    "sanitize_out": out_path.as_posix(),
                    "findings": findings,
                    "errors": parse_errors,
                },
            )

    all_errors: list[str] = []
    checked_ids: list[str] = []
    checked_files: list[str] = []

    for target in targets:
        if not target.exists():
            raise _template.DependencyOrUsageError(f"Lesson target not found: {target}")
        if target.is_dir():
            cards, dir_errors = validate_lessons_directory(
                target,
                allow_draft=args.draft,
                require_reviewed=(True if not args.draft else False),
                project_terms=project_terms,
            )
            all_errors.extend(dir_errors)
            for cpath, card in cards:
                checked_files.append(cpath.as_posix())
                checked_ids.append(str(card["id"]).strip())
            if not dir_errors and not args.draft:
                idx_path = (args.index_path or (target.parent / "index.json")).resolve()
                if idx_path.exists() or args.index_path is not None:
                    all_errors.extend(validate_index_sync(cards, idx_path))
        else:
            in_lessons_dir = target.resolve().parent.name == "lessons"
            card, file_errors = validate_lesson_file(
                target,
                allow_draft=args.draft,
                require_reviewed=args.require_reviewed,
                check_filename_matches_id=in_lessons_dir,
                project_terms=project_terms,
            )
            checked_files.append(target.as_posix())
            if file_errors:
                for err in file_errors:
                    all_errors.append(f"{target.name}: {err}")
            elif card is not None:
                checked_ids.append(str(card["id"]).strip())

    if all_errors:
        raise _template.ToolExecutionError(
            f"Lesson privacy/schema validation failed ({len(all_errors)} issue(s)): " + "; ".join(all_errors),
            data={"checked_files": checked_files, "errors": all_errors},
        )

    return (
        f"Lesson Card check passed ({len(checked_files)} file(s), zero private paths or secrets detected).",
        {
            "checked_files": checked_files,
            "lesson_count": len(checked_files),
            "ids": checked_ids,
        },
    )


def main(argv: list[str] | None = None) -> int:
    """Run check_lesson CLI using the standard AMOHC tool contract."""
    return _template.execute_tool(
        argv,
        tool_name="check_lesson.py",
        description="Validate and sanitize AMOHC Lesson Cards against schema rules and private data leaks.",
        required_dependencies=("yaml",),
        action=_lesson_action,
        base_dir=REPO_ROOT,
        require_connector=False,
        configure_parser=_configure_lesson_parser,
    )


if __name__ == "__main__":
    sys.exit(main())
