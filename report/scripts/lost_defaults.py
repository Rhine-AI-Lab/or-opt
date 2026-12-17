"""Searches of round 2 in which the test of the defaults was lost: would the defaults have been chosen?

    ../.venv/bin/python scripts/lost_defaults.py > data/lost_defaults.txt

The same solve (defaults, seeds 5-7) was saved by the other methods, so the missing score can be filled in. If the
defaults then have the best mean, the method would have returned them, and their final score is known.
"""
import csv
import statistics as st
from collections import defaultdict

from main_tables import EXCLUDED, HERE, METHODS, interval, log_ratios, pct, scores
from run_checks import SOLVES, clean, probes

default_runs = defaultdict(lambda: defaultdict(list))
for r in SOLVES:
    if r["stage"] in METHODS and clean(r["params"]) == "{}":
        default_runs[(r["round"], r["track"], r["model"])][r["seed"]].append(r["score"])

for track in ("hard", "easy"):
    d = scores("2", track)
    names = sorted(d["default"])
    print(f"\n### round 2 {track}")
    fixed = {}
    for m in METHODS:
        fixed[m] = dict(d[m])
        lost, changed = [], []
        for n in names:
            tests = probes[("2", track, m, n)]
            full = [(st.fmean(r["score"] for r in p.values()), clean(next(iter(p.values()))["params"])) for p in tests.values() if len(p) == 3]
            if any(s == "{}" for _, s in full):
                continue
            lost.append(n)
            base = st.fmean(st.fmean(v) for v in default_runs[("2", track, n)].values())
            assert set(default_runs[("2", track, n)]) == {"5", "6", "7"}
            if base <= min(full)[0]:
                changed.append(n)
                fixed[m][n] = d["default"][n]
        a, b = (log_ratios(x, d["default"], names) for x in (d[m], fixed[m]))
        print(f"{m:11s} defaults never fully tested: {len(lost):2d}; would have been chosen: {len(changed)}   change {pct(st.fmean(a)):+.1f}% -> {pct(st.fmean(b)):+.1f}%", changed)
    for other in ("smac", "random", "llm"):
        for label, x in (("as run ", d), ("repaired", fixed)):
            diff = [x["screen_llm"][n] - x[other][n] for n in names]
            print(f"screen_llm - {other} {label}: %+.1f [%+.1f, %+.1f]" % (st.fmean(diff), *interval(diff)))
