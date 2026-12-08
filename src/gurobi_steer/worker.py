"""Single Gurobi solve, executed inside a solver container.

    python -m gurobi_steer.worker SPEC_JSON

The spec names the model file, the harness-owned settings (time limit, threads,
seed) and the agent-controlled configuration (parameters, and optionally value
maps for a MIP start, hints and branching priorities). The worker writes a
result JSON with the incumbent/bound trajectory, the PDI and solver statistics,
plus the full Gurobi log.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import time
from pathlib import Path

import gurobipy as gp
import numpy as np
from gurobipy import GRB

from .features import dynamic_features, static_features
from .pdi import primal_dual_integral, recorded_points_integral


SOFT_MEM_LIMIT_GB = 12.0



def attr_or_none(model, name: str):
    """A result attribute, or None when Gurobi has no value for it (seen: a solution but no MIPGap on bley_xs1)."""
    try:
        return getattr(model, name)
    except (AttributeError, gp.GurobiError):
        return None

def model_fingerprint(model) -> str:
    """Hash of everything that defines the optimization problem."""
    digest = hashlib.sha256()
    matrix = model.getA().tocsr()
    for array in (matrix.indptr, matrix.indices, matrix.data):
        digest.update(np.ascontiguousarray(array).tobytes())
    for attr in ("RHS",):
        digest.update(np.array(model.getAttr(attr, model.getConstrs()), dtype=float).tobytes())
    digest.update("".join(model.getAttr("Sense", model.getConstrs())).encode())
    variables = model.getVars()
    for attr in ("LB", "UB", "Obj"):
        digest.update(np.array(model.getAttr(attr, variables), dtype=float).tobytes())
    digest.update("".join(model.getAttr("VType", variables)).encode())
    digest.update(f"{model.ModelSense}|{model.ObjCon}|{model.NumSOS}|{model.NumGenConstrs}|{model.NumQConstrs}".encode())
    return digest.hexdigest()


def _load_values(path: str) -> dict:
    with open(path) as handle:
        return json.load(handle)


def _apply_values(model, spec: dict) -> dict:
    """Apply MIP start, hints and branch priorities from value-map files."""
    applied = {}
    by_name = None

    def var(name):
        nonlocal by_name
        if by_name is None:
            by_name = {v.VarName: v for v in model.getVars()}
        return by_name.get(name)

    if spec.get("start"):
        values = _load_values(spec["start"])
        unknown = [n for n in values if var(n) is None]
        for name, value in values.items():
            if (v := var(name)) is not None:
                v.Start = value
        applied["start"] = {"n": len(values) - len(unknown), "unknown": len(unknown)}
    if spec.get("hints"):
        values = _load_values(spec["hints"])
        priority = spec.get("hint_priority", 0)
        count = 0
        for name, value in values.items():
            if (v := var(name)) is not None:
                v.VarHintVal = value
                v.VarHintPri = priority
                count += 1
        applied["hints"] = {"n": count, "priority": priority}
    if spec.get("branch_priority"):
        values = _load_values(spec["branch_priority"])
        count = 0
        for name, value in values.items():
            if (v := var(name)) is not None:
                v.BranchPriority = int(value)
                count += 1
        applied["branch_priority"] = {"n": count}
    return applied


def solve(spec: dict) -> dict:
    wall_start = time.time()
    log_file = spec["log_file"]
    env = gp.Env(empty=True)
    env.setParam("OutputFlag", 1)
    env.setParam("LogToConsole", 0)
    env.setParam("LogFile", log_file)
    env.start()

    model = gp.read(spec["model"], env)
    read_s = time.time() - wall_start
    fingerprint_before = model_fingerprint(model)
    static = static_features(model) if spec.get("features") else None

    # Harness-owned settings first, then the agent configuration. The host
    # validates configurations; harness keys are re-applied last so they win.
    # SoftMemLimit (GB) ends the solve with status MEM_LIMIT (17) and keeps the incumbent, well below the
    # cgroup's MemoryMax, so a memory-hungry configuration is scored instead of being killed.
    harness = {"TimeLimit": spec["time_limit"], "Threads": spec["threads"], "Seed": spec["seed"],
               "SoftMemLimit": spec.get("soft_mem_limit_gb", SOFT_MEM_LIMIT_GB)}
    if spec.get("best_obj_stop") is not None:  # time-to-target probes stop once the target is reached
        harness["BestObjStop"] = spec["best_obj_stop"]
    for name, value in (spec.get("params") or {}).items():
        model.setParam(name, value)
    for name, value in harness.items():
        model.setParam(name, value)
    applied = _apply_values(model, spec)
    model.update()
    fingerprint_after = model_fingerprint(model)

    trajectory: list[list[float]] = []
    state = {"open_nodes": None}
    sense = model.ModelSense

    def callback(cb_model, where):
        if where == GRB.Callback.MIP:
            primal = cb_model.cbGet(GRB.Callback.MIP_OBJBST)
            dual = cb_model.cbGet(GRB.Callback.MIP_OBJBND)
            state["open_nodes"] = cb_model.cbGet(GRB.Callback.MIP_NODLFT)
        elif where == GRB.Callback.MIPSOL:
            # MIPSOL_OBJBST is the incumbent *before* this solution is accepted;
            # the new solution's value is MIPSOL_OBJ.
            best = cb_model.cbGet(GRB.Callback.MIPSOL_OBJBST)
            new = cb_model.cbGet(GRB.Callback.MIPSOL_OBJ)
            primal = min(best, new) if sense == GRB.MINIMIZE else max(best, new)
            dual = cb_model.cbGet(GRB.Callback.MIPSOL_OBJBND)
        elif where == GRB.Callback.MIPNODE:
            # Fires during the root cut loop and at every node; without it the
            # bound between the root LP and the first periodic MIP callback is lost.
            primal = cb_model.cbGet(GRB.Callback.MIPNODE_OBJBST)
            dual = cb_model.cbGet(GRB.Callback.MIPNODE_OBJBND)
        else:
            return
        if not trajectory or trajectory[-1][1] != primal or trajectory[-1][2] != dual:
            trajectory.append([cb_model.cbGet(GRB.Callback.RUNTIME), primal, dual])

    opt_start = time.time()
    model.optimize(callback)
    optimize_wall_s = time.time() - opt_start

    has_solution = model.SolCount > 0
    obj_val = model.ObjVal if has_solution else None
    obj_bound = attr_or_none(model, "ObjBound") if model.Status != GRB.LOADED else None
    if has_solution and obj_bound is not None:
        trajectory.append([model.Runtime, obj_val, obj_bound])
    horizon = spec.get("pdi_horizon", spec["time_limit"])

    result = {
        "spec": spec,
        "gurobi_version": ".".join(map(str, gp.gurobi.version())),
        "host": socket.gethostname(),
        "cpu_affinity": sorted(os.sched_getaffinity(0)),
        "fingerprint": fingerprint_before,
        "fingerprint_unchanged": fingerprint_before == fingerprint_after,
        "applied_values": applied,
        "model_sense": model.ModelSense,
        "status": model.Status,
        "runtime": model.Runtime,
        "work": getattr(model, "Work", None),
        "obj_val": obj_val,
        "obj_bound": obj_bound,
        "gap": attr_or_none(model, "MIPGap") if has_solution else None,
        "node_count": model.NodeCount,
        "open_nodes": state["open_nodes"],
        "iter_count": model.IterCount,
        "sol_count": model.SolCount,
        "trajectory": trajectory,
        "pdi": primal_dual_integral(trajectory, horizon, obj_val, obj_bound),
        "pdi_recorded": recorded_points_integral(trajectory, horizon),
        "pdi_horizon": horizon,
        "timing": {"read_s": read_s, "optimize_wall_s": optimize_wall_s, "total_wall_s": time.time() - wall_start},
    }
    model.dispose()
    env.dispose()
    if static is not None:
        result["static_features"] = static
        result["dynamic_features"] = dynamic_features(result, Path(log_file).read_text())
    return result


def main() -> None:
    spec = json.loads(Path(sys.argv[1]).read_text())
    result = solve(spec)
    out = Path(spec["result_file"])
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(result))
    tmp.replace(out)


if __name__ == "__main__":
    main()
