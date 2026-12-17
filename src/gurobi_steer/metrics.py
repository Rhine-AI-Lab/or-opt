"""Objectives an episode can optimize, all computed from a worker result (lower is better).

- pdi      primal-dual integral over [0, T] (see pdi.py).
- runtime  time to proven optimality (Gurobi status OPTIMAL, i.e. MIPGap 1e-4);
           PAR2 (2 T) if not solved within T. Needs no reference.
- ttb      time to the reference objective value: first time the incumbent is
           within `rel_tol` (relative) of it; PAR2 if not reached within T.
- quality  primal gap of the final incumbent to the reference value,
           |obj - ref| / max(|obj|, |ref|) in [0, 1] (0 if both are 0, 1 without
           a solution or with opposite signs); an incumbent better than the
           reference counts as 0.

References come from published optimal values (MIPLIB .solu) or frozen best-known
values (scripts/lab_experiments/build_reference.py), so every method is scored against the same
targets.
"""
from __future__ import annotations

INF = 1e100
OBJECTIVES = ("pdi", "runtime", "ttb", "quality")
OPTIMAL = 2
PAR_FACTOR = 2.0


def _tol(target: float, rel_tol: float = 1e-9) -> float:
    return 1e-6 + rel_tol * abs(target)


def reaches(value: float, target: float, sense: int, rel_tol: float = 1e-9) -> bool:
    """sense = 1 for minimization, -1 for maximization (Gurobi's ModelSense)."""
    if abs(value) >= INF:
        return False
    return sense * (value - target) <= _tol(target, rel_tol)


def time_to_target(trajectory, target: float, sense: int, horizon: float, rel_tol: float = 1e-9) -> float:
    for t, primal, _ in trajectory:
        if t <= horizon and reaches(primal, target, sense, rel_tol):
            return float(t)
    return PAR_FACTOR * horizon


def primal_gap(obj_val: float | None, target: float, sense: int) -> float:
    if obj_val is None or abs(obj_val) >= INF:
        return 1.0
    if sense * (obj_val - target) <= 0:
        return 0.0
    if obj_val * target < 0:
        return 1.0
    return abs(obj_val - target) / max(abs(obj_val), abs(target))


def time_to_optimality(result: dict) -> float:
    if result["status"] == OPTIMAL:
        return float(result["runtime"])
    return PAR_FACTOR * result["spec"]["time_limit"]


def score(result: dict, objective: str, reference: dict | None = None) -> float:
    if objective == "pdi":
        return result["pdi"]
    if objective == "runtime":
        return time_to_optimality(result)
    if reference is None:
        raise ValueError(f"objective {objective} needs a reference value")
    target, sense = reference["target"], reference["sense"]
    if objective == "ttb":
        return time_to_target(result["trajectory"], target, sense, result["pdi_horizon"], reference.get("rel_tol", 1e-9))
    if objective == "quality":
        return primal_gap(result["obj_val"], target, sense)
    raise ValueError(f"unknown objective {objective}")


def final_gap(result: dict) -> float:
    """Gurobi's final MIPGap, capped at 1 like the PDI's gap; 1 without an incumbent."""
    gap = result.get("gap")
    return 1.0 if gap is None else min(float(gap), 1.0)


def all_scores(result: dict, reference: dict | None) -> dict:
    out = {"pdi": result["pdi"], "pdi_recorded": result["pdi_recorded"], "final_gap": final_gap(result),
           "runtime": time_to_optimality(result)}
    if reference is not None:
        out["ttb"] = score(result, "ttb", reference)
        out["quality"] = score(result, "quality", reference)
    return out
