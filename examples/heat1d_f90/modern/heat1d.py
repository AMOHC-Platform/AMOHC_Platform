"""Python port of 1D heat diffusion from Fortran 90 (examples/heat1d_f90/legacy/heat1d.f90).

Maps Fortran 1-based indices (1..n) to Python/NumPy 0-based indices (0..n-1):
  1. step_heat       (L20-L32) - advance 1D temperature grid by one time step
  2. compute_l2_norm (L35-L47) - compute Euclidean (L2) norm of the grid
  3. main            (L51-L86) - initialize grid, run steps, print checkpoints
"""

from __future__ import annotations

from typing import Sequence

import numpy as np
from numpy.typing import NDArray

GRID_POINTS = 501
TIME_STEPS = 5000
DIFFUSION_R = 0.25
REPORT_EVERY = 1000
PI_VAL = 3.14159265358979323846


def step_heat(
    u: NDArray[np.float64] | Sequence[float],
    r: float,
    out: NDArray[np.float64] | None = None,
) -> NDArray[np.float64]:
    """Advance the 1D temperature grid by one explicit Euler time step.

    Fortran 1-based endpoints i = 1 and i = n map to Python indices 0 and n - 1
    with fixed 0.0 Dirichlet boundary conditions.
    """
    arr = u if isinstance(u, np.ndarray) and u.dtype == np.float64 else np.asarray(u, dtype=np.float64)
    n = arr.shape[0]
    u_next = np.zeros(n, dtype=np.float64) if out is None else out
    if n > 0:
        u_next[0] = 0.0
        u_next[-1] = 0.0

    if n >= 3:
        u_next[1:-1] = arr[1:-1] + r * (arr[:-2] - 2.0 * arr[1:-1] + arr[2:])
    return u_next


def compute_l2_norm(u: NDArray[np.float64] | Sequence[float]) -> float:
    """Compute the Euclidean (L2) norm sqrt(sum(u**2)) of the temperature grid."""
    arr = u if isinstance(u, np.ndarray) and u.dtype == np.float64 else np.asarray(u, dtype=np.float64)
    return float(np.sqrt(np.dot(arr, arr)))


def main() -> None:
    """Initialize grid, run time steps, and print checkpoints."""
    x = np.arange(GRID_POINTS, dtype=np.float64) / (GRID_POINTS - 1)
    u = np.sin(PI_VAL * x)
    u[0] = 0.0
    u[-1] = 0.0
    u_next = np.zeros_like(u)

    mid_idx = GRID_POINTS // 2
    print(f"step=0 l2_norm={compute_l2_norm(u):.12f} mid={u[mid_idx]:.12f}")

    for step in range(1, TIME_STEPS + 1):
        step_heat(u, DIFFUSION_R, out=u_next)
        u, u_next = u_next, u
        if step % REPORT_EVERY == 0:
            print(f"step={step} l2_norm={compute_l2_norm(u):.12f} mid={u[mid_idx]:.12f}")


if __name__ == "__main__":
    main()
