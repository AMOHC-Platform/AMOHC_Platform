"""Validator for per-codebase AMOHC Knowledge Base files (knowledge.json)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_positive_int(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and value >= 1


def _validate_io_list(items: Any, field_label: str, prefix: str, errors: list[str]) -> None:
    if not isinstance(items, list):
        errors.append(f"{prefix}: `{field_label}` must be a list.")
        return
    for idx, item in enumerate(items):
        if isinstance(item, str):
            if not item.strip():
                errors.append(f"{prefix}: `{field_label}[{idx}]` must not be empty.")
        elif isinstance(item, dict):
            if not _is_non_empty_str(item.get("name")):
                errors.append(f"{prefix}: `{field_label}[{idx}].name` must be a non-empty string.")
            if not _is_non_empty_str(item.get("type")):
                errors.append(f"{prefix}: `{field_label}[{idx}].type` must be a non-empty string.")
        else:
            errors.append(f"{prefix}: `{field_label}[{idx}]` must be a string or object.")


def _validate_open_questions(questions: Any, prefix: str, errors: list[str]) -> None:
    if not isinstance(questions, list):
        errors.append(f"{prefix}: `open_questions` must be a list.")
        return
    for idx, entry in enumerate(questions):
        if isinstance(entry, str):
            if entry.strip():
                errors.append(
                    f"{prefix}: `open_questions[{idx}]` is unanswered ('{entry.strip()}'). "
                    "Resolve with the engineer before porting."
                )
        elif isinstance(entry, dict):
            if entry.get("answered") is not True or not _is_non_empty_str(entry.get("answer")):
                q_text = entry.get("question", f"item {idx}")
                errors.append(
                    f"{prefix}: `open_questions[{idx}]` ('{q_text}') must have "
                    "`answered: true` and a non-empty `answer`."
                )
        else:
            errors.append(f"{prefix}: `open_questions[{idx}]` must be a string or object.")


def validate_knowledge(knowledge_path: Path) -> list[str]:
    """Validate a knowledge.json file and return plain-English errors."""
    if not knowledge_path.exists():
        return [f"Knowledge file not found: {knowledge_path}"]
    if not knowledge_path.is_file():
        return [f"Knowledge path is not a file: {knowledge_path}"]

    try:
        data = json.loads(knowledge_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"Could not parse JSON in {knowledge_path}: {exc}"]

    if not isinstance(data, dict):
        return [f"Knowledge file must contain a JSON object, got {type(data).__name__}."]

    errors: list[str] = []
    if not _is_non_empty_str(data.get("project")):
        errors.append("`project` must be a non-empty string.")
    if not _is_non_empty_str(data.get("legacy_language")):
        errors.append("`legacy_language` must be a non-empty string.")

    routines = data.get("routines")
    if not isinstance(routines, list) or not routines:
        errors.append("`routines` must be a non-empty list of routine knowledge records.")
        return errors

    for idx, routine in enumerate(routines):
        if not isinstance(routine, dict):
            errors.append(f"routines[{idx}] must be a JSON object.")
            continue

        rid = routine.get("routine_id")
        prefix = f"Routine `{rid}`" if _is_non_empty_str(rid) else f"routines[{idx}]"

        for req_key in ("routine_id", "file", "purpose"):
            if not _is_non_empty_str(routine.get(req_key)):
                errors.append(f"{prefix}: `{req_key}` must be a non-empty string.")

        line_start = routine.get("line_start")
        line_end = routine.get("line_end")
        if not _is_positive_int(line_start):
            errors.append(f"{prefix}: `line_start` must be an integer >= 1.")
        if not _is_positive_int(line_end):
            errors.append(f"{prefix}: `line_end` must be an integer >= 1.")
        if _is_positive_int(line_start) and _is_positive_int(line_end) and line_end < line_start:
            errors.append(f"{prefix}: `line_end` ({line_end}) must be >= `line_start` ({line_start}).")

        _validate_io_list(routine.get("inputs"), "inputs", prefix, errors)
        _validate_io_list(routine.get("outputs"), "outputs", prefix, errors)

        for list_key in ("equations", "risks"):
            if not isinstance(routine.get(list_key), list):
                errors.append(f"{prefix}: `{list_key}` must be a list.")

        _validate_open_questions(routine.get("open_questions"), prefix, errors)

        if routine.get("human_confirmed") is not True:
            errors.append(
                f"{prefix}: `human_confirmed` must be `true` after engineer review."
            )

    return errors


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("Usage: python tools/check_knowledge.py <path/to/knowledge.json>")
        return 1

    knowledge_path = Path(args[0])
    errors = validate_knowledge(knowledge_path)

    if not errors:
        data = json.loads(knowledge_path.read_text(encoding="utf-8-sig"))
        print(
            f"PASS: Knowledge Base is valid "
            f"({data['project']}: {len(data['routines'])} routine(s) confirmed)."
        )
        return 0

    print(f"FAIL: Knowledge validation failed for {knowledge_path} ({len(errors)} issue(s)):")
    for idx, err in enumerate(errors, start=1):
        print(f"  {idx}. {err}")

    if "_template" in knowledge_path.parts:
        print(
            "\nTip: You checked the blank starter template. Copy it to "
            "`work/<project>/knowledge/knowledge.json` and fill in your extracted routine details."
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
