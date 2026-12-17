"""Run on Jed in ~/or-opt: one CSV line per solve of every batch (search, retest and final test).

    ssh jed 'cd ~/or-opt && python3 -' < scripts/jed_read_solves.py | gzip > data/all_solves.csv.gz
"""
import csv
import json
import os
import sys
from multiprocessing import Pool
from pathlib import Path

BATCHES = Path("runs/batches")
FIELDS = ["stage", "batch", "inst", "file", "seed", "params", "status", "runtime", "pdi", "obj", "bound", "gap", "sense",
          "host", "gurobi", "fp_same", "threads", "mtime", "model"]


def folders(objective):
    """Stage -> where its solve files are, inside a batch folder."""
    return {"screen": "screen/probes/*/*.json",
            "random": "random/probes/*/*.json",
            "smac": f"smac/{objective}/probes/*/*.json",
            "narrow": f"narrow/{objective}/probes/*/*.json",
            "llm": "llm/episodes/*/probes/probe_*.json",
            "screen_llm": "screen_llm/episodes/*/probes/probe_*.json",
            "llm_batch": "llm_batch/episodes/*/probes/probe_*.json",
            "retest": "retest/*/solves/*.json",
            "final": "final/solves/*.json"}


def read_solve(job):
    stage, batch, path = job
    try:
        d = json.loads(path.read_text())
    except ValueError:
        return [stage, batch, str(path), "ERR"] + [""] * 12
    spec = d["spec"]
    instance = "" if stage in ("final", "retest") else path.parent.name
    model = spec["model"].split("/")[-1].split(".")[0]
    return [stage, batch, instance, path.stem, spec["seed"], json.dumps(spec["params"], sort_keys=True), d["status"],
            round(d["runtime"], 3), d["pdi"], d.get("obj_val"), d.get("obj_bound"), d.get("gap"), d["model_sense"],
            d["host"], d["gurobi_version"], d["fingerprint_unchanged"], spec["threads"], int(os.path.getmtime(path)), model]


def find_solves():
    jobs = []
    for folder in sorted(BATCHES.iterdir()):
        if folder.name.startswith("smoke"):  # small test runs
            continue
        for stage, pattern in folders("runtime" if "easy" in folder.name else "pdi").items():
            for path in folder.glob(pattern):
                if path.name.endswith(".spec.json") or "stale" in path.name:
                    continue
                batch = f"{folder.name}/{path.parent.parent.name}" if stage == "retest" else folder.name
                jobs.append((stage, batch, path))
    return jobs


if __name__ == "__main__":
    out = csv.writer(sys.stdout)
    out.writerow(FIELDS)
    with Pool(4) as pool:
        out.writerows(pool.imap_unordered(read_solve, find_solves(), chunksize=64))
