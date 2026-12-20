"""Unit tests for tools/check_knowledge.py and knowledge_base/lessons."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.check_knowledge import main, validate_knowledge  # noqa: E402


def _write_knowledge(tmp_path: Path, overrides: dict | None = None) -> Path:
    data = {
        "project": "heat1d_c",
        "legacy_language": "c",
        "routines": [
            {
                "routine_id": "heat1d.c::step_heat",
                "file": "examples/heat1d_c/legacy/heat1d.c",
                "line_start": 27,
                "line_end": 33,
                "purpose": "Advance 1D temperature grid by one explicit Euler step.",
                "inputs": [
                    {"name": "u", "type": "const double *", "shape": "(n,)", "units": "K"},
                    {"name": "n", "type": "int", "shape": "scalar", "units": "count"},
                    {"name": "r", "type": "double", "shape": "scalar", "units": "dimensionless"},
                ],
                "outputs": [
                    {"name": "u_next", "type": "double *", "shape": "(n,)", "units": "K"},
                ],
                "equations": ["u_next[i] = u[i] + r * (u[i-1] - 2*u[i] + u[i+1])"],
                "risks": ["Requires r <= 0.5 for explicit stability."],
                "open_questions": [
                    {
                        "question": "Are endpoints fixed at 0.0?",
                        "answer": "Yes, Dirichlet BCs u_next[0] = u_next[n-1] = 0.0.",
                        "answered": True,
                    }
                ],
                "human_confirmed": True,
            }
        ],
    }
    if overrides:
        data["routines"][0].update(overrides)

    path = tmp_path / "knowledge.json"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def test_valid_knowledge_passes(tmp_path: Path) -> None:
    """A confirmed knowledge.json with line citations and answered questions passes."""
    path = _write_knowledge(tmp_path)
    assert validate_knowledge(path) == []
    assert main([str(path)]) == 0


def test_missing_or_invalid_line_citations_fail(tmp_path: Path) -> None:
    """Missing line_start or inverted line_end < line_start must fail."""
    path = _write_knowledge(tmp_path, overrides={"line_start": 40, "line_end": 30})
    errors = validate_knowledge(path)
    assert any("line_end" in err for err in errors)
    assert main([str(path)]) == 1


def test_unanswered_open_questions_fail(tmp_path: Path) -> None:
    """Plain-string or unanswered open_questions must block validation."""
    path1 = _write_knowledge(tmp_path, overrides={"open_questions": ["What are the units?"]})
    assert any("open_questions[0]" in err for err in validate_knowledge(path1))

    path2 = _write_knowledge(
        tmp_path,
        overrides={"open_questions": [{"question": "Units?", "answer": "", "answered": False}]},
    )
    assert any("open_questions[0]" in err for err in validate_knowledge(path2))


def test_unconfirmed_routine_fails(tmp_path: Path) -> None:
    """human_confirmed must be exact boolean true."""
    path = _write_knowledge(tmp_path, overrides={"human_confirmed": False})
    errors = validate_knowledge(path)
    assert any("human_confirmed" in err for err in errors)


def test_template_knowledge_shows_tip(capsys) -> None:
    """Checking the blank template fails with helpful copy guidance."""
    template = REPO_ROOT / "connectors" / "_template" / "knowledge.json"
    assert main([str(template)]) == 1
    out = capsys.readouterr().out
    assert "FAIL:" in out
    assert "Tip: You checked the blank starter template." in out
    assert (REPO_ROOT / "connectors" / "_template" / "knowledge_template.md").is_file()


def test_valid_knowledge_with_utf8_bom_passes(tmp_path: Path) -> None:
    """JSON written with a UTF-8 BOM (e.g. Windows PowerShell Set-Content) must parse cleanly."""
    path = _write_knowledge(tmp_path)
    raw = path.read_text(encoding="utf-8")
    path.write_text(raw, encoding="utf-8-sig")
    assert validate_knowledge(path) == []
    assert main([str(path)]) == 0


def test_seeded_lesson_cards_and_index_are_sanitized_and_valid() -> None:
    """All starter Lesson Cards in knowledge_base/ must be valid, reviewed, and free of local paths."""
    index_path = REPO_ROOT / "knowledge_base" / "index.json"
    assert index_path.is_file()
    index = json.loads(index_path.read_text(encoding="utf-8"))
    assert index["lesson_count"] == len(index["lessons"]) >= 3

    required_keys = {"id", "languages", "topic", "symptom", "root_cause", "rule", "regression_check", "source_pr", "reviewed"}
    for entry in index["lessons"]:
        card_path = REPO_ROOT / entry["file"]
        assert card_path.is_file(), f"Missing lesson card: {entry['file']}"
        raw = card_path.read_text(encoding="utf-8")
        assert "C:\\" not in raw and "/Users/" not in raw and "/home/" not in raw
        card = yaml.safe_load(raw)
        assert required_keys.issubset(card.keys())
        assert card["id"] == entry["id"]
        assert card["reviewed"] is True
        assert isinstance(card["languages"], list) and len(card["languages"]) >= 1
