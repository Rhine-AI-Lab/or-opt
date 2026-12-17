"""Run one fixed Gurobi configuration on a set of MPS instances.

    python scripts/methods/run_config.py --instances 'data/.../*.mps.gz' --seeds 0 1 2 3 4 \
        --out runs/lb_default --gurobi 11.0.1 [--params '{"MIPFocus": 1}']

Writes one result JSON and log per (instance, seed) under OUT/results/ and a
summary CSV at OUT/summary.csv. Existing results are reused.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from gurobi_steer.runner import SolverPool, default_cores  # noqa: E402


def expand_instances(spec: str) -> list[Path]:
    """A glob, or @FILE with one model path per line (relative paths are relative to the repo)."""
    if spec.startswith("@"):
        root = Path(__file__).resolve().parents[2]
        lines = [l.strip() for l in Path(spec[1:]).read_text().splitlines() if l.strip() and not l.startswith("#")]
        return sorted((root / l).resolve() for l in lines)
    return sorted(Path(p).resolve() for p in glob.glob(spec))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--instances", required=True, help="glob of model files, or @FILE listing them")
    parser.add_argument("--seeds", type=int, nargs="+", default=[0])
    parser.add_argument("--time-limit", type=float, default=300.0)
    parser.add_argument("--params", default="{}", help="JSON object of Gurobi parameters")
    parser.add_argument("--gurobi", default="11.0.1", help="Gurobi version (11.0.1 matches GRIMIP)")
    parser.add_argument("--features", action="store_true")
    parser.add_argument("--slots-per-group", type=int, default=2)
    parser.add_argument("--cores", type=int, nargs="*", default=None, help="explicit solver cores (overrides slots)")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    out = Path(args.out).resolve()
    (out / "results").mkdir(parents=True, exist_ok=True)
    params = json.loads(args.params)
    (out / "config.json").write_text(json.dumps(vars(args), indent=1))
    models = expand_instances(args.instances)
    specs = []
    for model in models:
        name = model.name.split(".")[0]
        for seed in args.seeds:
            stem = out / "results" / f"{name}__s{seed}"
            specs.append(dict(
                model=str(model), time_limit=args.time_limit, threads=1, seed=seed, params=params,
                features=args.features, result_file=f"{stem}.json", log_file=f"{stem}.log",
            ))
    pool = SolverPool(args.gurobi, cores=args.cores or default_cores(per_group=args.slots_per_group))
    print(f"{len(specs)} runs on {len(pool.cores)} slots", file=sys.stderr)
    results = pool.run_all(specs, label=out.name)

    with open(out / "summary.csv", "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["instance", "seed", "status", "pdi", "pdi_recorded", "obj_val", "obj_bound", "gap", "runtime", "work", "nodes", "error"])
        for spec, res in zip(specs, results):
            name = Path(spec["model"]).name.split(".")[0]
            if isinstance(res, Exception):
                writer.writerow([name, spec["seed"], "", "", "", "", "", "", "", "", "", str(res)[:200]])
                continue
            writer.writerow([name, spec["seed"], res["status"], res["pdi"], res["pdi_recorded"], res["obj_val"], res["obj_bound"],
                             res["gap"], res["runtime"], res["work"], res["node_count"], ""])
    errors = sum(isinstance(r, Exception) for r in results)
    print(f"done: {len(results) - errors} ok, {errors} errors -> {out / 'summary.csv'}", file=sys.stderr)


if __name__ == "__main__":
    main()
