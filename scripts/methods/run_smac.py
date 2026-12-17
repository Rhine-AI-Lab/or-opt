"""Same-budget SMAC baseline for the iterative agent (protocol A).

    python scripts/methods/run_smac.py --instances @benchmarks/miplib2017/hard_candidates.txt \
        --reference benchmarks/miplib2017/hard_reference.json \
        --match quality=runs/miplib_hard_iterative_quality --match pdi=runs/miplib_hard_iterative_pdi \
        --default-probes runs/miplib_hard_random/probes --out runs/miplib_hard_smac

One SMAC3 search (HPO facade: random forest + EI, deterministic, seed 0) per
objective and instance, with exactly as many probes as the agent used on it
(`--match objective=agent_run`), or `--probes 15 --objective pdi` for a fixed budget. Probes are solves with the evaluation setting
on seed 0; the first one is Gurobi's defaults (SMAC's initial design starts with
the default configuration), like the agent's and random search's. The best probe
(lowest score on seed 0, ties: earliest) is evaluated on `--eval-seeds`; its
seed-0 result is the probe itself and is copied as seed 0.

The space is GRIMIP's 15-parameter pool with Gurobi's defaults as SMAC defaults
(NodeMethod also gets -1 = automatic, its Gurobi default). Unlike GRIMIP and
random search, SMAC may set all 15 parameters at once. Parameters at their
default are not passed to Gurobi, so the default configuration is `{}`.

Searches run in parallel threads sharing the solver pool, longest budgets first;
probes within a search are sequential. A failed probe counts as a probe and is
reported to SMAC as crashed, with the worst possible score (quality 1, pdi =
time limit). Rerunning resumes from cached probe results, but SMAC does not always
propose the same sequence again (seen 2026-11-22): a cached result whose
configuration differs from the new proposal is moved aside (probe_kk.staleN.json)
and the probe is solved again, so no score is attributed to the wrong configuration.

With `--probe-seeds 5 6 7` every probe solves on each seed and SMAC is told the
`--aggregate` of the per-seed scores (a crash on any seed is a crashed trial);
`--holdout-seeds 8` applies the agent's held-out check to the selected configuration
(gurobi_steer/probing.py).

Layout: OUT/<objective>/probes/<instance>/probe_kk.{json,log}, OUT/<objective>/eval/<instance>__s<seed>.json
(read by scripts/lab_experiments/compare.py as a run dir: OUT/<objective>), OUT/<objective>/selection.csv.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import shutil
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ConfigSpace import Categorical, ConfigurationSpace, Float, Integer
from smac import HyperparameterOptimizationFacade, Scenario
from smac.runhistory.dataclasses import TrialValue
from smac.runhistory.enumerations import StatusType

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from gurobi_steer.metrics import PAR_FACTOR  # noqa: E402
from gurobi_steer.params import GRIMIP_POOL, GUROBI_DEFAULTS  # noqa: E402
from gurobi_steer.probing import AGGREGATES, aggregate, check_seeds, holdout_check, probe_specs, run_specs, scores_of, set_aside_stale  # noqa: E402
from gurobi_steer.runner import SolverPool, default_cores  # noqa: E402
from run_config import expand_instances  # noqa: E402
from run_search import agent_budget  # noqa: E402



def config_space(seed: int, space: dict | None = None) -> ConfigurationSpace:
    """The full 15-parameter space, or with `space` (run_narrow.py) only those parameters and values."""
    cs = ConfigurationSpace(seed=seed)
    if space:
        for name, values in space.items():
            default = GUROBI_DEFAULTS[name]
            cs.add(Categorical(name, sorted(set(values) | {default}), default=default))
        return cs
    for name, spec in sorted(GRIMIP_POOL.items()):
        default = GUROBI_DEFAULTS[name]
        if spec.kind is float:
            cs.add(Float(name, (spec.low, spec.high), default=default))
        elif name == "GomoryPasses":
            cs.add(Integer(name, (int(spec.low), int(spec.high)), default=default))
        else:  # coded levels (-1 = automatic, ...): categorical
            choices = sorted(set(range(int(spec.low), int(spec.high) + 1)) | {default})
            cs.add(Categorical(name, choices, default=default))
    return cs


def narrowed_space(args, name: str) -> dict | None:
    """The LLM's space for this instance (run_narrow.py), or None for the full space."""
    if not args.space:
        return None
    f = Path(args.space) / f"{name}.json"
    return json.loads(f.read_text()).get("params") if f.exists() else None


