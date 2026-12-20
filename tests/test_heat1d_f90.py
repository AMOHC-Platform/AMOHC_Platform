"""Unit and verification tests for the heat1d_f90 Fortran 90 benchmark."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from examples.heat1d_f90.modern.heat1d import compute_l2_norm, step_heat  # noqa: E402
from tools.verify import _compare_outputs  # noqa: E402


def test_f90_port_step_heat_and_norm() -> None:
    """Ported step_heat and compute_l2_norm preserve Dirichlet endpoints and L2 norm."""
    u = np.array([0.0, 1.0, 2.0, 1.0, 0.0], dtype=np.float64)
    u_next = step_heat(u, 0.25)
    assert u_next[0] == 0.0 and u_next[-1] == 0.0
    assert np.allclose(u_next, [0.0, 1.0, 1.5, 1.0, 0.0])
    assert np.isclose(compute_l2_norm(u), np.sqrt(6.0))


def test_f90_modern_matches_golden_output_and_planted_bug_fails() -> None:
    """Clean Python port passes against Fortran golden output; planted bug must FAIL."""
    golden = (REPO_ROOT / "examples" / "heat1d_f90" / "tests" / "golden_output.txt").read_text(
        encoding="utf-8"
    )
    clean_run = subprocess.run(
        [sys.executable, str(REPO_ROOT / "examples" / "heat1d_f90" / "modern" / "heat1d.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    passed, msg, _ = _compare_outputs(golden, clean_run.stdout, atol=1.0e-6, rtol=1.0e-6)
    assert passed, msg

    bug_run = subprocess.run(
        [sys.executable, str(REPO_ROOT / "examples" / "heat1d_f90" / "tests" / "planted_bug_heat1d.py")],
        capture_output=True,
        text=True,
        check=True,
    )
    bug_passed, bug_msg, _ = _compare_outputs(golden, bug_run.stdout, atol=1.0e-6, rtol=1.0e-6)
    assert not bug_passed, f"Expected planted bug to fail, got: {bug_msg}"
