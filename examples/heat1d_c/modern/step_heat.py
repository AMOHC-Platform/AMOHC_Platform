"""Ported 1D heat step routine (from examples/heat1d_c/legacy/heat1d.c:L27-L33)."""

from __future__ import annotations


def step_heat(u: list[float], r: float) -> list[float]:
    """Advance the 1D temperature grid by one explicit Euler time step.

    Endpoints i = 0 and i = n - 1 are held fixed at 0.0 (Dirichlet BCs).
    """
    n = len(u)
    if n < 2:
        return [0.0] * n

    u_next = [0.0] * n
    for i in range(1, n - 1):
        u_next[i] = u[i] + r * (u[i - 1] - 2.0 * u[i] + u[i + 1])
    return u_next
