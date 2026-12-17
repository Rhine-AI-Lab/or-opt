"""Freeze per-instance reference objective values (best known solution) for the ttb/quality objectives.

    python scripts/lab_experiments/build_reference.py --runs runs/lb_test_default runs/lb_test_agent_single ... \
        --out results/lb_test_reference.json

Scans every result JSON under RUN/results, RUN/eval and RUN/episodes/*/probes and
keeps the best feasible objective per instance. The model sense is read from the
model file. Final gaps of the best run are stored so it is visible which
references are proven optimal.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import gurobipy as gp


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", nargs="+", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    best: dict[str, dict] = {}
    n_runs = 0
    for run in args.runs:
        run = Path(run)
        files = [*run.glob("results/*.json"), *run.glob("eval/*.json"), *run.glob("episodes/*/probes/*.json")]
        for f in files:
            if f.name.endswith(".spec.json"):
                continue
            r = json.loads(f.read_text())
            if r.get("obj_val") is None:
                continue
            n_runs += 1
            model = r["spec"]["model"]
            name = Path(model).name.split(".")[0]
            entry = best.setdefault(name, {"model": model, "values": []})
            entry["values"].append((r["obj_val"], r["obj_bound"], str(f)))

    env = gp.Env(empty=True)
    env.setParam("OutputFlag", 0)
    env.start()
    reference = {}
    for name, entry in sorted(best.items()):
        sense = gp.read(entry["model"], env).ModelSense
        obj, bound, source = min(entry["values"], key=lambda v: sense * v[0])
        best_bound = max(sense * v[1] for v in entry["values"] if v[1] is not None) * sense
        reference[name] = {"target": obj, "sense": sense, "best_bound": best_bound,
                           "proven_optimal": abs(obj - best_bound) <= 1e-6 + 1e-4 * abs(obj),
                           "n_runs": len(entry["values"]), "source": source}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(reference, indent=1))
    proven = sum(v["proven_optimal"] for v in reference.values())
    print(f"{len(reference)} instances from {n_runs} runs; {proven} references proven optimal -> {args.out}")


if __name__ == "__main__":
    main()
