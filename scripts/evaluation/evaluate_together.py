"""Final test of the defaults and several tuning methods, all run together.

    python scripts/evaluation/evaluate_together.py --instances @benchmarks/miplib2017/easy_pilot.txt --time-limit 600 \
        --method llm_3seeds=runs/llm_3seeds --method random_3seeds=runs/random_3seeds/runtime --out runs/final

Solves run in separate jobs or at different times are not comparable (different
node, load and cores), so run this once, in one job, after every method has
chosen its configurations. Each --method is label=run_dir, with the same run_dir
as for compare.py: a run_agent.py output, OUT/<objective> of run_search.py or
run_smac.py, or a retest.py output. If the held-out check was used, its decision
is applied.

- Each (instance, configuration, seed) is solved once and shared by every method
  that chose it, so a method that chose the defaults gets exactly their result.
- The defaults are also solved a second time as `default_repeat`: its difference
  from `default` shows how much results change with the same settings and seed.
- Order: for each (instance, seed), all its configurations in random order, with
  these blocks shuffled (--order-seed), so that compared solves run close together.

Layout: OUT/solves/ (the solves; a rerun reuses them), OUT/choices.csv, and
OUT/<label>/results/<instance>__s<seed>.json, read by scripts/lab_experiments/compare.py:

    python scripts/lab_experiments/compare.py --default OUT/default --method repeat=OUT/default_repeat \
        --method llm_3seeds=OUT/llm_3seeds --method random_3seeds=OUT/random_3seeds --seeds 1 2 3 4
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "methods"))

from gurobi_steer.runner import SolverPool, default_cores  # noqa: E402
from run_config import expand_instances  # noqa: E402
from run_smac import GUROBI_DEFAULTS  # noqa: E402

RESERVED = {"default", "default_repeat", "solves"}


def without_defaults(params: dict) -> dict:
    """Drop parameters set to their Gurobi default: {"Cuts": -1} is the same configuration as {}."""
    return {name: value for name, value in params.items() if value != GUROBI_DEFAULTS[name]}


def load_choices(run_dir: Path) -> dict[str, dict]:
    """instance -> the configuration a method chose (after its held-out check, if any)."""
    if (run_dir / "episodes").is_dir():
        choices = {}
        for f in (run_dir / "episodes").glob("*/episode.json"):
            holdout = f.parent / "holdout" / "holdout.json"
            choices[f.parent.name] = (json.loads(holdout.read_text())["params"] if holdout.exists()
                                      else json.loads(f.read_text())["submitted"]["params"])
        return choices
    with open(run_dir / "selection.csv", newline="") as handle:
        return {row["instance"]: json.loads(row.get("final_params") or row["params"]) for row in csv.DictReader(handle)}


def config_id(params: dict) -> str:
    return hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:10] if params else "default"


def solve_order(configs: dict[str, list[str]], seeds: list[int], order_seed: int) -> list[tuple[str, int, str]]:
    """(instance, seed, configuration id) in run order: shuffled (instance, seed) blocks, shuffled inside each."""
    rng = random.Random(order_seed)
    blocks = [(name, seed) for name in sorted(configs) for seed in seeds]
    rng.shuffle(blocks)
    order = []
    for name, seed in blocks:
        ids = sorted(configs[name])
        rng.shuffle(ids)
        order += [(name, seed, cid) for cid in ids]
    return order


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--instances", required=True, help="glob of model files, or @FILE listing them")
    parser.add_argument("--method", action="append", required=True, help="label=run_dir")
    parser.add_argument("--time-limit", type=float, required=True)
    parser.add_argument("--eval-seeds", type=int, nargs="+", default=[1, 2, 3, 4])
    parser.add_argument("--order-seed", type=int, default=0, help="seed of the random solve order")
    parser.add_argument("--gurobi", default="11.0.1")
    parser.add_argument("--slots-per-group", type=int, default=2)
    parser.add_argument("--cores", type=int, nargs="*", default=None, help="explicit solver cores (overrides slots)")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    out = Path(args.out).resolve()
    models = {m.name.split(".")[0]: m for m in expand_instances(args.instances)}
    if not models:
        parser.error(f"no instances match {args.instances}")
    chosen: dict[str, dict[str, dict]] = {}
    for item in args.method:
        label, _, run_dir = item.partition("=")
        if not re.fullmatch(r"\w[\w-]*", label) or label in RESERVED or label in chosen:
            parser.error(f"bad, reserved or repeated method label: {label!r}")
        chosen[label] = {name: without_defaults(params) for name, params in load_choices(Path(run_dir)).items()}
        if missing := sorted(set(models) - set(chosen[label])):
            parser.error(f"{label} has no chosen configuration for: {', '.join(missing)}")

    params_of: dict[tuple[str, str], dict] = {}
    for name in models:
        params_of[name, "default"] = params_of[name, "default_repeat"] = {}
        for choices in chosen.values():
            params_of[name, config_id(choices[name])] = choices[name]
    configs: dict[str, list[str]] = {}
    for name, cid in params_of:
        configs.setdefault(name, []).append(cid)
    id_of = {label: {name: config_id(choices[name]) for name in models} for label, choices in chosen.items()}
    id_of["default"] = dict.fromkeys(models, "default")
    id_of["default_repeat"] = dict.fromkeys(models, "default_repeat")

    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(json.dumps(vars(args), indent=1))
    with open(out / "choices.csv", "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["instance", "method", "config_id", "params"])
        writer.writerows([name, label, ids[name], json.dumps(params_of[name, ids[name]])]
                         for label, ids in id_of.items() for name in sorted(models))

    def solve_file(name: str, cid: str, seed: int) -> Path:
        return out / "solves" / f"{name}__{cid}__s{seed}.json"

    order = solve_order(configs, args.eval_seeds, args.order_seed)
    specs = [dict(model=str(models[name]), time_limit=args.time_limit, threads=1, seed=seed, params=params_of[name, cid],
                  result_file=str(solve_file(name, cid, seed)), log_file=str(solve_file(name, cid, seed).with_suffix(".log")))
             for name, seed, cid in order]
    pool = SolverPool(args.gurobi, cores=args.cores or default_cores(per_group=args.slots_per_group))
    requested = len(id_of) * len(models) * len(args.eval_seeds)
    print(f"{len(specs)} solves for {requested} results ({len(id_of)} labels x {len(models)} instances x "
          f"{len(args.eval_seeds)} seeds) on {len(pool.cores)} slots", file=sys.stderr)
    results = dict(zip(order, pool.run_all(specs, label=out.name)))

    for label, ids in id_of.items():
        results_dir = out / label / "results"
        shutil.rmtree(results_dir, ignore_errors=True)  # rebuilt from the solves, so no result of an older choice stays
        results_dir.mkdir(parents=True)
        for name in models:
            for seed in args.eval_seeds:
                if not isinstance(results[name, seed, ids[name]], Exception):
                    shutil.copy(solve_file(name, ids[name], seed), results_dir / f"{name}__s{seed}.json")

    failed = {key: res for key, res in results.items() if isinstance(res, Exception)}
    for (name, seed, cid), exc in failed.items():
        print(f"FAILED {name} seed {seed} config {cid}: {str(exc)[-300:]}", file=sys.stderr)
    hosts = Counter(res["host"] for res in results.values() if not isinstance(res, Exception))
    print(f"nodes: {dict(hosts)}", file=sys.stderr)
    if len(hosts) > 1:
        print("WARNING: the solves ran on more than one node, so their times are not directly comparable", file=sys.stderr)
    print(f"done: {len(specs) - len(failed)} ok, {len(failed)} failed -> {out}", file=sys.stderr)
    if failed:
        sys.exit("some solves are missing: rerun the same command before comparing")


if __name__ == "__main__":
    main()
