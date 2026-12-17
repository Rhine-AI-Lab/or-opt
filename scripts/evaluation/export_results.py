"""Export every final-test solve of the batches to one CSV, one row per solve, plus the chosen settings.

    python scripts/evaluation/export_results.py --out results/batches

Reads runs/batches/<batch>/final/<method>/results/*.json and final/choices.csv for every batch listed in
benchmarks/miplib2017/batches and benchmarks/dmiplib/batches. Writes:
- OUT/final_solves.csv: round, track, batch, source, instance, application, variable_type, method, config_id,
  seed, status, runtime, pdi, gap, obj_val, obj_bound, node_count, work, time_limit, score. `score` is the
  track's objective: the PDI on the hard track, the solve time with PAR2 (unsolved = 2 x limit) on the easy track.
- OUT/choices.csv: round, track, batch, instance, method, config_id, params (the setting each method chose).
Round 1 is hard_1-5 and easy_1-5; every other batch is round 2.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "runs" / "batches"
ROUND1 = {f"{t}_{k}" for t in ("hard", "easy") for k in range(1, 6)}
FIELDS = ["round", "track", "batch", "source", "instance", "application", "variable_type", "method", "config_id",
          "seed", "status", "runtime", "pdi", "gap", "obj_val", "obj_bound", "node_count", "work", "time_limit", "score"]


def variable_types() -> dict:
    """Instance -> variable type, counting binaries by their bounds: MIPLIB's own table for MIPLIB problems,
    benchmarks/dmiplib/variable_types.csv (scripts/problems/dmiplib_variable_types.py) for Distributional MIPLIB."""
    types = {}
    for r in csv.DictReader(open(ROOT / "benchmarks/miplib2017/collection_meta.csv")):
        types[r["instance"]] = ("general integer" if float(r["integers"]) > 0 else
                                "binary + continuous" if float(r["continuous"]) > 0 else "pure binary")
    for r in csv.DictReader(open(ROOT / "benchmarks/dmiplib/variable_types.csv")):
        types[r["instance"]] = r["variable_type"]
    return types


def application(instance: str, source: str) -> str:
    if source != "dmiplib":
        return "MIPLIB"
    return "WF_OTS" if instance.startswith("WF_OTS") else instance.split("_")[0]


def batches() -> list[str]:
    files = sorted((ROOT / "benchmarks/miplib2017/batches").glob("*.txt")) + sorted((ROOT / "benchmarks/dmiplib/batches").glob("*.txt"))
    return [f.stem for f in files if (RUNS / f.stem / "final" / "choices.csv").exists()]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "results" / "batches"))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    vtype = variable_types()
    with open(out / "final_solves.csv", "w", newline="") as fs, open(out / "choices.csv", "w", newline="") as fc:
        solves = csv.DictWriter(fs, fieldnames=FIELDS)
        solves.writeheader()
        choices = csv.writer(fc)
        choices.writerow(["round", "track", "batch", "instance", "method", "config_id", "params"])
        for batch in batches():
            final = RUNS / batch / "final"
            rnd = 1 if batch in ROUND1 else 2
            track = "hard" if "hard" in batch else "easy"
            source = "dmiplib" if batch.startswith("dmip") else "miplib"
            config_of = {}
            for row in csv.DictReader(open(final / "choices.csv")):
                config_of[(row["instance"], row["method"])] = row["config_id"]
                choices.writerow([rnd, track, batch, row["instance"], row["method"], row["config_id"], row["params"]])
            for method_dir in sorted(p for p in final.iterdir() if (p / "results").is_dir()):
                method = method_dir.name
                for f in sorted((method_dir / "results").glob("*__s*.json")):
                    if f.name.endswith(".spec.json"):
                        continue
                    instance, seed = f.stem.rsplit("__s", 1)
                    r = json.loads(f.read_text())
                    limit = r["spec"]["time_limit"]
                    solved = r["status"] == 2
                    score = r["pdi"] if track == "hard" else (r["runtime"] if solved else 2 * limit)
                    solves.writerow({
                        "round": rnd, "track": track, "batch": batch, "source": source, "instance": instance,
                        "application": application(instance, source), "variable_type": vtype.get(instance, ""),
                        "method": method, "config_id": config_of.get((instance, method), method),
                        "seed": int(seed), "status": r["status"], "runtime": r["runtime"], "pdi": r["pdi"],
                        "gap": r.get("gap"), "obj_val": r.get("obj_val"), "obj_bound": r.get("obj_bound"),
                        "node_count": r.get("node_count"), "work": r.get("work"), "time_limit": limit, "score": score})
                    n += 1
            print(f"{batch}: done", flush=True)
    print(f"{n} solves -> {out / 'final_solves.csv'}")


if __name__ == "__main__":
    main()
