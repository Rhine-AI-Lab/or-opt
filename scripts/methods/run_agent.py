"""Run the Gurobi-steering agent on a set of MPS instances, then evaluate its configurations.

    python scripts/methods/run_agent.py --instances 'data/.../*.mps.gz' --features runs/lb_features30_valid \
        --mode single --out runs/lb_agent_single_valid

Each episode writes OUT/episodes/<instance>/{events.jsonl, episode.json, probes/}.
With --eval-seeds, every submitted configuration is then solved for 300 s on
each seed (OUT/eval/), and OUT/summary.csv collects per-instance PDIs.

Seed hygiene (see gurobi_steer/probing.py): `--probe-seeds 5 6 7` makes every probe
solve on three seeds and report their aggregate (`--aggregate`); `--holdout-seeds 8`
then evaluates the submitted configuration only if it beats the defaults on seed 8
(OUT/episodes/<instance>/holdout/), else the defaults. Keep probe and holdout seeds
disjoint from the evaluation seeds, e.g. `--eval-seeds 1 2 3 4`. The defaults
(`--probe-seeds 0`, no holdout) reproduce the original protocol exactly.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import statistics
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from gurobi_steer.agent import LLMConfig, run_episode  # noqa: E402
from gurobi_steer.env import Budget, Episode, Instance  # noqa: E402
from gurobi_steer.events import EventLog  # noqa: E402
from gurobi_steer.metrics import OBJECTIVES, _tol, all_scores  # noqa: E402
from gurobi_steer.probing import AGGREGATES, check_seeds, holdout_check  # noqa: E402
from gurobi_steer.runner import SolverPool, default_cores  # noqa: E402


def expand_instances(spec: str) -> list[Path]:
    """A glob, or @FILE with one model path per line (relative paths are relative to the repo)."""
    if spec.startswith("@"):
        root = Path(__file__).resolve().parents[2]
        lines = [l.strip() for l in Path(spec[1:]).read_text().splitlines() if l.strip() and not l.startswith("#")]
        return sorted((root / l).resolve() for l in lines)
    return sorted(Path(p).resolve() for p in glob.glob(spec))


def load_features(features_dir: Path, name: str) -> dict:
    result = json.loads((features_dir / "results" / f"{name}__s0.json").read_text())
    return {"static": result["static_features"], "dynamic_30s": result["dynamic_features"]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--instances", required=True)
    parser.add_argument("--features", required=True, help="run_config output dir of the 30 s default runs")
    parser.add_argument("--mode", choices=["single", "iterative"], required=True)
    parser.add_argument("--objective", choices=OBJECTIVES, default="pdi")
    parser.add_argument("--reference", default=None, help="JSON of per-instance reference values (build_reference.py)")
    parser.add_argument("--time-limit", type=float, default=300.0, help="probe and evaluation time limit (s)")
    parser.add_argument("--max-turns", type=int, default=None)
    parser.add_argument("--max-probes", type=int, default=50)
    parser.add_argument("--screen", default=None,
                        help="run_search.py --method screen output: its 9 probes are the episode's first probes")
    parser.add_argument("--concurrency", type=int, default=8, help="episodes in parallel")
    parser.add_argument("--parallel-probes", type=int, default=1, help="> 1: the agent may probe this many configurations at once")
    parser.add_argument("--eval-seeds", type=int, nargs="*", default=[0, 1, 2, 3, 4])
    parser.add_argument("--probe-seeds", type=int, nargs="+", default=[0],
                        help="each probe solves the configuration on all of these seeds (default: seed 0 only)")
    parser.add_argument("--aggregate", choices=AGGREGATES, default="mean", help="how per-seed probe scores combine")
    parser.add_argument("--holdout-seeds", type=int, nargs="*", default=[],
                        help="before evaluation, keep the submitted configuration only if it beats the defaults on these seeds")
    parser.add_argument("--no-thinking", action="store_true")
    parser.add_argument("--max-tokens", type=int, default=8192, help="per LLM response, including thinking")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000/v1", help="OpenAI-compatible LLM endpoint")
    parser.add_argument("--model", default=LLMConfig.model, help="model name at the endpoint")
    parser.add_argument("--gurobi", default="11.0.1")
    parser.add_argument("--slots-per-group", type=int, default=2)
    parser.add_argument("--cores", type=int, nargs="*", default=None, help="explicit solver cores (overrides slots)")
    parser.add_argument("--limit", type=int, default=None, help="only the first N instances")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    if errors := check_seeds(args.probe_seeds, args.holdout_seeds, args.eval_seeds):
        parser.error("; ".join(errors))
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(json.dumps(vars(args), indent=1))
    models = expand_instances(args.instances)[: args.limit]
    pool = SolverPool(args.gurobi, cores=args.cores or default_cores(per_group=args.slots_per_group))
    budget = Budget(
        max_turns=args.max_turns or (15 if args.mode == "single" else 120),
        max_probes=0 if args.mode == "single" else args.max_probes,
        probe_time=args.time_limit,
        probe_seeds=tuple(args.probe_seeds),
        aggregate=args.aggregate,
        parallel=args.parallel_probes,
    )
    reference = json.loads(Path(args.reference).read_text()) if args.reference else None
    if args.objective in ("ttb", "quality") and reference is None:
        parser.error(f"--objective {args.objective} needs --reference")
    llm = LLMConfig(thinking=not args.no_thinking, max_tokens=args.max_tokens, base_url=args.base_url, model=args.model)

    def episode(model: Path) -> dict:
        summary = agent_episode(model)
        if args.holdout_seeds:
            summary["holdout"] = holdout(model, summary)
        return summary

    def holdout(model: Path, summary: dict) -> dict:
        name = model.name.split(".")[0]
        ref = reference.get(name) if reference else None
        extra = {}
        if args.objective == "ttb":  # as in the probes: the score is fixed once the target is reached
            extra["best_obj_stop"] = ref["target"] + ref["sense"] * _tol(ref["target"])
        return holdout_check(pool, str(model), summary["submitted"]["params"], args.holdout_seeds, args.objective, ref,
                             args.time_limit, out / "episodes" / name / "holdout", args.aggregate, **extra)

    def agent_episode(model: Path) -> dict:
        name = model.name.split(".")[0]
        ep_dir = out / "episodes" / name
        done = ep_dir / "episode.json"
        if done.exists():
            return json.loads(done.read_text())
        if (ep_dir / "events.jsonl").exists():  # unfinished episode: restart cleanly
            stamp = int((ep_dir / "events.jsonl").stat().st_mtime)
            (ep_dir / "events.jsonl").rename(ep_dir / f"events.aborted.{stamp}.jsonl")
            if (ep_dir / "probes").exists():  # probe results are cached by file name, so they must not be reused
                (ep_dir / "probes").rename(ep_dir / f"probes.aborted.{stamp}")
        instance = Instance(name=name, model_path=model, features=load_features(Path(args.features).resolve(), name))
        ep = Episode(instance=instance, budget=budget, pool=pool, out_dir=ep_dir, log=EventLog(ep_dir / "events.jsonl"),
                     objective=args.objective, reference=reference.get(name) if reference else None)
        try:
            screen_dir = Path(args.screen).resolve() / "probes" / name if args.screen else None
            return run_episode(ep, llm, screen_dir)
        except Exception:
            ep.log.write("error", traceback=traceback.format_exc())
            raise

    with ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        episodes = list(ex.map(lambda m: _safe(episode, m), models))
    ok = [e for e in episodes if isinstance(e, dict)]
    print(f"episodes: {len(ok)} ok, {len(episodes) - len(ok)} failed", file=sys.stderr)

    if not args.eval_seeds:
        return
    specs = []
    for model, ep in zip(models, episodes):
        if not isinstance(ep, dict):
            continue
        name = model.name.split(".")[0]
        for seed in args.eval_seeds:
            stem = out / "eval" / f"{name}__s{seed}"
            specs.append(dict(model=str(model), time_limit=args.time_limit, threads=1, seed=seed, params=final_params(ep),
                              result_file=f"{stem}.json", log_file=f"{stem}.log"))
    results = pool.run_all(specs, label=f"{out.name}-eval")
    metrics = ["pdi", "pdi_recorded", "final_gap", "runtime"] + (["ttb", "quality"] if reference else [])
    by_instance: dict[str, dict] = {}
    for spec, res in zip(specs, results):
        name = Path(spec["model"]).name.split(".")[0]
        by_instance.setdefault(name, {})[spec["seed"]] = (
            None if isinstance(res, Exception) else all_scores(res, reference.get(name) if reference else None))
    with open(out / "summary.csv", "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["instance", "params", "auto_submitted", "turns", "n_probes", "llm_s", "tool_s",
                         *[f"{m}_{s}" for m in metrics for s in [*(f"s{x}" for x in args.eval_seeds), "mean"]],
                         *(["agent_params", "holdout_kept"] if args.holdout_seeds else [])])
        for model, ep in zip(models, episodes):
            if not isinstance(ep, dict):
                continue
            name = model.name.split(".")[0]
            row = [name, json.dumps(final_params(ep)), ep["submitted"]["auto"], ep["turns"],
                   len(ep["probes"]), round(ep["totals"]["llm_s"], 1), round(ep["totals"]["tool_s"], 1)]
            for m in metrics:
                vals = [(by_instance.get(name, {}).get(s) or {}).get(m) for s in args.eval_seeds]
                valid = [v for v in vals if v is not None]
                row += [*vals, statistics.fmean(valid) if valid else None]
            if args.holdout_seeds:
                row += [json.dumps(ep["submitted"]["params"]), ep["holdout"]["kept"]]
            writer.writerow(row)
    print(f"summary -> {out / 'summary.csv'}", file=sys.stderr)


def final_params(ep: dict) -> dict:
    """The configuration that is evaluated: the submitted one, unless the holdout check replaced it by the defaults."""
    return ep["holdout"]["params"] if "holdout" in ep else ep["submitted"]["params"]


def _safe(fn, arg):
    try:
        return fn(arg)
    except Exception as exc:  # noqa: BLE001 - recorded per episode
        print(f"episode failed for {arg}: {exc}", file=sys.stderr)
        return exc


if __name__ == "__main__":
    main()
