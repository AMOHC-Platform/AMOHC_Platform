"""Planted-bug fixture for AMO-16: flips interior stencil sign to verify FAIL."""

from __future__ import annotations

import numpy as np

GRID_POINTS = 501
TIME_STEPS = 5000
DIFFUSION_R = 0.25
REPORT_EVERY = 1000
PI_VAL = 3.14159265358979323846


def step_heat_buggy(u: np.ndarray, r: float, out: np.ndarray) -> None:
    """Intentional off-by-one/sign bug: subtracts diffusion term instead of adding."""
    out[0] = 0.0
    out[-1] = 0.0
    # Planted bug: wrong sign (- r) causes unphysical growth / divergence.
    out[1:-1] = u[1:-1] - r * (u[:-2] - 2.0 * u[1:-1] + u[2:])


def main() -> None:
    x = np.arange(GRID_POINTS, dtype=np.float64) / (GRID_POINTS - 1)
    u = np.sin(PI_VAL * x)
    u[0] = 0.0
    u[-1] = 0.0
    u_next = np.zeros_like(u)

    mid_idx = GRID_POINTS // 2
    print(f"step=0 l2_norm={float(np.sqrt(np.dot(u, u))):.12f} mid={u[mid_idx]:.12f}")

    for step in range(1, TIME_STEPS + 1):
        step_heat_buggy(u, DIFFUSION_R, u_next)
        u, u_next = u_next, u
        if step % REPORT_EVERY == 0:
            print(f"step={step} l2_norm={float(np.sqrt(np.dot(u, u))):.12f} mid={u[mid_idx]:.12f}")


if __name__ == "__main__":
    main()