def to_params(config) -> dict:
    """SMAC configuration -> Gurobi parameters, leaving out those at their default."""
    out = {}
    for name, value in dict(config).items():
        value = float(value) if name == "Heuristics" else int(value)
        if name == "Heuristics":
            value = round(value, 3)
        if value != GUROBI_DEFAULTS[name]:
            out[name] = value
    return out


def search(pool, obj, name, model, n, args, out, reference, log_lock):
    probe_dir = out / obj / "probes" / name
    probe_dir.mkdir(parents=True, exist_ok=True)
    ref = reference.get(name) if reference else None

    def specs_for(k, params):
        return probe_specs(model, params, probe_dir / f"probe_{k:02d}", args.probe_seeds, args.time_limit)

    if args.default_probes:  # the default probe on the probe seeds is the same solve for every method
        for spec in specs_for(0, {}):
            dest = Path(spec["result_file"])
            src = Path(args.default_probes) / name / dest.name
            if src.exists() and not dest.exists():
                other = json.loads(src.with_suffix(".spec.json").read_text())
                if other["params"] == {} and other["seed"] == spec["seed"] and other["time_limit"] == args.time_limit:
                    shutil.copy(src, dest)
    if n == 1:  # budget of one probe: the defaults (SMAC needs at least two trials)
        pspecs = specs_for(0, {})
        per_seed = scores_of(run_specs(pool, pspecs), obj, ref)
        if per_seed is None:
            raise RuntimeError(f"{obj}/{name}: the default probe failed")
        return _evaluate(pool, obj, name, n, [(aggregate(per_seed, args.aggregate), 0, pspecs)], args, out, ref)
    # SMAC's model cannot fit an infinite cost; the time objectives score PAR2 when unsolved
    worst = {"quality": 1.0, "pdi": args.time_limit, "runtime": PAR_FACTOR * args.time_limit, "ttb": PAR_FACTOR * args.time_limit}[obj]
    scenario = Scenario(config_space(args.search_seed, narrowed_space(args, name)), deterministic=True, n_trials=n, seed=args.search_seed,
                        crash_cost=worst, output_directory=out / obj / "smac" / name, name=name)
    default = scenario.configspace.get_default_configuration()
    initial = HyperparameterOptimizationFacade.get_initial_design(scenario, additional_configs=[default])
    select = initial.select_configurations  # SMAC appends additional configs after the Sobol points: default first
    initial.select_configurations = lambda: [default] + [c for c in select() if c != default]
    smac = HyperparameterOptimizationFacade(scenario, target_function=lambda config, seed=0: 0.0,
                                            initial_design=initial, overwrite=True, logging_level=40)
    probes = []
    for k in range(n):
        info = smac.ask()
        params = to_params(info.config)
        if k == 0 and params:
            raise RuntimeError(f"{obj}/{name}: SMAC's first configuration is not the default: {params}")
        pspecs = specs_for(k, params)
        for spec in pspecs:
            if (moved := set_aside_stale(spec)) is not None:
                with log_lock:
                    print(f"{obj}/{name} probe {k}: cached result was for another configuration, moved to {moved.name}", file=sys.stderr, flush=True)
        results = run_specs(pool, pspecs)
        per_seed = scores_of(results, obj, ref)
        if per_seed is None:  # crashed / out of memory / killed on some seed: counts as a probe
            smac.tell(info, TrialValue(cost=worst, status=StatusType.CRASHED))
            with log_lock:
                errors = "; ".join(str(r)[-300:] for r in results if isinstance(r, Exception))
                print(f"{obj}/{name} probe {k} failed: {errors}", file=sys.stderr, flush=True)
            continue
        value = aggregate(per_seed, args.aggregate)
        smac.tell(info, TrialValue(cost=value))
        probes.append((value, k, pspecs))
    return _evaluate(pool, obj, name, n, probes, args, out, ref)


