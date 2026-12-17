"""Retest a tuning method's best probes on new seeds and choose a configuration.

    python scripts/evaluation/retest.py --run runs/llm_3seeds --instances @benchmarks/miplib2017/easy_pilot.txt \
        --objective runtime --time-limit 600 --probe-seeds 5 6 7 --retest-seeds 8 9 10 --out runs/llm_retest

Works the same way for every method. --run is a run_agent.py output, or
OUT/<objective> of run_search.py or run_smac.py. For each instance:

1. Score every probe from its saved solves (a probe counts only if every seed solved).
2. Keep the --top best different configurations, not counting the defaults (ties: earliest probe).
3. Solve them and the defaults on the retest seeds.
4. Choose the best aggregate score on those seeds only; the defaults win ties. A
   configuration that fails on any retest seed cannot be chosen.

What the method itself submitted is ignored: the scores decide. Budget: this adds
(--top + 1) solves per retest seed, so give the method that many fewer probe solves.

Layout: OUT/solves/ (a rerun reuses them), OUT/retest.json (all scores) and
OUT/selection.csv, so that OUT can be a --method of evaluate_together.py.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "methods"))

from gurobi_steer.probing import AGGREGATES, aggregate, check_seeds, probe_specs, scores_of, seed_files  # noqa: E402
from gurobi_steer.runner import SolverPool, default_cores  # noqa: E402
from evaluate_together import config_id, solve_order, without_defaults  # noqa: E402
from run_config import expand_instances  # noqa: E402


def find_probes(run: Path, name: str) -> tuple[Path, int | None]:
    """(directory of the instance's probe solves, number of probes that count or None for all)."""
    if (run / "episodes").is_dir():  # run_agent.py
        episode = run / "episodes" / name / "episode.json"
        if not episode.exists():
            raise FileNotFoundError(f"no finished episode for {name} in {run}")
        return episode.parent / "probes", len(json.loads(episode.read_text())["probes"])
    with open(run / "selection.csv", newline="") as handle:
        n_probes = {row["instance"]: int(row["n_probes"]) for row in csv.DictReader(handle)}
    if name not in n_probes:
        raise FileNotFoundError(f"no finished search for {name} in {run}")
    own = run / "probes" / name  # run_smac.py; run_search.py shares its probes between objectives, one level up
    return (own if own.is_dir() else run.parent / "probes" / name), n_probes[name]


def ranked_probes(probe_dir: Path, n: int, seeds: list[int], objective: str, reference: dict | None,
                  time_limit: float, how: str) -> list[dict]:
    """The different non-default configurations among the first n probes, best score first."""
    # Wrong --probe-seeds would otherwise look like failed probes, and the defaults would be chosen.
    saved = [f for f in probe_dir.glob("probe_*.json") if re.fullmatch(r"probe_\d+(__s\d+)?\.json", f.name)]
    used = {json.loads(f.read_text())["spec"]["seed"] for f in saved}
    if n and used != set(seeds):
        raise ValueError(f"{probe_dir}: the saved probes used seeds {sorted(used)}, not {sorted(seeds)}")
    scored = []
    for k in range(n):
        files = seed_files(probe_dir / f"probe_{k:02d}", seeds)
        if not all(f.exists() for f in files):
            continue  # failed on some seed
        solves = [json.loads(f.read_text()) for f in files]
        specs = [s["spec"] for s in solves]
        if [s["seed"] for s in specs] != list(seeds) or any(s["time_limit"] != time_limit for s in specs):
            raise ValueError(f"{files[0]}: probes used other seeds or another time limit")
        if any(s["params"] != specs[0]["params"] for s in specs):
            raise ValueError(f"{files[0]}: the seeds of this probe used different configurations")
        score = aggregate(scores_of(solves, objective, reference), how)
        scored.append({"probe_id": k, "params": without_defaults(specs[0]["params"]), "probe_score": score})
    ranked, seen = [], {config_id({})}
    for probe in sorted(scored, key=lambda p: (p["probe_score"], p["probe_id"])):
        if (cid := config_id(probe["params"])) not in seen:
            seen.add(cid)
            ranked.append({"config_id": cid, **probe})
    return ranked


def choose(candidates: list[dict]) -> dict:
    """Best retest score; candidates start with the defaults, which win ties."""
    return min(candidates, key=lambda c: math.inf if c["retest_score"] is None else c["retest_score"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True, help="finished run of one method")
    parser.add_argument("--instances", required=True, help="glob of model files, or @FILE listing them")
    parser.add_argument("--objective", choices=["runtime", "pdi", "quality"], required=True)
    parser.add_argument("--reference", default=None, help="per-instance reference values (needed for quality)")
    parser.add_argument("--time-limit", type=float, required=True, help="must be the probes' time limit")
    parser.add_argument("--probe-seeds", type=int, nargs="+", required=True, help="all the seeds the probes used")
    parser.add_argument("--retest-seeds", type=int, nargs="+", default=[8, 9, 10])
    parser.add_argument("--eval-seeds", type=int, nargs="+", default=[1, 2, 3, 4],
                        help="final-test seeds, only used to check that they differ from the retest seeds")
    parser.add_argument("--aggregate", choices=AGGREGATES, default="mean")
    parser.add_argument("--top", type=int, default=3, help="number of configurations to retest besides the defaults")
    parser.add_argument("--order-seed", type=int, default=0, help="seed of the random solve order")
    parser.add_argument("--gurobi", default="11.0.1")
    parser.add_argument("--slots-per-group", type=int, default=2)
    parser.add_argument("--cores", type=int, nargs="*", default=None, help="explicit solver cores (overrides slots)")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if errors := check_seeds(args.probe_seeds, args.retest_seeds, args.eval_seeds):
        parser.error("retest seeds (called holdout seeds here): " + "; ".join(errors))
    if args.objective == "quality" and not args.reference:
        parser.error("--objective quality needs --reference")
    reference = json.loads(Path(args.reference).read_text()) if args.reference else {}
    run, out = Path(args.run).resolve(), Path(args.out).resolve()
    models = {m.name.split(".")[0]: m for m in expand_instances(args.instances)}
    if not models:
        parser.error(f"no instances match {args.instances}")

    candidates: dict[str, list[dict]] = {}
    for name in models:
        probe_dir, n = find_probes(run, name)
        ranked = ranked_probes(probe_dir, n, args.probe_seeds, args.objective, reference.get(name), args.time_limit, args.aggregate)
        candidates[name] = [{"config_id": config_id({}), "params": {}}, *ranked[:args.top]]

    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(json.dumps(vars(args), indent=1))
    specs = {}
    for name, model in models.items():
        for c in candidates[name]:
            # One spec per seed: the seed is in the file name even when there is a single retest seed.
            for seed in args.retest_seeds:
                stem = out / "solves" / f"{name}__{c['config_id']}__s{seed}"
                specs[name, seed, c["config_id"]] = probe_specs(model, c["params"], stem, [seed], args.time_limit)[0]
    order = solve_order({name: [c["config_id"] for c in cs] for name, cs in candidates.items()}, args.retest_seeds, args.order_seed)
    pool = SolverPool(args.gurobi, cores=args.cores or default_cores(per_group=args.slots_per_group))
    print(f"{len(order)} retest solves on {len(pool.cores)} slots", file=sys.stderr)
    results = dict(zip(order, pool.run_all([specs[key] for key in order], label=out.name)))
    failures = {key: res for key, res in results.items() if isinstance(res, Exception)}

    report, rows = {}, []
    for name, cs in candidates.items():
        for c in cs:
            solves = [results[name, seed, c["config_id"]] for seed in args.retest_seeds]
            per_seed = scores_of(solves, args.objective, reference.get(name))
            c["retest_seed_scores"] = dict(zip(map(str, args.retest_seeds), per_seed)) if per_seed else None
            c["retest_score"] = aggregate(per_seed, args.aggregate) if per_seed else None
        best = choose(cs)
        report[name] = {"chosen": best["config_id"], "params": best["params"], "candidates": cs}
        rows.append({"instance": name, "config_id": best["config_id"], "retest_score": best["retest_score"],
                     "params": json.dumps(best["params"])})
        print(f"\n{name}")
        for c in cs:
            probe = f"{c['probe_score']:.4g}" if "probe_score" in c else "-"
            retest = "failed" if c["retest_score"] is None else f"{c['retest_score']:.4g}"
            print(f"  {'->' if c is best else '  '} {c['config_id']:<10} probe {probe:>8}  retest {retest:>8}  {json.dumps(c['params'])}")

    (out / "retest.json").write_text(json.dumps(report, indent=1))
    for (name, seed, cid), exc in failures.items():
        print(f"FAILED {name} seed {seed} config {cid}: {str(exc)[-300:]}", file=sys.stderr)
    with open(out / "selection.csv", "w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\ndone: {len(order) - len(failures)} ok, {len(failures)} failed -> {out / 'selection.csv'}", file=sys.stderr)


if __name__ == "__main__":
    main()
