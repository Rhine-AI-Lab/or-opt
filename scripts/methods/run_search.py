"""Same-budget search baselines for the iterative agent (protocol A).

    python scripts/methods/run_search.py --method random --instances @benchmarks/miplib2017/hard_candidates.txt \
        --reference benchmarks/miplib2017/hard_reference.json \
        --match quality=runs/miplib_hard_iterative_quality --match pdi=runs/miplib_hard_iterative_pdi \
        --out runs/miplib_hard_random

Each instance gets exactly as many probes as the agent used on it (`--match
objective=agent_run`, read from the agent's episode.json). Probes are solves with
the evaluation setting on seed 0, the first one with Gurobi defaults, like the
agent's. For each objective the best probe (lowest score on seed 0) among the
first n probes is selected and evaluated on `--eval-seeds`; the seed-0 result of
the selected configuration is the probe itself and is copied as seed 0.

With `--probes 15 --objective pdi` every instance gets 15 probes instead, without an agent run.

Methods:
- screen: the 9 configurations of params.SCREEN (the defaults first), whatever the budget.
- random: k ~ U{1..6} parameters drawn uniformly from GRIMIP's 15-parameter pool
  (GRIMIP selects at most 6), each set to a uniform value in its range. The
  probes do not depend on the objective, so one probe set serves every --match.

With `--probe-seeds 5 6 7` every probe solves on each seed (probe_kk__s<seed>.json) and
its score is the `--aggregate` over them; `--holdout-seeds 8` keeps the selected
configuration only if it beats the defaults there (OUT/<objective>/holdout/<instance>/),
else the defaults are evaluated, exactly as for the agent (gurobi_steer/probing.py).

Layout: OUT/probes/<instance>/probe_kk.{json,log}, OUT/<objective>/eval/<instance>__s<seed>.json
(read by scripts/lab_experiments/compare.py as a run dir: OUT/<objective>), OUT/<objective>/selection.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from gurobi_steer.params import GRIMIP_POOL, SCREEN  # noqa: E402
from gurobi_steer.probing import AGGREGATES, aggregate, check_seeds, holdout_check, probe_specs, scores_of  # noqa: E402
from gurobi_steer.runner import SolverPool, default_cores  # noqa: E402
from run_config import expand_instances  # noqa: E402

MAX_PARAMS = 6


def random_config(rng: random.Random) -> dict:
    names = rng.sample(sorted(GRIMIP_POOL), rng.randint(1, MAX_PARAMS))
    config = {}
    for name in names:
        spec = GRIMIP_POOL[name]
        config[name] = rng.randint(int(spec.low), int(spec.high)) if spec.kind is int else round(rng.uniform(spec.low, spec.high), 3)
    return config


def random_sequence(name: str, n: int, seed: int) -> list[dict]:
    """Probe configurations for one instance: defaults first, then random ones (deterministic per instance)."""
    rng = random.Random(zlib.crc32(name.encode()) + seed)
    return [{}] + [random_config(rng) for _ in range(n - 1)]


def agent_budget(agent_run: Path, name: str) -> int | None:
    f = agent_run / "episodes" / name / "episode.json"
    return len(json.loads(f.read_text())["probes"]) if f.exists() else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--method", choices=["random", "screen"], required=True)
    parser.add_argument("--instances", required=True)
    parser.add_argument("--match", action="append", default=[], help="objective=agent_run_dir (probe budget per instance)")
    parser.add_argument("--probes", type=int, default=None, help="fixed probe budget per instance, instead of --match")
    parser.add_argument("--objective", default=None, help="objective of a fixed budget (--probes or the screen)")
    parser.add_argument("--reference", default=None)
    parser.add_argument("--time-limit", type=float, default=300.0)
    parser.add_argument("--probe-seeds", "--probe-seed", dest="probe_seeds", type=int, nargs="+", default=[0])
    parser.add_argument("--aggregate", choices=AGGREGATES, default="mean")
    parser.add_argument("--holdout-seeds", type=int, nargs="*", default=[])
    parser.add_argument("--eval-seeds", type=int, nargs="*", default=[1, 2, 3, 4])
    parser.add_argument("--search-seed", type=int, default=0, help="seed of the random configuration sampler")
    parser.add_argument("--slots-per-group", type=int, default=2)
    parser.add_argument("--cores", type=int, nargs="*", default=None)
    parser.add_argument("--gurobi", default="11.0.1")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if errors := check_seeds(args.probe_seeds, args.holdout_seeds, args.eval_seeds):
        parser.error("; ".join(errors))
    out = Path(args.out).resolve()
    reference = json.loads(Path(args.reference).read_text()) if args.reference else None
    matches = {obj: Path(run).resolve() for obj, run in (m.split("=", 1) for m in args.match)}
    fixed = len(SCREEN) if args.method == "screen" else args.probes
    if fixed is not None:
        if matches or not args.objective:
            parser.error("a fixed budget (--probes or the screen) needs --objective and no --match")
        matches = {args.objective: None}
    elif not matches:
        parser.error("give --match or --probes")
    pool = SolverPool(args.gurobi, cores=args.cores or default_cores(per_group=args.slots_per_group))
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(json.dumps(vars(args), indent=1))

    # 1. Probes: as many as the agent used on the instance, the maximum over the matched objectives.
    budgets: dict[str, dict[str, int]] = {}
    specs, models = [], {}
    for model in expand_instances(args.instances):
        name = model.name.split(".")[0]
        per_obj = {obj: fixed if fixed is not None else agent_budget(run, name) for obj, run in matches.items()}
        if any(b is None for b in per_obj.values()):
            print(f"skip {name}: no finished agent episode for {per_obj}", file=sys.stderr)
            continue
        budgets[name], models[name] = per_obj, model
        configs = SCREEN if args.method == "screen" else random_sequence(name, max(per_obj.values()), args.search_seed)
        for k, params in enumerate(configs):
            specs += probe_specs(model, params, out / "probes" / name / f"probe_{k:02d}", args.probe_seeds, args.time_limit)
    print(f"{len(models)} instances, {len(specs)} probe solves on {len(pool.cores)} slots", file=sys.stderr)
    results = pool.run_all(specs, label=f"{out.name}-probes")
    # The solves of one probe are consecutive: group them as (specs, results) per probe, in probe order.
    n_seeds = len(args.probe_seeds)
    probes: dict[str, list] = {}
    for i in range(0, len(specs), n_seeds):
        probes.setdefault(Path(specs[i]["result_file"]).parent.name, []).append((specs[i:i + n_seeds], results[i:i + n_seeds]))

    # 2. Selection per objective among the first n probes, then evaluation on the other seeds.
    eval_specs, selections = [], []
    for obj in matches:
        for name, plist in sorted(probes.items()):
            n = budgets[name][obj]
            ref = reference.get(name) if reference else None
            scored = []
            for k, (pspecs, pres) in enumerate(plist[:n]):
                per_seed = scores_of(pres, obj, ref)
                if per_seed is not None:  # a probe counts only if every seed solved
                    scored.append((aggregate(per_seed, args.aggregate), k, pspecs))
            if not scored:
                continue
            best, k, pspecs = min(scored, key=lambda s: (s[0], s[1]))  # ties: earliest probe (defaults first)
            params = pspecs[0]["params"]
            row = dict(objective=obj, instance=name, n_probes=n, probe_id=k, score_seed0=best, params=json.dumps(params))
            if args.holdout_seeds:
                check = holdout_check(pool, pspecs[0]["model"], params, args.holdout_seeds, obj, ref, args.time_limit,
                                      out / obj / "holdout" / name, args.aggregate)
                params = check["params"]
                row.update(holdout_kept=check["kept"], final_params=json.dumps(params))
            selections.append(row)
            eval_dir = out / obj / "eval"
            eval_dir.mkdir(parents=True, exist_ok=True)
            if params == pspecs[0]["params"]:  # the probe solves are this configuration's results on the probe seeds
                for spec in pspecs:
                    dest = eval_dir / f"{name}__s{spec['seed']}.json"
                    if not dest.exists():
                        shutil.copy(spec["result_file"], dest)
            for seed in args.eval_seeds:
                stem = eval_dir / f"{name}__s{seed}"
                eval_specs.append(dict(model=pspecs[0]["model"], time_limit=args.time_limit, threads=1, seed=seed,
                                       params=params, result_file=f"{stem}.json", log_file=f"{stem}.log"))
    for obj in matches:
        rows = [s for s in selections if s["objective"] == obj]
        with open(out / obj / "selection.csv", "w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    results = pool.run_all(eval_specs, label=f"{out.name}-eval")
    failed = sum(isinstance(r, Exception) for r in results)
    print(f"done: {len(eval_specs)} evaluations, {failed} failed -> {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
