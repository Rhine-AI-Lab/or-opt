"""Reference values for MIPLIB 2017 instances: the published optimal objective (miplib2017-*.solu).

    python scripts/lab_experiments/miplib_reference.py --solu data/raw/miplib2017/miplib2017-v37.solu \
        --runs runs/miplib_hard_features30 --out benchmarks/miplib2017/reference.json

The objective sense is taken from worker results (`model_sense`). Each entry also
records how far default Gurobi's objective in those runs is from the published
value, as a sanity check of the parsing.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--solu", required=True)
    parser.add_argument("--runs", nargs="+", required=True, help="run dirs with result JSONs (for the model sense)")
    parser.add_argument("--rel-tol", type=float, default=1e-4,
                        help="relative tolerance for 'optimal value reached' (ttb); 1e-4 = Gurobi's default MIPGap")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    optimum = {}
    for line in Path(args.solu).read_text().splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] == "=opt=":
            optimum[parts[1]] = float(parts[2])

    reference = {}
    for run in args.runs:
        for f in sorted(Path(run).glob("results/*__s*.json")):
            name = f.stem.rsplit("__s", 1)[0]
            if name in reference or name not in optimum:
                continue
            r = json.loads(f.read_text())
            if "model_sense" not in r:
                continue
            reference[name] = {"target": optimum[name], "sense": r["model_sense"], "rel_tol": args.rel_tol,
                               "kind": "the proven optimal objective value (published in MIPLIB 2017)",
                               "check_default_obj": r["obj_val"]}
    Path(args.out).write_text(json.dumps(reference, indent=1))
    worse_than_opt = [n for n, v in reference.items() if v["check_default_obj"] is not None
                      and v["sense"] * (v["check_default_obj"] - v["target"]) < -1e-6 * max(1.0, abs(v["target"]))]
    print(f"{len(reference)} references -> {args.out}; default run better than the published optimum "
          f"(should be none beyond tolerance): {worse_than_opt}")


if __name__ == "__main__":
    main()
