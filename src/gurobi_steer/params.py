"""Gurobi parameter pools the agent may set, with validation.

`GRIMIP_POOL` is exactly the 15-parameter pool of GRIMIP v2 (Table 9), with the
descriptions used in its prompts, so comparisons search the same space.
Parameters that define the experiment (limits, tolerances, threads, seed,
logging) are owned by the harness and can never be set by the agent.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ParamSpec:
    name: str
    kind: type  # int or float
    low: float
    high: float
    description: str

    def validate(self, value):
        if self.kind is int:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
                raise ValueError(f"{self.name} must be an integer, got {value!r}")
            value = int(value)
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{self.name} must be a number, got {value!r}")
            value = float(value)
        if not self.low <= value <= self.high:
            raise ValueError(f"{self.name}={value} outside [{self.low}, {self.high}]")
        return value


_LEVELS = "-1=auto, 0=off, 1=moderate, 2=aggressive"
GRIMIP_POOL = {
    spec.name: spec
    for spec in [
        ParamSpec("MIPFocus", int, 0, 3, "MIP solution strategy (0=balance, 1=feasibility, 2=optimality, 3=bound)"),
        ParamSpec("Heuristics", float, 0.0, 1.0, "Fraction of time spent on MIP heuristics (default 0.05)"),
        ParamSpec("Cuts", int, -1, 3, "Global cut aggressiveness (-1=auto, 0=off, 1=moderate, 2=aggressive, 3=very aggressive)"),
        ParamSpec("Presolve", int, -1, 2, "Presolve level (-1=auto, 0=off, 1=conservative, 2=aggressive)"),
        ParamSpec("Method", int, -1, 2, "Algorithm for LP/root relaxation (-1=auto, 0=primal simplex, 1=dual simplex, 2=barrier)"),
        ParamSpec("VarBranch", int, -1, 3, "Variable branching (-1=auto, 0=pseudo reduced-cost, 1=pseudo shadow price, 2=max infeasibility, 3=strong branching)"),
        ParamSpec("GomoryPasses", int, -1, 100, "Maximum Gomory cut passes (-1=auto, 0=off)"),
        ParamSpec("CoverCuts", int, -1, 2, f"Cover cut generation ({_LEVELS})"),
        ParamSpec("FlowCoverCuts", int, -1, 2, f"Flow cover cut generation ({_LEVELS})"),
        ParamSpec("MIRCuts", int, -1, 2, f"MIR cut generation ({_LEVELS})"),
        ParamSpec("CliqueCuts", int, -1, 2, f"Clique cut generation ({_LEVELS})"),
        ParamSpec("ZeroHalfCuts", int, -1, 2, f"Zero-half cut generation ({_LEVELS})"),
        ParamSpec("BranchDir", int, -1, 1, "Branch direction preference (-1=down, 0=auto, 1=up)"),
        ParamSpec("Symmetry", int, -1, 2, "Symmetry detection/breaking (-1=auto, 0=off, 1=conservative, 2=aggressive)"),
        ParamSpec("NodeMethod", int, 0, 2, "Algorithm for non-root nodes (0=primal simplex, 1=dual simplex, 2=barrier)"),
    ]
}

# The screen: Gurobi's defaults, then 8 one-parameter changes that Gurobi's MIP "Parameter Guidelines"
# recommend for a stated situation. Heuristics=0.2 is our choice of value.
SCREEN = [{}, {"MIPFocus": 1}, {"MIPFocus": 2}, {"MIPFocus": 3}, {"Method": 2}, {"Heuristics": 0.2},
          {"Cuts": 0}, {"Cuts": 2}, {"Presolve": 2}]

HARNESS_OWNED = {
    "TimeLimit", "NodeLimit", "IterationLimit", "SolutionLimit", "WorkLimit", "BestObjStop", "BestBdStop", "Cutoff",
    "MIPGap", "MIPGapAbs", "FeasibilityTol", "IntFeasTol", "OptimalityTol", "MarkowitzTol",
    "Threads", "Seed", "ConcurrentMIP", "OutputFlag", "LogFile", "LogToConsole", "LogTag",
    "SoftMemLimit", "MemLimit",
}


def validate_params(params: dict, pool: dict[str, ParamSpec] = GRIMIP_POOL) -> dict:
    """Return a cleaned copy of `params` or raise ValueError naming every problem."""
    errors, clean = [], {}
    for name, value in params.items():
        if name in HARNESS_OWNED:
            errors.append(f"{name} is fixed by the experiment harness")
        elif name not in pool:
            errors.append(f"{name} is not in the allowed parameter pool")
        else:
            try:
                clean[name] = pool[name].validate(value)
            except ValueError as exc:
                errors.append(str(exc))
    if errors:
        raise ValueError("; ".join(errors))
    return clean


# Gurobi 11 defaults of the pool parameters.
GUROBI_DEFAULTS = {"MIPFocus": 0, "Heuristics": 0.05, "Cuts": -1, "Presolve": -1, "Method": -1, "VarBranch": -1,
                   "GomoryPasses": -1, "CoverCuts": -1, "FlowCoverCuts": -1, "MIRCuts": -1, "CliqueCuts": -1,
                   "ZeroHalfCuts": -1, "BranchDir": 0, "Symmetry": -1, "NodeMethod": -1}
assert set(GUROBI_DEFAULTS) == set(GRIMIP_POOL)


def describe_pool(pool: dict[str, ParamSpec] = GRIMIP_POOL) -> str:
    lines = []
    for spec in pool.values():
        rng = f"integer in [{int(spec.low)}, {int(spec.high)}]" if spec.kind is int else f"float in [{spec.low}, {spec.high}]"
        default = GUROBI_DEFAULTS.get(spec.name)
        if default is None:
            note = ""
        elif spec.low <= default <= spec.high:
            note = f". Gurobi default: {default}."
        else:  # e.g. NodeMethod: automatic, which is not one of the values that can be set
            note = f". Gurobi default: {default} (automatic choice; leave the parameter unset to keep it)."
        lines.append(f"- {spec.name}: {rng}. {spec.description}{note}")
    return "\n".join(lines)
