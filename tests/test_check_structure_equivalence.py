"""Unit tests for tools/check_structure_equivalence.py."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.check_structure_equivalence import compare_structure_directories, main  # noqa: E402


def _write_tree(base: Path, files: dict[str, str]) -> Path:
    for rel_path, content in files.items():
        target = base / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return base


def test_structure_only_reorganization_passes(tmp_path: Path) -> None:
    """Reorganizing modules into subfolders with updated imports/docstrings must PASS."""
    before = _write_tree(
        tmp_path / "before",
        {
            "kernel.py": (
                '"""Old flat file."""\n'
                "ALPHA = 0.25\n"
                "def advance(x: float) -> float:\n"
                '    """Advance state."""\n'
                "    return x + ALPHA\n"
            ),
            "driver.py": (
                "from kernel import advance\n"
                "def run() -> float:\n"
                "    return advance(1.0)\n"
            ),
        },
    )
    after = _write_tree(
        tmp_path / "after",
        {
            "__init__.py": '"""Package root."""\n',
            "core/__init__.py": "",
            "core/kernel.py": (
                '"""Mirrored legacy path location."""\n'
                "ALPHA = 0.25\n\n"
                "def advance(x: float) -> float:\n"
                '    """Mirrored location docstring."""\n'
                "    return x + ALPHA\n"
            ),
            "app/driver.py": (
                "from core.kernel import advance\n\n"
                "def run() -> float:\n"
                "    return advance(1.0)\n"
            ),
        },
    )

    ok, errors, _ = compare_structure_directories(before, after)
    assert ok is True
    assert errors == []
    assert main(["--before", str(before), "--after", str(after)]) == 0


def test_modified_function_body_fails(tmp_path: Path) -> None:
    """Altering math inside a function must FAIL equivalence check."""
    before = _write_tree(tmp_path / "before", {"solver.py": "def calc(a, b):\n    return a + b\n"})
    after = _write_tree(tmp_path / "after", {"solver.py": "def calc(a, b):\n    return a - b\n"})

    ok, errors, _ = compare_structure_directories(before, after)
    assert ok is False
    assert any("Logic/body AST changed for function 'calc'" in err for err in errors)
    assert main(["--before", str(before), "--after", str(after)]) == 1


def test_changed_signature_fails(tmp_path: Path) -> None:
    """Changing a function parameter signature must FAIL."""
    before = _write_tree(tmp_path / "before", {"solver.py": "def step(u, r):\n    return u * r\n"})
    after = _write_tree(tmp_path / "after", {"solver.py": "def step(u, r, extra=1.0):\n    return u * r\n"})

    ok, errors, _ = compare_structure_directories(before, after)
    assert ok is False
    assert any("Signature changed for function 'step'" in err for err in errors)


def test_modified_constant_fails(tmp_path: Path) -> None:
    """Changing a module-level constant must FAIL."""
    before = _write_tree(tmp_path / "before", {"consts.py": "RATE = 0.25\ndef get_rate():\n    return RATE\n"})
    after = _write_tree(tmp_path / "after", {"consts.py": "RATE = 0.50\ndef get_rate():\n    return RATE\n"})

    ok, errors, _ = compare_structure_directories(before, after)
    assert ok is False
    assert any("Modified constant: 'RATE'" in err for err in errors)


def test_added_or_removed_function_fails(tmp_path: Path) -> None:
    """Dropping or sneaking in an extra function must FAIL."""
    before = _write_tree(tmp_path / "before", {"mod.py": "def a():\n    return 1\n"})
    after = _write_tree(tmp_path / "after", {"mod.py": "def a():\n    return 1\ndef extra():\n    return 2\n"})

    ok, errors, _ = compare_structure_directories(before, after)
    assert ok is False
    assert any("Added unexpected function: 'extra'" in err for err in errors)

    removed_after = _write_tree(tmp_path / "removed", {"mod.py": "# empty\n"})
    ok2, errors2, _ = compare_structure_directories(before, removed_after)
    assert ok2 is False
    assert any("Removed function: 'a'" in err for err in errors2)


def test_empty_directory_or_syntax_error_fails(tmp_path: Path) -> None:
    """Empty target trees and syntax errors must strictly FAIL instead of passing."""
    valid = _write_tree(tmp_path / "valid", {"a.py": "def ok():\n    return 1\n"})
    empty = tmp_path / "empty"
    empty.mkdir()
    broken = _write_tree(tmp_path / "broken", {"a.py": "def broken(:\n"})

    assert main(["--before", str(valid), "--after", str(empty)]) == 1
    assert main(["--before", str(valid), "--after", str(broken)]) == 1
