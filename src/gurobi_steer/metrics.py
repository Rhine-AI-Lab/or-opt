"""Objectives an episode can optimize, all computed from a worker result (lower is better).

- pdi      primal-dual integral over [0, T] (see pdi.py).
- ttb      time to best known: first time the incumbent is at least as good as the
           instance's reference objective value; PAR2 (2 T) if not reached within T.
- quality  relative primal gap of the final incumbent to the reference value,
           (obj - ref) / |ref| for minimization (negative = reference beaten);
           1 without a feasible solution.

The reference values are frozen per instance (scripts/build_reference.py), so
every method is scored against the same targets.
"""
from __future__ import annotations

INF = 1e100
OBJECTIVES = ("pdi", "ttb", "quality")
PAR_FACTOR = 2.0


def _tol(target: float) -> float:
    return 1e-6 + 1e-9 * abs(target)


def reaches(value: float, target: float, sense: int) -> bool:
    """sense = 1 for minimization, -1 for maximization (Gurobi's ModelSense)."""
    if abs(value) >= INF:
        return False
    return sense * (value - target) <= _tol(target)


def time_to_target(trajectory, target: float, sense: int, horizon: float) -> float:
    for t, primal, _ in trajectory:
        if t <= horizon and reaches(primal, target, sense):
            return float(t)
    return PAR_FACTOR * horizon


def primal_gap(obj_val: float | None, target: float, sense: int) -> float:
    if obj_val is None or abs(obj_val) >= INF:
        return 1.0
    return sense * (obj_val - target) / max(abs(target), 1e-10)


def score(result: dict, objective: str, reference: dict | None = None) -> float:
    if objective == "pdi":
        return result["pdi"]
    if reference is None:
        raise ValueError(f"objective {objective} needs a reference value")
    target, sense = reference["target"], reference["sense"]
    if objective == "ttb":
        return time_to_target(result["trajectory"], target, sense, result["pdi_horizon"])
    if objective == "quality":
        return primal_gap(result["obj_val"], target, sense)
    raise ValueError(f"unknown objective {objective}")


def all_scores(result: dict, reference: dict | None) -> dict:
    out = {"pdi": result["pdi"], "pdi_recorded": result["pdi_recorded"], "final_gap": result.get("gap")}
    if reference is not None:
        out["ttb"] = score(result, "ttb", reference)
        out["quality"] = score(result, "quality", reference)
    return out
