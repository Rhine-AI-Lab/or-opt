"""Primal-dual integral, following the GRIMIP v2 definition (arXiv 2606.23299v2, App. J.1).

The integrand is the relative gap clipped at one:

    g(p, d) = min(1, |p - d| / |p|)   if |p| > 1e-10
              min(1, |p - d|)         otherwise

integrated with the left-rectangle rule over [0, T]. The gap is 1 at t = 0 and
stays at its last value until both a feasible incumbent and a finite dual bound
are observed. A run without any feasible solution scores T. A run with a
feasible solution but no valid trajectory observation scores T times the final
gap. The result is in seconds and lies in [0, T].
"""
from __future__ import annotations

import math
from typing import Iterable, Sequence

INF = 1e100  # Gurobi reports "no incumbent / no bound" as +-1e100


def gap(primal: float, dual: float) -> float:
    if abs(primal) > 1e-10:
        return min(1.0, abs(primal - dual) / abs(primal))
    return min(1.0, abs(primal - dual))


def is_valid(primal: float, dual: float) -> bool:
    return all(math.isfinite(v) and abs(v) < INF for v in (primal, dual))


def primal_dual_integral(
    trajectory: Iterable[Sequence[float]],
    horizon: float,
    final_primal: float | None = None,
    final_dual: float | None = None,
) -> float:
    """Integrate the clipped relative gap of a (time, primal, dual) trajectory over [0, horizon].

    `final_primal`/`final_dual` describe the solver's final state; they are only
    used for the degenerate cases (no feasible solution, no valid observations).
    """
    points = sorted(
        (min(max(float(t), 0.0), horizon), float(p), float(d))
        for t, p, d in trajectory
        if is_valid(p, d)
    )
    if not points:
        if final_primal is None or not is_valid(final_primal, final_dual if final_dual is not None else INF):
            return float(horizon)
        return float(horizon) * gap(final_primal, final_dual)

    total, last_t, last_g = 0.0, 0.0, 1.0
    for t, p, d in points:
        total += last_g * (t - last_t)
        last_t, last_g = t, gap(p, d)
    total += last_g * (horizon - last_t)
    return total
