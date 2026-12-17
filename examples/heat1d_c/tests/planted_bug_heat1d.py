"""Planted-bug harness for AMO-7: intentionally halves diffusion coefficient to verify FAIL."""

from __future__ import annotations

import math

GRID_POINTS = 501
TIME_STEPS = 5000
DIFFUSION_R = 0.25
REPORT_EVERY = 1000
PI_VAL = 3.14159265358979323846


def step_heat_buggy(u: list[float], r: float) -> list[float]:
    """Intentional math bug: multiplies update by 0.5 * r instead of r."""
    n = len(u)
    if n < 2:
        return [0.0] * n

    u_next = [0.0] * n
    for i in range(1, n - 1):
        # Planted bug: wrong coefficient (0.5 * r) breaks physics accuracy.
        u_next[i] = u[i] + 0.5 * r * (u[i - 1] - 2.0 * u[i] + u[i + 1])
    return u_next


def _l2_norm(u: list[float]) -> float:
    return math.sqrt(sum(val * val for val in u))


def main() -> None:
    u = [math.sin(PI_VAL * (i / (GRID_POINTS - 1))) for i in range(GRID_POINTS)]
    u[0] = 0.0
    u[-1] = 0.0

    mid_idx = GRID_POINTS // 2
    print(f"step=0 l2_norm={_l2_norm(u):.12f} mid={u[mid_idx]:.12f}")

    for step in range(1, TIME_STEPS + 1):
        u = step_heat_buggy(u, DIFFUSION_R)
        if step % REPORT_EVERY == 0:
            print(f"step={step} l2_norm={_l2_norm(u):.12f} mid={u[mid_idx]:.12f}")


if __name__ == "__main__":
    main()
