"""Variable type of every Distributional MIPLIB problem in the batches, counting binaries by their bounds.

    python scripts/problems/dmiplib_variable_types.py > benchmarks/dmiplib/variable_types.csv

Like MIPLIB's table: an integer variable with bounds [0, 1] counts as binary, whatever the file declares.
"""
import sys
from pathlib import Path

import gurobipy as gp

ROOT = Path(__file__).resolve().parents[2]
env = gp.Env(empty=True)
env.setParam("OutputFlag", 0)
env.start()
paths = sorted({l.strip() for f in (ROOT / "benchmarks/dmiplib/batches").glob("*.txt") for l in open(f)
                if l.strip() and not l.startswith("#")})
print("instance,binaries,integers,continuous,variable_type")
for p in paths:
    m = gp.read(str(ROOT / p), env)
    ints = [v for v in m.getVars() if v.VType in "BI"]
    binary = sum(1 for v in ints if v.LB >= 0 and v.UB <= 1)
    general, cont = len(ints) - binary, m.NumVars - len(ints)
    kind = "general integer" if general > 0 else ("binary + continuous" if cont > 0 else "pure binary")
    print(f"{Path(p).name.split('.')[0]},{binary},{general},{cont},{kind}", flush=True)
    m.dispose()
