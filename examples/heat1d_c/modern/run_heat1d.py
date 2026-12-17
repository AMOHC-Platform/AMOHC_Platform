"""Standalone Python port of the 1D heat diffusion solver (AMO-15)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

MODERN_DIR = Path(__file__).resolve().parent
if str(MODERN_DIR) not in sys.path:
    sys.path.insert(0, str(MODERN_DIR))

from compute_l2_norm import compute_l2_norm  # noqa: E402
from step_heat import step_heat  # noqa: E402

GRID_POINTS = 501
TIME_STEPS = 5000
DIFFUSION_R = 0.25
REPORT_EVERY = 1000
PI_VAL = 3.14159265358979323846


def main() -> None:
    """Initialize the grid, run all time steps, and print periodic norms."""
    u = [math.sin(PI_VAL * (i / (GRID_POINTS - 1))) for i in range(GRID_POINTS)]
    u[0] = 0.0
    u[-1] = 0.0

    mid_idx = GRID_POINTS // 2
    print(f"step=0 l2_norm={compute_l2_norm(u):.12f} mid={u[mid_idx]:.12f}")

    for step in range(1, TIME_STEPS + 1):
        u = step_heat(u, DIFFUSION_R)
        if step % REPORT_EVERY == 0:
            print(f"step={step} l2_norm={compute_l2_norm(u):.12f} mid={u[mid_idx]:.12f}")


if __name__ == "__main__":
    main()
