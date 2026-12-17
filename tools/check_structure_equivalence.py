"""AST-based guard checking that structure-only refactoring preserves functions, classes, and constants."""

from __future__ import annotations

import argparse
import ast
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

IGNORED_DIRS = frozenset({"__pycache__", ".git", ".venv", ".pytest_cache"})


@dataclass(frozen=True)
class FunctionFingerprint:
    """Normalized structural fingerprint for one Python function or method."""

    qualname: str
    signature_dump: str
    body_dump: str


@dataclass(frozen=True)
class ClassFingerprint:
    """Normalized structural fingerprint for one Python class header and attributes."""

    name: str
    class_dump: str


@dataclass(frozen=True)
class TreeSnapshot:
    """Collected AST fingerprints across all Python files in a directory."""

    file_count: int
    functions: Counter[FunctionFingerprint]
    classes: Counter[ClassFingerprint]
    constants: Counter[tuple[str, str]]


def _iter_python_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*.py")):
        if any(part in IGNORED_DIRS for part in path.relative_to(root).parts):
            continue
        if path.is_file():
            files.append(path)
    return files


def _strip_leading_docstring(body: list[ast.stmt]) -> list[ast.stmt]:
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        return body[1:]
    return body


def _is_literal_constant(node: ast.AST | None) -> bool:
    if node is None:
        return False
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return _is_literal_constant(node.operand)
    if isinstance(node, (ast.Tuple, ast.List)):
        return all(_is_literal_constant(elt) for elt in node.elts)
    return False


def _dump_list(nodes: list[ast.AST]) -> str:
    return "[" + ", ".join(ast.dump(node, include_attributes=False) for node in nodes) + "]"


def _extract_function(node: ast.FunctionDef | ast.AsyncFunctionDef, qualname: str) -> FunctionFingerprint:
    sig_dump = "|".join(
        (
            "async" if isinstance(node, ast.AsyncFunctionDef) else "sync",
            ast.dump(node.args, include_attributes=False),
            ast.dump(node.returns, include_attributes=False) if node.returns is not None else "None",
        )
    )
    body_dump = "|".join(
        (
            _dump_list(list(node.decorator_list)),
            _dump_list(list(_strip_leading_docstring(node.body))),
        )
    )
    return FunctionFingerprint(qualname=qualname, signature_dump=sig_dump, body_dump=body_dump)


def _extract_class(node: ast.ClassDef, functions: Counter[FunctionFingerprint]) -> ClassFingerprint:
    non_method_body: list[ast.stmt] = []
    for stmt in _strip_leading_docstring(node.body):
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions[_extract_function(stmt, f"{node.name}.{stmt.name}")] += 1
        else:
            non_method_body.append(stmt)

    class_dump = "|".join(
        (
            _dump_list(list(node.decorator_list)),
            _dump_list(list(node.bases)),
            _dump_list(list(node.keywords)),
            _dump_list(list(non_method_body)),
        )
    )
    return ClassFingerprint(name=node.name, class_dump=class_dump)


def _collect_constant(stmt: ast.stmt, constants: Counter[tuple[str, str]]) -> None:
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
        if _is_literal_constant(stmt.value):
            constants[(stmt.targets[0].id, ast.dump(stmt.value, include_attributes=False))] += 1
    elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
        if _is_literal_constant(stmt.value):
            val_dump = ast.dump(stmt.value, include_attributes=False)
            ann_dump = ast.dump(stmt.annotation, include_attributes=False)
            constants[(stmt.target.id, f"{ann_dump}={val_dump}")] += 1


