"""Unit tests for tools/map_deps.py."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.map_deps import main, map_dependencies, render_markdown  # noqa: E402


def test_fortran90_modules_calls_and_bottom_up_order(tmp_path: Path) -> None:
    """Fortran 90 modules, subroutines, functions, uses, calls, and port order should be mapped."""
    (tmp_path / "mod_math.f90").write_text(
        "\n".join(
            [
                "module mod_math",
                "  implicit none",
                "contains",
                "  pure real(8) function square_val(x) result(res)",
                "    real(8), intent(in) :: x",
                "    res = x * x",
                "  end function square_val",
                "",
                "  subroutine scale_vec(v, n)",
                "    integer, intent(in) :: n",
                "    real(8), intent(inout) :: v(n)",
                "  end subroutine scale_vec",
                "end module mod_math",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (tmp_path / "solver.f90").write_text(
        "\n".join(
            [
                "program main_solver",
                "  use mod_math",
                "  implicit none",
                "  real(8) :: arr(4)",
                "  call scale_vec(arr, 4)",
                "end program main_solver",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    graph = map_dependencies(tmp_path)
    assert graph["summary"]["file_count"] == 2
    assert graph["summary"]["routine_count"] == 4  # mod_math, square_val, scale_vec, main_solver

    by_id = {f"{r['file']}::{r['name']}": r for f in graph["files"] for r in f["routines"]}
    assert by_id["mod_math.f90::square_val"]["line_start"] == 4
    assert by_id["mod_math.f90::square_val"]["line_end"] == 7
    assert by_id["mod_math.f90::scale_vec"]["line_start"] == 9
    assert by_id["mod_math.f90::scale_vec"]["line_end"] == 12
    assert by_id["solver.f90::main_solver"]["uses"] == ["mod_math"]
    assert by_id["solver.f90::main_solver"]["calls"] == ["scale_vec"]

    assert {"from": "solver.f90", "to": "mod_math.f90", "type": "use"} in graph["file_edges"]
    assert "mod_math.f90::scale_vec" in graph["leaf_routines"]
    assert graph["port_order"].index("mod_math.f90::scale_vec") < graph["port_order"].index(
        "solver.f90::main_solver"
    )


def test_fortran77_fixed_form_ignores_c_star_comments(tmp_path: Path) -> None:
    """Fixed-form .f comments starting with C or * must not create false call edges."""
    (tmp_path / "legacy.f").write_text(
        "\n".join(
            [
                "C     CALL FAKE_COMMENTED_SUB()",
                "*     USE FAKE_MOD",
                "      SUBROUTINE INIT_GRID(N)",
                "      INTEGER N",
                "      RETURN",
                "      END",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    graph = map_dependencies(tmp_path)
    routines = graph["files"][0]["routines"]
    assert len(routines) == 1
    assert routines[0]["name"] == "init_grid"
    assert routines[0]["line_start"] == 3
    assert routines[0]["line_end"] == 6
    assert routines[0]["calls"] == []
    assert routines[0]["uses"] == []


def test_c_multifile_includes_calls_and_line_ranges(tmp_path: Path) -> None:
    """C headers and source files should map #include edges, function line ranges, and calls."""
    (tmp_path / "math_ops.h").write_text("double add_one(double x);\n", encoding="utf-8")
    (tmp_path / "math_ops.c").write_text(
        "\n".join(
            [
                '#include "math_ops.h"',
                "/* call ignored_in_comment(); */",
                "double add_one(double x) {",
                "    return x + 1.0;",
                "}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "app.c").write_text(
        "\n".join(
            [
                '#include "math_ops.h"',
                "int main(void)",
                "{",
                "    double y = add_one(2.0);",
                "    if (y > 0.0) { return 0; }",
                "    return 1;",
                "}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    graph = map_dependencies(tmp_path)
    by_id = {f"{r['file']}::{r['name']}": r for f in graph["files"] for r in f["routines"]}
    assert by_id["math_ops.c::add_one"]["line_start"] == 3
    assert by_id["math_ops.c::add_one"]["line_end"] == 5
    assert by_id["app.c::main"]["line_start"] == 2
    assert by_id["app.c::main"]["line_end"] == 7
    assert by_id["app.c::main"]["calls"] == ["add_one"]
    assert {"from": "app.c", "to": "math_ops.h", "type": "include"} in graph["file_edges"]
    assert graph["port_order"].index("math_ops.c::add_one") < graph["port_order"].index("app.c::main")


def test_heat1d_c_example_and_cli_outputs(tmp_path: Path, capsys) -> None:
    """Running map_deps on heat1d_c should map step_heat, compute_l2_norm, and main cleanly."""
    legacy_dir = REPO_ROOT / "examples" / "heat1d_c" / "legacy"
    json_out = tmp_path / "dep_graph.json"
    md_out = tmp_path / "dep_summary.md"

    exit_code = main([str(legacy_dir), "--json-out", str(json_out), "--md-out", str(md_out)])
    assert exit_code == 0

    captured = capsys.readouterr()
    assert "step_heat" in captured.out
    assert "compute_l2_norm" in captured.out
    assert "```mermaid" in captured.out

    data = json.loads(json_out.read_text(encoding="utf-8"))
    routine_names = {r["name"] for r in data["files"][0]["routines"]}
    assert {"step_heat", "compute_l2_norm", "main"}.issubset(routine_names)
    assert md_out.is_file()
    assert render_markdown(data) == md_out.read_text(encoding="utf-8")


def test_missing_or_empty_target_fails(tmp_path: Path) -> None:
    """Missing paths or directories without supported code must exit with code 1."""
    assert main([str(tmp_path / "missing_dir")]) == 1
    assert main([str(tmp_path)]) == 1
    with pytest.raises(FileNotFoundError):
        map_dependencies(tmp_path / "missing_dir")
