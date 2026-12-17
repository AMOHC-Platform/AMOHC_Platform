"""Ported and NumPy-vectorized L2 norm routine (from heat1d.c:L38-L44)."""

from __future__ import annotations

from typing import Sequence

import numpy as np
from numpy.typing import NDArray


def compute_l2_norm(u: NDArray[np.float64] | Sequence[float]) -> float:
    """Compute the Euclidean (L2) norm sqrt(sum_i u[i]^2) of the temperature grid."""
    arr = u if isinstance(u, np.ndarray) and u.dtype == np.float64 else np.asarray(u, dtype=np.float64)
    return float(np.sqrt(np.dot(arr, arr)))
