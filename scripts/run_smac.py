"""Same-budget SMAC baseline for the iterative agent (protocol A).

    python scripts/run_smac.py --instances @benchmarks/miplib2017/hard_candidates.txt \
        --reference benchmarks/miplib2017/hard_reference.json \
        --match quality=runs/miplib_hard_iterative_quality --match pdi=runs/miplib_hard_iterative_pdi \
        --default-probes runs/miplib_hard_random/probes --out runs/miplib_hard_smac

One SMAC3 search (HPO facade: random forest + EI, deterministic, seed 0) per
objective and instance, with exactly as many probes as the agent used on it
(`--match objective=agent_run`). Probes are solves with the evaluation setting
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
time limit). Rerunning resumes: probe results are cached by file name and SMAC
replays the same sequence.

Layout: OUT/<objective>/probes/<instance>/probe_kk.{json,log}, OUT/<objective>/eval/<instance>__s<seed>.json
(read by scripts/compare.py as a run dir: OUT/<objective>), OUT/<objective>/selection.csv.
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from gurobi_steer.metrics import score  # noqa: E402
from gurobi_steer.params import GRIMIP_POOL  # noqa: E402
from gurobi_steer.runner import SolverPool, default_cores  # noqa: E402
from run_config import expand_instances  # noqa: E402
from run_search import agent_budget  # noqa: E402

# Gurobi 11 defaults of the pool parameters.
GUROBI_DEFAULTS = {"MIPFocus": 0, "Heuristics": 0.05, "Cuts": -1, "Presolve": -1, "Method": -1, "VarBranch": -1,
                   "GomoryPasses": -1, "CoverCuts": -1, "FlowCoverCuts": -1, "MIRCuts": -1, "CliqueCuts": -1,
                   "ZeroHalfCuts": -1, "BranchDir": 0, "Symmetry": -1, "NodeMethod": -1}
assert set(GUROBI_DEFAULTS) == set(GRIMIP_POOL)


def config_space(seed: int) -> ConfigurationSpace:
    cs = ConfigurationSpace(seed=seed)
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
    if args.default_probes:  # the default probe on seed 0 is the same solve for every method
        src = Path(args.default_probes) / name / "probe_00.json"
        if src.exists() and not (probe_dir / "probe_00.json").exists():
            spec = json.loads(src.with_suffix(".spec.json").read_text())
            if spec["params"] == {} and spec["seed"] == args.probe_seed and spec["time_limit"] == args.time_limit:
                shutil.copy(src, probe_dir / "probe_00.json")
    if n == 1:  # budget of one probe: the defaults (SMAC needs at least two trials)
        stem = probe_dir / "probe_00"
        spec = dict(model=str(model), time_limit=args.time_limit, threads=1, seed=args.probe_seed,
                    params={}, result_file=f"{stem}.json", log_file=f"{stem}.log")
        return _evaluate(pool, obj, name, n, [(score(pool.run(spec), obj, reference.get(name) if reference else None), 0, spec)], args, out)
    worst = {"quality": 1.0, "pdi": args.time_limit}[obj]  # SMAC's model cannot fit an infinite cost
    scenario = Scenario(config_space(args.search_seed), deterministic=True, n_trials=n, seed=args.search_seed,
                        crash_cost=worst, output_directory=out / obj / "smac" / name, name=name)
    default = scenario.configspace.get_default_configuration()
    initial = HyperparameterOptimizationFacade.get_initial_design(scenario, additional_configs=[default])
    select = initial.select_configurations  # SMAC appends additional configs after the Sobol points: default first
    initial.select_configurations = lambda: [default] + [c for c in select() if c != default]
    smac = HyperparameterOptimizationFacade(scenario, target_function=lambda config, seed=0: 0.0,
                                            initial_design=initial, overwrite=True, logging_level=40)
    ref = reference.get(name) if reference else None
    probes = []
    for k in range(n):
        info = smac.ask()
        params = to_params(info.config)
        if k == 0 and params:
            raise RuntimeError(f"{obj}/{name}: SMAC's first configuration is not the default: {params}")
        stem = probe_dir / f"probe_{k:02d}"
        spec = dict(model=str(model), time_limit=args.time_limit, threads=1, seed=args.probe_seed,
                    params=params, result_file=f"{stem}.json", log_file=f"{stem}.log")
        try:
            res = pool.run(spec)
            value = score(res, obj, ref)
            smac.tell(info, TrialValue(cost=value))
            probes.append((value, k, spec))
        except Exception as exc:  # crashed / out of memory / killed: counts as a probe
            smac.tell(info, TrialValue(cost=worst, status=StatusType.CRASHED))
            with log_lock:
                print(f"{obj}/{name} probe {k} failed: {exc}", file=sys.stderr, flush=True)
    return _evaluate(pool, obj, name, n, probes, args, out)


def _evaluate(pool, obj, name, n, probes, args, out):
    best, k, spec = min(probes, key=lambda p: (p[0], p[1]))
    eval_dir = out / obj / "eval"
    eval_dir.mkdir(parents=True, exist_ok=True)
    seed0 = eval_dir / f"{name}__s{args.probe_seed}.json"
    if not seed0.exists():
        shutil.copy(spec["result_file"], seed0)
    specs = [dict(spec, seed=seed, result_file=str(eval_dir / f"{name}__s{seed}.json"),
                  log_file=str(eval_dir / f"{name}__s{seed}.log")) for seed in args.eval_seeds]
    with ThreadPoolExecutor(max_workers=len(specs)) as ex:
        failed = sum(isinstance(r, Exception) for r in ex.map(lambda s: _safe(pool.run, s), specs))
    return dict(objective=obj, instance=name, n_probes=n, probe_id=k, score_seed0=best,
                params=json.dumps(spec["params"]), eval_failed=failed)


def _safe(fn, arg):
    try:
        return fn(arg)
    except Exception as exc:
        return exc


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--instances", required=True)
    parser.add_argument("--match", action="append", required=True, help="objective=agent_run_dir (probe budget per instance)")
    parser.add_argument("--reference", default=None)
    parser.add_argument("--default-probes", default=None, help="probes dir of a run whose probe_00 is the default on the probe seed")
    parser.add_argument("--time-limit", type=float, default=300.0)
    parser.add_argument("--probe-seed", type=int, default=0)
    parser.add_argument("--eval-seeds", type=int, nargs="+", default=[1, 2, 3, 4])
    parser.add_argument("--search-seed", type=int, default=0, help="SMAC's seed")
    parser.add_argument("--slots-per-group", type=int, default=2)
    parser.add_argument("--cores", type=int, nargs="*", default=None)
    parser.add_argument("--gurobi", default="11.0.1")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    logging.getLogger("smac").setLevel(logging.ERROR)

    out = Path(args.out).resolve()
    reference = json.loads(Path(args.reference).read_text()) if args.reference else None
    matches = {obj: Path(run).resolve() for obj, run in (m.split("=", 1) for m in args.match)}
    pool = SolverPool(args.gurobi, cores=args.cores or default_cores(per_group=args.slots_per_group))
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(json.dumps(vars(args), indent=1))

    jobs = []
    for model in expand_instances(args.instances):
        name = model.name.split(".")[0]
        for obj, run in matches.items():
            n = agent_budget(run, name)
            if n is None:
                print(f"skip {obj}/{name}: no finished agent episode", file=sys.stderr)
                continue
            jobs.append((obj, name, model, n))
    jobs.sort(key=lambda j: -j[3])  # longest searches first, so they don't form the tail
    total = sum(j[3] for j in jobs) + len(jobs) * len(args.eval_seeds)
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
        with open(out / obj / "selection.csv", "w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(sel[0]))
            writer.writeheader()
            writer.writerows(sel)
    print(f"done: {len(rows)} searches -> {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
