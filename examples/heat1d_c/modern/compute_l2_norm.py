"""Ported Euclidean (L2) norm routine (from examples/heat1d_c/legacy/heat1d.c:L38-L44)."""

from __future__ import annotations

import math


def compute_l2_norm(u: list[float]) -> float:
    """Compute the Euclidean (L2) norm sqrt(sum_i u[i]^2) of the temperature grid."""
    sum_sq = 0.0
    for val in u:
        sum_sq += val * val
    return math.sqrt(sum_sq)
