"""What the retest changes, and how many retest decisions of round 2 were made with lost solves.

    ../.venv/bin/python scripts/retest_effect.py > data/retest_effect.txt

Reads data/retest_decisions.csv (scripts/jed_read_retest.py). A decision is complete when no candidate was lost.
"""
import csv
import math
import statistics as st
from collections import defaultdict

from main_tables import EXCLUDED, HERE, METHODS, interval, log_ratios, pct, scores

ROUND1 = {f"{t}_{k}" for t in ("hard", "easy") for k in range(1, 6)}

decisions = defaultdict(dict)  # (round, track, method) -> instance -> row
for r in csv.DictReader(open(HERE / "data/retest_decisions.csv")):
    if r["instance"] not in EXCLUDED:
        key = ("1" if r["batch"] in ROUND1 else "2", "easy" if "easy" in r["batch"] else "hard", r["method"])
        decisions[key][r["instance"]] = r

if __name__ == "__main__":
    for rnd in "12":
        for track in ("hard", "easy"):
            d = scores(rnd, track)
            base = d["default"]
            print(f"\n### round {rnd} {track}: retest choice minus three-seed choice (negative: the retest helps)")
            for m in METHODS:
                if m not in d:
                    continue
                rows = decisions[(rnd, track, m)]
                assert set(rows) == set(base)
                complete = sorted(n for n, r in rows.items() if r["lost"] == "0")
                out = []
                for names in (sorted(base), complete):
                    diff = [d[m + "_retest"][n] - d[m][n] for n in names]
                    lo, hi = interval(diff)
                    out.append(f"{len(names):3d} problems {st.fmean(diff):+6.1f} [{lo:+6.1f}, {hi:+6.1f}]")
                print(f"{m:11s} all {out[0]}   complete {out[1]}   decisions with a lost candidate {len(rows) - len(complete)}"
                      f", of which defaults lost {sum(r['defaults_lost'] == '1' for r in rows.values())}"
                      f", every candidate lost {sum(r['lost'] == r['candidates'] for r in rows.values())}")
            methods = [m for m in METHODS if m in d]
            common = sorted(n for n in base if all(decisions[(rnd, track, m)][n]["lost"] == "0" for m in methods))
            print(f"-- problems with a complete retest for every method: {len(common)} of {len(base)}")
            for m in methods:
                a, b = (log_ratios(d[v], base, common) for v in (m, m + "_retest"))
                (alo, ahi), (blo, bhi) = interval(a, pct), interval(b, pct)
                print(f"{m:11s} on these: three-seed {pct(st.fmean(a)):+6.1f}% [{alo:+.1f}, {ahi:+.1f}]   "
                      f"retest {pct(st.fmean(b)):+6.1f}% [{blo:+.1f}, {bhi:+.1f}]")
            lost = sum(int(r["lost"]) for m in methods for r in decisions[(rnd, track, m)].values())
            total = sum(int(r["candidates"]) for m in methods for r in decisions[(rnd, track, m)].values())
            bad = sum(r["lost"] != "0" for m in methods for r in decisions[(rnd, track, m)].values())
            print(f"-- lost candidates {lost} of {total}; decisions touched {bad} of {len(methods) * len(base)}")
