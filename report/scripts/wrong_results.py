"""Final solves whose result contradicts other solves of the same problem.

    ../.venv/bin/python scripts/wrong_results.py > data/wrong_results.txt

A dual bound must never pass the objective value of a feasible solution. For every problem, this compares each final
solve's dual bound with the best solution found by any final solve. It also lists problems whose "optimal" values differ.
"""
from collections import Counter, defaultdict

from main_tables import ROWS
from run_checks import SOLVES

TOL = 1.5e-4  # relative; Gurobi's default MIPGap is 1e-4
sense = {r["model"]: int(float(r["sense"])) for r in SOLVES}  # 1 = minimise, -1 = maximise
by = defaultdict(list)
for r in ROWS:
    by[r["instance"]].append(r)
print(len(by), "problems")
for name, rows in sorted(by.items()):
    s = sense[name]
    have = [r for r in rows if r["obj_val"]]
    if not have:
        print(name, "no solution in any final solve")
        continue
    best = min(s * float(r["obj_val"]) for r in have)
    scale = max(abs(best), 1e-9)
    bad = [r for r in rows if r["obj_bound"] and abs(float(r["obj_bound"])) < 1e99 and (s * float(r["obj_bound"]) - best) / scale > TOL]
    optimal = [float(r["obj_val"]) for r in rows if r["status"] == "2" and r["obj_val"]]
    spread = (max(optimal) - min(optimal)) / scale if optimal else 0
    if bad or spread > 2 * TOL or any(r["status"] not in ("2", "9") for r in rows):
        r0 = rows[0]
        print(f"\n{name}: round {r0['round']} {r0['track']}, {'min' if s == 1 else 'max'}, {len(rows)} rows, best solution {s * best:.8g}, "
              f"optimal values from {min(optimal, default=0):.8g} to {max(optimal, default=0):.8g} in {len(optimal)} rows; "
              f"{len(bad)} rows with a bound past the best solution")
        print("   ", dict(Counter((r["method"], r["status"]) for r in bad)))
        for r in bad[:8]:
            print(f"    {r['method']} seed {r['seed']} status {r['status']} obj {float(r['obj_val'] or 'nan'):.8g} bound {float(r['obj_bound']):.8g} runtime {float(r['runtime']):.3f}")
        for r in rows:
            if r["status"] not in ("2", "9"):
                print(f"    other status: {r['method']} seed {r['seed']} status {r['status']} runtime {r['runtime']}")