def collect_snapshot(root: Path) -> TreeSnapshot:
    """Parse all Python files under ``root`` and extract normalized AST fingerprints."""
    if not root.exists():
        raise FileNotFoundError(f"Directory not found: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Expected a directory, got file: {root}")

    py_files = _iter_python_files(root)
    if not py_files:
        raise ValueError(f"No Python (.py) files found in {root}")

    functions: Counter[FunctionFingerprint] = Counter()
    classes: Counter[ClassFingerprint] = Counter()
    constants: Counter[tuple[str, str]] = Counter()

    for py_file in py_files:
        source = py_file.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=str(py_file))
        except SyntaxError as exc:
            raise ValueError(f"Syntax error in {py_file}: {exc}") from exc

        for stmt in tree.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions[_extract_function(stmt, stmt.name)] += 1
            elif isinstance(stmt, ast.ClassDef):
                classes[_extract_class(stmt, functions)] += 1
            else:
                _collect_constant(stmt, constants)

    return TreeSnapshot(
        file_count=len(py_files),
        functions=functions,
        classes=classes,
        constants=constants,
    )


def _diff_functions(
    before: Counter[FunctionFingerprint],
    after: Counter[FunctionFingerprint],
    errors: list[str],
) -> None:
    missing = list((before - after).elements())
    added = list((after - before).elements())

    remaining_added = list(added)
    for old_fn in missing:
        same_name_idx = next(
            (idx for idx, new_fn in enumerate(remaining_added) if new_fn.qualname == old_fn.qualname),
            None,
        )
        if same_name_idx is None:
            errors.append(f"Removed function: '{old_fn.qualname}'")
            continue

        new_fn = remaining_added.pop(same_name_idx)
        if old_fn.signature_dump != new_fn.signature_dump:
            errors.append(f"Signature changed for function '{old_fn.qualname}'")
        elif old_fn.body_dump != new_fn.body_dump:
            errors.append(f"Logic/body AST changed for function '{old_fn.qualname}'")

    for extra_fn in remaining_added:
        errors.append(f"Added unexpected function: '{extra_fn.qualname}'")


def _diff_named_items(
    label: str,
    before: Counter[tuple[str, str]],
    after: Counter[tuple[str, str]],
    errors: list[str],
) -> None:
    missing = list((before - after).elements())
    added = list((after - before).elements())
    remaining_added = list(added)

    for name, old_dump in missing:
        match_idx = next((idx for idx, item in enumerate(remaining_added) if item[0] == name), None)
        if match_idx is None:
            errors.append(f"Removed {label}: '{name}'")
        else:
            remaining_added.pop(match_idx)
            errors.append(f"Modified {label}: '{name}'")

    for extra_name, _ in remaining_added:
        errors.append(f"Added unexpected {label}: '{extra_name}'")


def compare_structure_directories(before_dir: Path, after_dir: Path) -> tuple[bool, list[str], TreeSnapshot | None]:
    """Verify ``after_dir`` matches ``before_dir`` structurally without logic/math changes."""
    try:
        before_snap = collect_snapshot(before_dir)
        after_snap = collect_snapshot(after_dir)
    except (OSError, ValueError) as exc:
        return False, [str(exc)], None

    errors: list[str] = []
    _diff_functions(before_snap.functions, after_snap.functions, errors)

    before_classes = Counter({(c.name, c.class_dump): count for c, count in before_snap.classes.items()})
    after_classes = Counter({(c.name, c.class_dump): count for c, count in after_snap.classes.items()})
    _diff_named_items("class", before_classes, after_classes, errors)
    _diff_named_items("constant", before_snap.constants, after_snap.constants, errors)

    return not errors, errors, after_snap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify structure-only refactoring preserved Python function signatures, bodies, classes, and constants."
    )
    parser.add_argument("--before", type=Path, required=True, help="Snapshot directory before restructuring.")
    parser.add_argument("--after", type=Path, required=True, help="Restructured directory to verify.")
    args = parser.parse_args(argv)

    ok, errors, snap = compare_structure_directories(args.before, args.after)
    if not ok or snap is None:
        print("FAIL: Structure equivalence check failed:")
        for err in errors:
            print(f"  - {err}")
        return 1

    fn_count = sum(snap.functions.values())
    cls_count = sum(snap.classes.values())
    const_count = sum(snap.constants.values())
    print(
        f"PASS: Structure equivalence verified "
        f"({snap.file_count} files, {fn_count} functions, {cls_count} classes, {const_count} constants unchanged)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
