"""Ported and NumPy-vectorized 1D heat step routine (from heat1d.c:L27-L33)."""

from __future__ import annotations

from typing import Sequence

import numpy as np
from numpy.typing import NDArray


def step_heat(
    u: NDArray[np.float64] | Sequence[float],
    r: float,
    out: NDArray[np.float64] | None = None,
) -> NDArray[np.float64]:
    """Advance the 1D temperature grid by one explicit Euler time step.

    Endpoints i = 0 and i = n - 1 are held fixed at 0.0 (Dirichlet BCs).
    """
    arr = u if isinstance(u, np.ndarray) and u.dtype == np.float64 else np.asarray(u, dtype=np.float64)
    n = arr.shape[0]
    if out is None:
        u_next = np.zeros(n, dtype=np.float64)
    else:
        u_next = out
        if n > 0:
            u_next[0] = 0.0
            u_next[-1] = 0.0

    if n >= 3:
        u_next[1:-1] = arr[1:-1] + r * (arr[:-2] - 2.0 * arr[1:-1] + arr[2:])
    return u_next
