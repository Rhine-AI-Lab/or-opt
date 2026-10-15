"""Instance features as in GRIMIP v2, Tables 4 (static) and 5 (dynamic).

Static features are computed from the model matrix. Dynamic features come from
a short default solve: the trajectory recorded by the worker callback plus the
Gurobi log (presolve, root relaxation and cut statistics are only reported
there). Gurobi does not expose the maximum branch-and-bound depth, so that
GRIMIP feature is omitted.
"""
from __future__ import annotations

import re

import numpy as np


def _stats(values) -> dict:
    values = np.asarray(values, dtype=float)
    if values.size == 0:
        return {"mean": None, "std": None, "min": None, "max": None}
    return {
        "mean": float(values.mean()),
        "std": float(values.std()),
        "min": float(values.min()),
        "max": float(values.max()),
    }


def static_features(model) -> dict:
    variables = model.getVars()
    constrs = model.getConstrs()
    vtypes = np.array([v.VType for v in variables])
    n_vars, n_cons = len(variables), len(constrs)
    n_bin = int(np.sum(vtypes == "B"))
    n_int = int(np.sum(vtypes == "I")) + n_bin
    senses = [c.Sense for c in constrs]
    matrix = model.getA().tocsr()
    nnz = int(matrix.nnz)
    obj = np.array([v.Obj for v in variables])
    obj_nz = obj[obj != 0]
    return {
        "n_vars": n_vars,
        "n_integer_vars": n_int,
        "n_binary_vars": n_bin,
        "n_continuous_vars": n_vars - n_int,
        "binary_ratio": n_bin / n_vars if n_vars else 0.0,
        "integer_ratio": n_int / n_vars if n_vars else 0.0,
        "n_constraints": n_cons,
        "n_eq_constraints": senses.count("="),
        "n_le_constraints": senses.count("<"),
        "n_ge_constraints": senses.count(">"),
        "nnz": nnz,
        "density": nnz / (n_vars * n_cons) if n_vars and n_cons else 0.0,
        "nnz_per_row": _stats(np.diff(matrix.indptr)),
        "nnz_per_col": _stats(np.diff(matrix.tocsc().indptr)),
        "coefficients": _stats(matrix.data),
        "objective_nnz": int(obj_nz.size),
        "objective_coefficients": _stats(obj_nz),
        "objective_sense": "min" if model.ModelSense == 1 else "max",
    }


_PRESOLVE_REMOVED = re.compile(r"Presolve removed (\d+) rows and (\d+) columns")
_PRESOLVE_TIME = re.compile(r"Presolve time: ([\d.]+)s")
_ROOT = re.compile(r"Root relaxation: objective ([-+\d.eE]+), (\d+) iterations, ([\d.]+) seconds")
_CUT_LINE = re.compile(r"^\s+([A-Za-z][A-Za-z\- ]*): (\d+)\s*$")


def parse_log(log_text: str) -> dict:
    out: dict = {
        "presolve_removed_rows": None,
        "presolve_removed_cols": None,
        "presolve_time_s": None,
        "root_relaxation_objective": None,
        "root_simplex_iterations": None,
        "root_relaxation_time_s": None,
        "cuts": {},
    }
    if match := _PRESOLVE_REMOVED.search(log_text):
        out["presolve_removed_rows"], out["presolve_removed_cols"] = map(int, match.groups())
    if match := _PRESOLVE_TIME.search(log_text):
        out["presolve_time_s"] = float(match.group(1))
    if match := _ROOT.search(log_text):
        out["root_relaxation_objective"] = float(match.group(1))
        out["root_simplex_iterations"] = int(match.group(2))
        out["root_relaxation_time_s"] = float(match.group(3))
    in_cuts = False
    for line in log_text.splitlines():
        if line.startswith("Cutting planes:"):
            in_cuts, out["cuts"] = True, {}
            continue
        if in_cuts:
            match = _CUT_LINE.match(line)
            if not match:
                in_cuts = False
                continue
            out["cuts"][match.group(1).strip()] = int(match.group(2))
    out["total_cuts"] = sum(out["cuts"].values())
    return out


def dynamic_features(result: dict, log_text: str) -> dict:
    """Dynamic features from a short default run's worker result and log."""
    from .pdi import gap, is_valid

    feats = parse_log(log_text)
    incumbents = [p for _, p, _ in result["trajectory"] if abs(p) < 1e100]
    first_obj = incumbents[0] if incumbents else None
    root_obj = feats["root_relaxation_objective"]
    feats.update(
        {
            "processed_nodes": result["node_count"],
            "open_nodes": result["open_nodes"],
            "n_solutions": result["sol_count"],
            "first_solution_objective": first_obj,
            "best_solution_objective": result["obj_val"],
            "best_bound": result["obj_bound"],
            "final_gap": result["gap"],
            "initial_dual_gap": (
                gap(first_obj, root_obj)
                if first_obj is not None and root_obj is not None and is_valid(first_obj, root_obj)
                else None
            ),
        }
    )
    return feats
