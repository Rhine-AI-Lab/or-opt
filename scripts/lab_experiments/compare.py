"""Compare methods against default Gurobi with GRIMIP's metrics.

    python scripts/lab_experiments/compare.py --default runs/lb_test_default \
        --method single=runs/lb_test_agent_single --method iterative=runs/lb_test_agent_iterative

For each PDI definition ('pdi' = gap 1 until the first incumbent, as GRIMIP v2
states; 'pdi_recorded' = recorded points only, which reproduces GRIMIP's
numbers) it reports the mean PDI over instances (each instance averaged over
seeds), the improvement over default (Imp.), the share of instances where the
method's mean is below default's (Eff.), and a 95% bootstrap interval of the
mean per-instance difference. Seeds can be restricted, e.g. to exclude the
probe seed of iterative tuning.

With --reference (scripts/lab_experiments/build_reference.py) it also reports the ttb (time to
the best known objective value, PAR2) and quality (final primal gap to it)
objectives, and always the final optimality gap; see gurobi_steer/metrics.py.
Better/Worse count instances whose mean is strictly below/above default's.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
from collections import defaultdict
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from gurobi_steer.metrics import all_scores  # noqa: E402

GRIMIP_LB = {"Default": 2.72, "Random": 6.00, "SMAC-P": 10.12, "SMAC-I": 1.77, "GPTT": 3.11,
             "LLAMBO": 1.50, "ifBO": 5.84, "TuRBO": 6.40, "GRIMIP": 1.48}


def per_seed(run_dir: Path, reference: dict | None) -> dict[str, dict[int, dict]]:
    """instance -> seed -> metric -> value from result JSONs (results/ or eval/)."""
    out: dict[str, dict[int, dict]] = defaultdict(dict)
    for sub in ("results", "eval"):
        for f in sorted((run_dir / sub).glob("*__s*.json")):
            if f.name.endswith(".spec.json"):
                continue
            name, seed = f.stem.rsplit("__s", 1)
            r = json.loads(f.read_text())
            out[name][int(seed)] = all_scores(r, reference[name] if reference else None)
    return out


def instance_means(data: dict, metric: str, seeds: set[int] | None) -> dict[str, float]:
    means = {}
    for name, by_seed in data.items():
        vals = [v[metric] for s, v in by_seed.items() if seeds is None or s in seeds]
        if vals:
            means[name] = statistics.fmean(vals)
    return means


def bootstrap_ci(diffs: list[float], n: int = 5000, seed: int = 0) -> tuple[float, float]:
    rng = random.Random(seed)
    stats = sorted(statistics.fmean(rng.choices(diffs, k=len(diffs))) for _ in range(n))
    return stats[int(0.025 * n)], stats[int(0.975 * n) - 1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--default", required=True)
    parser.add_argument("--method", action="append", default=[], help="label=run_dir")
    parser.add_argument("--seeds", type=int, nargs="*", default=None, help="restrict to these seeds")
    parser.add_argument("--reference", default=None, help="per-instance reference values for ttb/quality")
    parser.add_argument("--out", default=None, help="optional CSV of per-method rows")
    args = parser.parse_args()
    seeds = set(args.seeds) if args.seeds else None
    reference = json.loads(Path(args.reference).read_text()) if args.reference else None

    default = per_seed(Path(args.default), reference)
    methods = {label: per_seed(Path(path), reference) for label, path in (m.split("=", 1) for m in args.method)}
    rows = []
    for metric in ("pdi", "pdi_recorded", "final_gap", "runtime") + (("ttb", "quality") if reference else ()):
        base = instance_means(default, metric, seeds)
        print(f"\n== {metric}  (seeds: {sorted(seeds) if seeds else 'all'}) ==")
        print(f"{'method':<14}{'n':>4}{'mean':>10}{'Imp.':>9}{'Better':>8}{'Worse':>7}   mean diff vs default [95% CI]")
        print(f"{'default':<14}{len(base):>4}{statistics.fmean(base.values()):>10.4g}")
        for label, data in methods.items():
            means = instance_means(data, metric, seeds)
            common = sorted(set(means) & set(base))
            if not common:
                continue
            m_mean = statistics.fmean(means[i] for i in common)
            b_mean = statistics.fmean(base[i] for i in common)
            diffs = [means[i] - base[i] for i in common]
            lo, hi = bootstrap_ci(diffs)
            eff = sum(d < 0 for d in diffs) / len(diffs)
            worse = sum(d > 0 for d in diffs) / len(diffs)
            imp = (b_mean - m_mean) / b_mean if b_mean else float("nan")
            print(f"{label:<14}{len(common):>4}{m_mean:>10.4g}{imp:>8.1%}{eff:>8.0%}{worse:>7.0%}   {statistics.fmean(diffs):+.4g} [{lo:+.4g}, {hi:+.4g}]  (default on same: {b_mean:.4g})")
            rows.append({"metric": metric, "method": label, "n": len(common), "mean": m_mean,
                         "default_mean": b_mean, "imp": imp, "better": eff, "worse": worse, "diff": statistics.fmean(diffs),
                         "ci_lo": lo, "ci_hi": hi})
    print("\nGRIMIP paper, Load Balancing (their PDI, 100 instances, Gurobi 11.0.1):",
          ", ".join(f"{k} {v}" for k, v in GRIMIP_LB.items()))
    if args.out:
        with open(args.out, "w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
