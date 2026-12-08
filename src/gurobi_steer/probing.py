"""Multi-seed probes and the held-out seed check, shared by the agent and the search baselines.

A probe is one configuration solved on every probe seed (in parallel); its score is
the aggregate of the per-seed scores. With one probe seed the files and the score
are exactly those of the original single-seed protocol (`probe_kk.json`), so earlier
runs stay valid and cached.

The held-out check is one rule applied after any method has chosen a configuration:
solve it and Gurobi's defaults on the holdout seeds, and keep it only if its
aggregate score is strictly better; otherwise the defaults are evaluated instead.
Holdout seeds must differ from the probe and evaluation seeds.
"""
from __future__ import annotations

import json
import math
import statistics
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .metrics import score

AGGREGATES = ("mean", "gmean")
GMEAN_SHIFT = 10.0  # shifted geometric mean, the usual shift for solve times in seconds


def aggregate(values: list[float], how: str = "mean") -> float:
    if not values:
        raise ValueError("no values to aggregate")
    if how == "mean":
        return statistics.fmean(values)
    if how == "gmean":
        return math.exp(statistics.fmean(math.log(v + GMEAN_SHIFT) for v in values)) - GMEAN_SHIFT
    raise ValueError(f"unknown aggregate {how}")


def seed_files(stem: Path, seeds: list[int]) -> list[Path]:
    """Result files of one probe: `stem.json` for a single seed (original layout), else `stem__s<seed>.json`."""
    seeds = list(seeds)
    if len(seeds) == 1:
        return [stem.with_name(stem.name + ".json")]
    return [stem.with_name(f"{stem.name}__s{s}.json") for s in seeds]


def probe_specs(model: str, params: dict, stem: Path, seeds: list[int], time_limit: float, **extra) -> list[dict]:
    return [dict(model=str(model), time_limit=time_limit, threads=1, seed=seed, params=dict(params),
                 result_file=str(f), log_file=str(f.with_suffix(".log")), **extra)
            for seed, f in zip(seeds, seed_files(stem, seeds))]


def set_aside_stale(spec: dict) -> Path | None:
    """Move a cached result that belongs to a different solve out of the way (for searches that do not replay exactly)."""
    from .runner import check_cached
    f = Path(spec["result_file"])
    if not f.exists():
        return None
    try:
        check_cached(json.loads(f.read_text()).get("spec", {}), spec, f)
        return None
    except RuntimeError:
        k = 0
        while (dest := f.with_name(f"{f.stem}.stale{k}.json")).exists():
            k += 1
        f.rename(dest)
        return dest


def run_specs(pool, specs: list[dict]) -> list:
    """Run specs in parallel on the pool; a failed solve is returned as its exception."""
    def one(spec):
        try:
            return pool.run(spec)
        except Exception as exc:  # noqa: BLE001 - the caller decides what a failure means
            return exc
    if not specs:
        return []
    if len(specs) == 1:
        return [one(specs[0])]
    with ThreadPoolExecutor(max_workers=len(specs)) as ex:
        return list(ex.map(one, specs))


def scores_of(results: list, objective: str, reference: dict | None) -> list[float] | None:
    """Per-seed scores, or None if any seed failed (a probe counts only if every seed solved)."""
    if any(isinstance(r, Exception) for r in results):
        return None
    return [score(r, objective, reference) for r in results]


def holdout_check(pool, model: str, params: dict, seeds: list[int], objective: str, reference: dict | None,
                  time_limit: float, out_dir: Path, how: str = "mean", **extra) -> dict:
    """Keep `params` only if it beats the defaults on the holdout seeds. Results are cached under out_dir."""
    if not seeds:
        raise ValueError("holdout_check needs at least one seed")
    if not params:
        return {"params": {}, "kept": True, "reason": "defaults submitted", "seeds": list(seeds)}
    out_dir = Path(out_dir)
    specs = {name: [dict(s, result_file=str(out_dir / f"{name}__s{s['seed']}.json"),
                         log_file=str(out_dir / f"{name}__s{s['seed']}.log"))
                    for s in probe_specs(model, p, out_dir / name, seeds, time_limit, **extra)]
             for name, p in (("chosen", params), ("default", {}))}
    results = run_specs(pool, specs["chosen"] + specs["default"])
    n = len(seeds)
    chosen, default = scores_of(results[:n], objective, reference), scores_of(results[n:], objective, reference)
    record = {"seeds": list(seeds), "aggregate": how, "candidate": dict(params),
              "chosen_scores": chosen, "default_scores": default}
    if chosen is None:
        kept, reason = False, "the chosen configuration failed on a holdout seed"
    elif default is None:
        kept, reason = True, "the defaults failed on a holdout seed"
    else:
        record["chosen_score"], record["default_score"] = aggregate(chosen, how), aggregate(default, how)
        kept = record["chosen_score"] < record["default_score"]
        reason = "beats the defaults" if kept else "does not beat the defaults"
    record.update(params=dict(params) if kept else {}, kept=kept, reason=reason)
    (out_dir / "holdout.json").write_text(json.dumps(record, indent=1))
    return record


def check_seeds(probe_seeds: list[int], holdout_seeds: list[int], eval_seeds: list[int]) -> list[str]:
    """Errors for seed sets that would leak selection into evaluation."""
    errors = []
    if set(holdout_seeds) & set(probe_seeds):
        errors.append(f"holdout seeds {sorted(set(holdout_seeds) & set(probe_seeds))} are also probe seeds")
    if set(holdout_seeds) & set(eval_seeds):
        errors.append(f"holdout seeds {sorted(set(holdout_seeds) & set(eval_seeds))} are also evaluation seeds")
    if len(set(probe_seeds)) != len(probe_seeds) or len(set(holdout_seeds)) != len(holdout_seeds):
        errors.append("repeated seed")
    return errors
