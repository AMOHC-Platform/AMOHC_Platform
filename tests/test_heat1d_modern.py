"""Unit tests for the standalone modern heat1d_c Python modules."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
MODERN_DIR = REPO_ROOT / "examples" / "heat1d_c" / "modern"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(MODERN_DIR) not in sys.path:
    sys.path.insert(0, str(MODERN_DIR))

from compute_l2_norm import compute_l2_norm  # noqa: E402
from step_heat import step_heat  # noqa: E402
from tools.verify import extract_numbers  # noqa: E402


def test_step_heat_preserves_dirichlet_boundaries_and_stencil() -> None:
    """step_heat must fix endpoints at 0.0 and apply explicit Euler stencil to interior."""
    u = [10.0, 1.0, 2.0, 1.0, 10.0]
    u_next = step_heat(u, 0.25)
    assert u_next[0] == 0.0
    assert u_next[-1] == 0.0
    assert np.allclose(u_next[1:-1], [3.5, 1.5, 3.5])


def test_compute_l2_norm_matches_euclidean_norm() -> None:
    """compute_l2_norm must match sqrt(sum(u^2)) for both lists and NumPy arrays."""
    assert np.isclose(compute_l2_norm([3.0, 4.0]), 5.0)
    assert np.isclose(compute_l2_norm(np.array([0.0, 3.0, 4.0], dtype=np.float64)), 5.0)


def test_modern_heat1d_standalone_matches_golden_output() -> None:
    """Standalone Python solver must match examples/heat1d_c/tests/golden_output.txt."""
    golden_path = REPO_ROOT / "examples" / "heat1d_c" / "tests" / "golden_output.txt"
    expected_nums = extract_numbers(golden_path.read_text(encoding="utf-8"))

    run_script = MODERN_DIR / "run_heat1d.py"
    actual = subprocess.check_output([sys.executable, str(run_script)], text=True)
    actual_nums = extract_numbers(actual)

    assert len(actual_nums) == len(expected_nums)
    assert np.allclose(actual_nums, expected_nums, atol=1.0e-6, rtol=1.0e-6)
