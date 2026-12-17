"""Runnable verification harness for the ported step_heat routine (AMO-7)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

MODERN_DIR = Path(__file__).resolve().parent
if str(MODERN_DIR) not in sys.path:
    sys.path.insert(0, str(MODERN_DIR))

from step_heat import step_heat  # noqa: E402

GRID_POINTS = 501
TIME_STEPS = 5000
DIFFUSION_R = 0.25
REPORT_EVERY = 1000
PI_VAL = 3.14159265358979323846


def _l2_norm(u: list[float]) -> float:
    """Compute Euclidean (L2) norm in the test harness (full port deferred to AMO-15)."""
    return math.sqrt(sum(val * val for val in u))


def main() -> None:
    u = [math.sin(PI_VAL * (i / (GRID_POINTS - 1))) for i in range(GRID_POINTS)]
    u[0] = 0.0
    u[-1] = 0.0

    mid_idx = GRID_POINTS // 2
    print(f"step=0 l2_norm={_l2_norm(u):.12f} mid={u[mid_idx]:.12f}")

    for step in range(1, TIME_STEPS + 1):
        u = step_heat(u, DIFFUSION_R)
        if step % REPORT_EVERY == 0:
            print(f"step={step} l2_norm={_l2_norm(u):.12f} mid={u[mid_idx]:.12f}")


if __name__ == "__main__":
    main()