def _evaluate(pool, obj, name, n, probes, args, out, ref):
    best, k, pspecs = min(probes, key=lambda p: (p[0], p[1]))
    params = pspecs[0]["params"]
    row = dict(objective=obj, instance=name, n_probes=n, probe_id=k, score_seed0=best, params=json.dumps(params))
    if args.holdout_seeds:
        check = holdout_check(pool, pspecs[0]["model"], params, args.holdout_seeds, obj, ref, args.time_limit,
                              out / obj / "holdout" / name, args.aggregate)
        params = check["params"]
        row.update(holdout_kept=check["kept"], final_params=json.dumps(params))
    eval_dir = out / obj / "eval"
    eval_dir.mkdir(parents=True, exist_ok=True)
    if params == pspecs[0]["params"]:  # the probe solves are this configuration's results on the probe seeds
        for spec in pspecs:
            dest = eval_dir / f"{name}__s{spec['seed']}.json"
            if not dest.exists():
                shutil.copy(spec["result_file"], dest)
    specs = [dict(pspecs[0], seed=seed, params=params, result_file=str(eval_dir / f"{name}__s{seed}.json"),
                  log_file=str(eval_dir / f"{name}__s{seed}.log")) for seed in args.eval_seeds]
    failed = sum(isinstance(r, Exception) for r in run_specs(pool, specs))
    return dict(row, eval_failed=failed)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--instances", required=True)
    parser.add_argument("--match", action="append", default=[], help="objective=agent_run_dir (probe budget per instance)")
    parser.add_argument("--probes", type=int, default=None, help="fixed probe budget per instance, instead of --match")
    parser.add_argument("--objective", default=None, help="objective of a fixed budget")
    parser.add_argument("--reference", default=None)
    parser.add_argument("--default-probes", default=None, help="probes dir of a run whose probe_00 is the default on the probe seed")
    parser.add_argument("--time-limit", type=float, default=300.0)
    parser.add_argument("--probe-seeds", "--probe-seed", dest="probe_seeds", type=int, nargs="+", default=[0])
    parser.add_argument("--aggregate", choices=AGGREGATES, default="mean")
    parser.add_argument("--holdout-seeds", type=int, nargs="*", default=[])
    parser.add_argument("--eval-seeds", type=int, nargs="*", default=[1, 2, 3, 4])
    parser.add_argument("--search-seed", type=int, default=0, help="SMAC's seed")
    parser.add_argument("--slots-per-group", type=int, default=2)
    parser.add_argument("--cores", type=int, nargs="*", default=None)
    parser.add_argument("--gurobi", default="11.0.1")
    parser.add_argument("--space", default=None, help="run_narrow.py output: search only the LLM's space per instance")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    logging.getLogger("smac").setLevel(logging.ERROR)
    if errors := check_seeds(args.probe_seeds, args.holdout_seeds, args.eval_seeds):
        parser.error("; ".join(errors))

    out = Path(args.out).resolve()
    reference = json.loads(Path(args.reference).read_text()) if args.reference else None
    matches = {obj: Path(run).resolve() for obj, run in (m.split("=", 1) for m in args.match)}
    if args.probes is not None:
        if matches or not args.objective:
            parser.error("--probes needs --objective and no --match")
        matches = {args.objective: None}
    elif not matches:
        parser.error("give --match or --probes")
    pool = SolverPool(args.gurobi, cores=args.cores or default_cores(per_group=args.slots_per_group))
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(json.dumps(vars(args), indent=1))

    jobs = []
    for model in expand_instances(args.instances):
        name = model.name.split(".")[0]
        for obj, run in matches.items():
            n = args.probes if run is None else agent_budget(run, name)
            if n is None:
                print(f"skip {obj}/{name}: no finished agent episode", file=sys.stderr)
                continue
            jobs.append((obj, name, model, n))
    jobs.sort(key=lambda j: -j[3])  # longest searches first, so they don't form the tail
    total = sum(j[3] for j in jobs) * len(args.probe_seeds) + len(jobs) * (len(args.eval_seeds) + 2 * len(args.holdout_seeds))
    print(f"{len(jobs)} searches, {total} solves (incl. evaluation) on {len(pool.cores)} slots", file=sys.stderr, flush=True)

    log_lock, done, rows = threading.Lock(), [0], []

    def run_job(job):
        obj, name, model, n = job
        try:
            row = search(pool, obj, name, model, n, args, out, reference, log_lock)
        except Exception as exc:  # one broken search must not stop the others
            with log_lock:
                print(f"[smac] {obj}/{name} FAILED: {exc!r}", file=sys.stderr, flush=True)
            return
        with log_lock:
            done[0] += 1
            rows.append(row)
            print(f"[smac] {done[0]}/{len(jobs)} searches done ({obj}/{name}: probe {row['probe_id']} of {n}, "
                  f"seed-0 score {row['score_seed0']:.4g})", file=sys.stderr, flush=True)

    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        for f in [ex.submit(run_job, j) for j in jobs]:
            f.result()

    for obj in matches:
        sel = sorted((r for r in rows if r["objective"] == obj), key=lambda r: r["instance"])
        if not sel:
            print(f"no finished search for {obj}", file=sys.stderr)
            continue
        with open(out / obj / "selection.csv", "w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(sel[0]))
            writer.writeheader()
            writer.writerows(sel)
    print(f"done: {len(rows)} searches -> {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
