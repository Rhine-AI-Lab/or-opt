"""Numbers of the report that come from the final test (results/batches/final_solves.csv).

    ../.venv/bin/python scripts/main_tables.py > data/main_tables.txt

A problem's score for a method is the mean over its 8 final seeds. "Change" is the geometric mean over problems of
score(method) / score(defaults), minus 1. Intervals are 95% percentile bootstrap intervals over problems
(10,000 resamples, seed 0).
"""
import csv
import math
import random
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROWS = list(csv.DictReader(open(HERE.parent / "results/batches/final_solves.csv")))
EXCLUDED = {"bley_xs1noM", "supportcase25", "neos-3762025-ognon"}  # wrong "optimal" results, see wrong_results.py
METHODS = ["screen", "llm", "screen_llm", "llm_batch", "narrow", "random", "smac"]
N_BOOT = 10000


def scores(rnd, track, keep_all=False):
    seeds = defaultdict(lambda: defaultdict(list))
    for r in ROWS:
        if r["round"] == rnd and r["track"] == track and (keep_all or r["instance"] not in EXCLUDED):
            seeds[r["method"]][r["instance"]].append(float(r["score"]))
    return {m: {i: st.fmean(v) for i, v in d.items()} for m, d in seeds.items()}


def interval(values, transform=lambda x: x):
    rng = random.Random(0)
    means = sorted(st.fmean(rng.choices(values, k=len(values))) for _ in range(N_BOOT))
    return transform(means[int(0.025 * N_BOOT)]), transform(means[int(0.975 * N_BOOT)])


def log_ratios(a, b, names):
    return [math.log(max(a[n], 1e-6) / max(b[n], 1e-6)) for n in names]


def pct(x):
    return 100 * (math.exp(x) - 1)


def main():
    for rnd in "21":
        for track in ("hard", "easy"):
            d = scores(rnd, track)
            base, names = d["default"], sorted(d["default"])
            print(f"\n### round {rnd}, {track}: {len(names)} problems, defaults mean {st.fmean(base.values()):.1f}, "
                  f"second run {st.fmean(d['default_repeat'].values()):.1f}")
            for m in METHODS:
                for v in ("", "_retest"):
                    if m + v not in d:
                        continue
                    lr = log_ratios(d[m + v], base, names)
                    lo, hi = interval(lr, pct)
                    diff = [d[m + v][n] - base[n] for n in names]
                    dlo, dhi = interval(diff)
                    better, worse = sum(x < math.log(0.95) for x in lr), sum(x > math.log(1.05) for x in lr)
                    print(f"{m + v:18s} mean {st.fmean(d[m + v].values()):6.1f}  change {pct(st.fmean(lr)):+6.1f}% "
                          f"[{lo:+6.1f}, {hi:+6.1f}]  better/worse {better}/{worse}  diff {st.fmean(diff):+6.1f} [{dlo:+6.1f}, {dhi:+6.1f}]")
            print("-- pairs (first minus second)")
            for a, b in [("screen_llm", "screen"), ("screen_llm", "random"), ("screen_llm", "llm"), ("screen_llm", "smac"),
                         ("llm", "random"), ("llm", "smac"), ("llm_batch", "llm"), ("narrow", "smac"), ("smac", "random")]:
                for v in ("", "_retest"):
                    if a + v not in d or b + v not in d:
                        continue
                    diff = [d[a + v][n] - d[b + v][n] for n in names]
                    lr = log_ratios(d[a + v], d[b + v], names)
                    lo, hi = interval(diff)
                    rlo, rhi = interval(lr, pct)
                    print(f"{a + v:18s} - {b + v:15s} diff {st.fmean(diff):+6.1f} [{lo:+6.1f}, {hi:+6.1f}]   "
                          f"ratio {pct(st.fmean(lr)):+6.1f}% [{rlo:+6.1f}, {rhi:+6.1f}]")
            print("-- retest choice minus 3-seed choice")
            for m in METHODS:
                if m in d:
                    diff = [d[m + "_retest"][n] - d[m][n] for n in names]
                    lo, hi = interval(diff)
                    print(f"{m:12s} {st.fmean(diff):+6.1f} [{lo:+6.1f}, {hi:+6.1f}]")
    info = {r["instance"]: r for r in ROWS}
    for key in ("application", "variable_type"):
        for track in ("hard", "easy"):
            d = scores("2", track)
            groups = defaultdict(list)
            for n in sorted(d["default"]):
                groups[info[n][key]].append(n)
            print(f"\n### round 2, {track}, change per {key}, 3-seed choice / retest choice")
            for g, ns in sorted(groups.items()):
                print(f"{g:20s} n={len(ns):3d} " + "  ".join(
                    f"{m}:{pct(st.fmean(log_ratios(d[m], d['default'], ns))):+.0f}/"
                    f"{pct(st.fmean(log_ratios(d[m + '_retest'], d['default'], ns))):+.0f}" for m in METHODS))
    print("\n### outcomes of the final solves, round 2 (3-seed choices)")
    for track in ("hard", "easy"):
        for m in ["default"] + METHODS:
            rs = [r for r in ROWS if r["round"] == "2" and r["track"] == track and r["method"] == m and r["instance"] not in EXCLUDED]
            gaps = [min(float(r["gap"]), 1.0) if r["gap"] else 1.0 for r in rs]
            c = Counter(r["status"] for r in rs)
            print(f"{track} {m:12s} solves {len(rs)}  optimal {c['2']}  time limit {c['9']}  no solution {sum(not r['obj_val'] for r in rs)}  "
                  f"median final gap {100 * st.median(gaps):.2f}%  mean {100 * st.fmean(gaps):.1f}%")
    for rnd in "12":
        for track in ("hard", "easy"):
            d = scores(rnd, track)
            x = sorted(abs(d["default_repeat"][n] / d["default"][n] - 1) for n in d["default"])
            print(f"repeat noise, round {rnd} {track}: median {100 * st.median(x):.1f}%, 95th percentile {100 * x[int(0.95 * len(x))]:.1f}%, max {100 * x[-1]:.1f}%")


if __name__ == "__main__":
    main()
