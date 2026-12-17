"""Select MIPLIB 'easy' instances whose default solve time suits a time-to-optimality experiment.

    python scripts/lab_experiments/miplib_select_easy.py --screen runs/miplib_easy_screen --solu data/raw/miplib2017/miplib2017-v37.solu \
        --min 10 --max 300 --n 100 --out benchmarks/miplib2017/easy_selected.txt

Keeps instances that default Gurobi 11.0.1 (1 thread, seed 0) solved to optimality in [min, max] s with an
objective matching the published optimum (relative 1e-4), then draws a seeded random sample of n.
"""
from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--screen", required=True)
    parser.add_argument("--solu", required=True)
    parser.add_argument("--min", type=float, default=10.0)
    parser.add_argument("--max", type=float, default=300.0)
    parser.add_argument("--n", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    optimum = {p[1]: float(p[2]) for p in (l.split() for l in Path(args.solu).read_text().splitlines())
               if len(p) >= 3 and p[0] == "=opt="}
    rows = list(csv.DictReader(open(Path(args.screen) / "summary.csv")))
    eligible, mismatch, buckets = [], [], {"<min": 0, "in range": 0, ">max/unsolved": 0, "error": 0}
    for r in rows:
        if r["error"] or not r["status"]:
            buckets["error"] += 1
            continue
        solved = r["status"] == "2"
        runtime = float(r["runtime"])
        if not solved or runtime > args.max:
            buckets[">max/unsolved"] += 1
            continue
        if runtime < args.min:
            buckets["<min"] += 1
            continue
        buckets["in range"] += 1
        opt, obj = optimum[r["instance"]], float(r["obj_val"])
        if abs(obj - opt) > 1e-4 * max(1.0, abs(opt)):
            mismatch.append((r["instance"], obj, opt))
            continue
        eligible.append((r["instance"], runtime))
    random.Random(args.seed).shuffle(eligible)
    chosen = sorted(eligible[: args.n])
    with open(args.out, "w") as handle:
        handle.write(f"# MIPLIB 2017 easy, default Gurobi 11.0.1 1-thread solve time in [{args.min:g}, {args.max:g}] s "
                     f"(screen: {args.screen}); {len(chosen)} of {len(eligible)} eligible, random seed {args.seed}\n")
        handle.writelines(f"data/raw/miplib2017/instances/{name}.mps.gz\n" for name, _ in chosen)
    print(buckets, f"objective mismatches: {mismatch}", f"eligible {len(eligible)}, chosen {len(chosen)}", sep="\n")


if __name__ == "__main__":
    main()
