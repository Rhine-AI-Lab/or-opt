"""Tables for the report from results/batches/final_solves.csv (scripts/export_results.py).

    python scripts/summarize_results.py [--round 2] [--csv results/batches/final_solves.csv]

Each problem's score is the mean of its final seeds for one method. Per track it prints, for every method:
the plain mean, the change against the defaults as a geometric mean of per-problem ratios, and how many problems
got more than 5% better or worse. Then direct comparisons between pairs of methods (mean difference with a 95%
bootstrap interval over problems), and the geometric-mean change per group (application or variable type).
A ratio uses 1e-6 as a floor, so a score of 0 does not divide by zero.
"""
from __future__ import annotations

import argparse
import csv
import math
import random
import statistics as st
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METHODS = ["screen", "llm", "screen_llm", "llm_batch", "narrow", "random", "smac"]
LABELS = {"default": "Defaults", "default_repeat": "Defaults, second run", "screen": "Screen alone", "llm": "LLM alone (A)",
          "screen_llm": "Screen, then LLM", "llm_batch": "LLM, 3 per round (C)", "narrow": "LLM narrows, SMAC (B)",
          "random": "Random search", "smac": "SMAC"}
PAIRS = [("llm", "smac"), ("llm", "random"), ("screen_llm", "screen"), ("narrow", "smac"), ("narrow", "llm"),
         ("llm_batch", "llm"), ("llm", "default")]


def load(path: Path, rnd: int) -> dict:
    """track -> method -> instance -> mean score; plus instance -> (application, variable type)."""
    seeds = defaultdict(list)
    info = {}
    for r in csv.DictReader(open(path)):
        if int(r["round"]) != rnd:
            continue
        seeds[(r["track"], r["method"], r["instance"])].append(float(r["score"]))
        info[r["instance"]] = (r["application"], r["variable_type"], r["source"])
    data = defaultdict(lambda: defaultdict(dict))
    for (track, method, inst), v in seeds.items():
        data[track][method][inst] = st.fmean(v)
    return data, info


def gmean_ratio(a: dict, b: dict, names) -> float:
    return math.exp(st.fmean(math.log(max(a[n], 1e-6) / max(b[n], 1e-6)) for n in names))


def bootstrap(diffs: list[float], n: int = 5000, seed: int = 0) -> tuple[float, float]:
    rng = random.Random(seed)
    means = sorted(st.fmean(rng.choices(diffs, k=len(diffs))) for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default=str(ROOT / "results/batches/final_solves.csv"))
    parser.add_argument("--round", type=int, default=2)
    args = parser.parse_args()
    data, info = load(Path(args.csv), args.round)
    for track in ("hard", "easy"):
        d = data[track]
        base = d["default"]
        names = sorted(base)
        print(f"\n######## {track} track, round {args.round}: {len(names)} problems "
              f"({'PDI over 300 s' if track == 'hard' else 'solve time, PAR2'}), lower is better")
        print(f"{'method':24s} {'mean 3-seed':>11s} {'change':>7s} {'better/worse':>13s} | {'mean retest':>11s} {'change':>7s} {'better/worse':>13s}")
        for m in ["default", "default_repeat"] + METHODS:
            row = f"{LABELS[m]:24s}"
            for variant in ([m] if m.startswith("default") else [m, m + "_retest"]):
                if variant not in d or set(d[variant]) != set(names):
                    row += f" {'(missing)':>33s}"
                    continue
                mean = st.fmean(d[variant][n] for n in names)
                if variant == "default":
                    row += f" {mean:11.1f}"
                    continue
                ratios = [max(d[variant][n], 1e-6) / max(base[n], 1e-6) for n in names]
                better, worse = sum(r < 0.95 for r in ratios), sum(r > 1.05 for r in ratios)
                row += f" {mean:11.1f} {100 * (gmean_ratio(d[variant], base, names) - 1):+6.1f}% {better:6d}/{worse:<6d} |"
            print(row.rstrip(" |"))
        print("\ndirect comparisons (first minus second, mean over problems, 95% bootstrap interval):")
        for variant in ("", "_retest"):
            for a, b in PAIRS:
                a_, b_ = a + variant, (b + variant if b != "default" else "default")
                if a_ not in d or b_ not in d:
                    continue
                diffs = [d[a_][n] - d[b_][n] for n in names]
                lo, hi = bootstrap(diffs)
                verdict = "first better" if hi < 0 else "second better" if lo > 0 else "no clear difference"
                print(f"  {a_:20s} - {b_:20s} {st.fmean(diffs):+8.2f}  [{lo:+8.2f}, {hi:+8.2f}]  {verdict}")
        for key, label in ((0, "application"), (1, "variable type")):
            groups = defaultdict(list)
            for n in names:
                groups[info[n][key]].append(n)
            print(f"\nchange against the defaults per {label} (geometric mean, retest choices):")
            present = [m for m in METHODS if m + "_retest" in d]
            print(f"{'group':22s} {'n':>3s}" + "".join(f"{m[:10]:>11s}" for m in present))
            for g in sorted(groups):
                ns = groups[g]
                cells = "".join(f"{100 * (gmean_ratio(d[m + '_retest'], base, ns) - 1):+10.1f}%" for m in present)
                print(f"{g:22s} {len(ns):3d}{cells}")


if __name__ == "__main__":
    main()
