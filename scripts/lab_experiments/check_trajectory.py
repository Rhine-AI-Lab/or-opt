"""Audit: compare recorded incumbent times with the H/* lines of the Gurobi log.

    python scripts/lab_experiments/check_trajectory.py runs/X/results/inst__s0 [...]   (paths without .json/.log)
"""
import json, re, sys
for stem in sys.argv[1:]:
    r = json.load(open(stem + ".json"))
    log = open(stem + ".log").read()
    log_inc = [(float(m.group(2)), float(m.group(1))) for m in re.finditer(r"^[H*]\s*\d+\s+\d+.*?\s([\d.]+)\s+[\d.]+\s+[\d.]+%.*?\s(\d+)s$", log, re.M)]
    traj = r["trajectory"]
    rec = []
    for t, p, d in traj:
        if abs(p) < 1e100 and (not rec or p != rec[-1][1]):
            rec.append((round(t, 1), p))
    print(stem.split("/")[-1], "log H/* (s, obj):", log_inc[:6])
    print("   recorded first time per incumbent:", rec[:8])
