"""Figures for the Load Balancing experiments (results/README.md).

    .venv/bin/python scripts/plot_lb.py [--out results/figures]
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gurobi_steer.pdi import gap  # noqa: E402

RUNS = ROOT / "runs"
METHODS = {  # label -> (summary dir, per-run results dir, colour)
    "default": (RUNS / "lb_test_default", RUNS / "lb_test_default/results", "#7f7f7f"),
    "single-shot": (RUNS / "lb_test_agent_single", RUNS / "lb_test_agent_single/eval", "#d62728"),
    "iterative": (RUNS / "lb_test_agent_iterative", RUNS / "lb_test_agent_iterative/eval", "#1f77b4"),
}
OOS = [1, 2, 3, 4]  # seeds never seen by the iterative agent
METRICS = {"pdi": "PDI (stated definition)", "pdi_recorded": "PDI over recorded points (GRIMIP's)"}
HORIZON = 300.0


def per_instance(metric: str, seeds=OOS) -> dict[str, dict[str, float]]:
    """method -> instance -> mean metric over the given seeds."""
    out = {}
    rows = list(csv.DictReader(open(METHODS["default"][0] / "summary.csv")))
    acc = collections.defaultdict(list)
    for r in rows:
        if int(r["seed"]) in seeds:
            acc[r["instance"]].append(float(r[metric]))
    out["default"] = {k: float(np.mean(v)) for k, v in acc.items()}
    for label in ("single-shot", "iterative"):
        rows = csv.DictReader(open(METHODS[label][0] / "summary.csv"))
        out[label] = {r["instance"]: float(np.mean([float(r[f"{metric}_s{s}"]) for s in seeds])) for r in rows}
    return out


def bootstrap_ci(values, n=10000, seed=0):
    rng = np.random.default_rng(seed)
    values = np.asarray(values)
    means = values[rng.integers(0, len(values), (n, len(values)))].mean(axis=1)
    return np.percentile(means, [2.5, 97.5])


def fig_summary(out: Path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6))
    for ax, (metric, title) in zip(axes[:2], METRICS.items()):
        data = per_instance(metric)
        labels = list(METHODS)
        means = [np.mean(list(data[m].values())) for m in labels]
        cis = [bootstrap_ci(list(data[m].values())) for m in labels]
        err = np.array([[m - lo, hi - m] for m, (lo, hi) in zip(means, cis)]).T
        bars = ax.bar(labels, means, yerr=err, capsize=5, color=[METHODS[m][2] for m in labels])
        for bar, m in zip(bars, means):
            change = (means[0] - m) / means[0] * 100
            text = f"{m:.2f}" + ("" if bar is bars[0] else f"\n({change:+.1f}%)")
            ax.text(bar.get_x() + bar.get_width() / 2, m * 0.5, text, ha="center", color="white", fontweight="bold")
        ax.set_title(f"{title}\nseeds 1–4 (out of sample), mean ± 95% CI")
        ax.set_ylabel("mean PDI (lower is better)")
    # Improvement on GRIMIP's metric: ours (out of sample) vs numbers reported in the paper.
    ax = axes[2]
    data = per_instance("pdi_recorded")
    base = np.mean(list(data["default"].values()))
    ours = {m: (base - np.mean(list(data[m].values()))) / base * 100 for m in ("single-shot", "iterative")}
    paper_default = 2.72
    paper = {"SMAC-I": 1.77, "LLAMBO": 1.50, "GRIMIP": 1.48, "GPTT": 3.11, "Random": 6.00}
    names = [f"ours: {m}" for m in ours] + [f"paper: {m}" for m in paper]
    vals = list(ours.values()) + [(paper_default - v) / paper_default * 100 for v in paper.values()]
    colours = [METHODS[m][2] for m in ours] + ["#bbbbbb"] * len(paper)
    ax.barh(names[::-1], vals[::-1], color=colours[::-1])
    for i, v in enumerate(vals[::-1]):
        ax.text(v + (2 if v >= 0 else -2), i, f"{v:+.1f}%", va="center", ha="left" if v >= 0 else "right")
    ax.axvline(0, color="black", lw=0.8)
    ax.set_xlim(min(vals) - 60, max(vals) + 45)
    ax.set_xlabel("improvement over default, GRIMIP's PDI (%)")
    ax.set_title("vs GRIMIP paper (different hardware;\npaper numbers not necessarily out of sample)")
    fig.tight_layout()
    fig.savefig(out / "summary.png", dpi=150)
    plt.close(fig)


def fig_scatter(out: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 5))
    for ax, (metric, title) in zip(axes, METRICS.items()):
        data = per_instance(metric)
        inst = sorted(data["default"])
        x = np.array([data["default"][i] for i in inst])
        for label in ("single-shot", "iterative"):
            y = np.array([data[label][i] for i in inst])
            ax.scatter(x, y, s=18, alpha=0.75, color=METHODS[label][2],
                       label=f"{label} (better on {np.mean(y <= x):.0%})")
        lo, hi = min(x.min(), 0.8 * x.min()), max(x.max(), 1.2 * x.max())
        ax.plot([lo, hi], [lo, hi], "k--", lw=0.8)
        ax.set_xscale("log")
        ax.set_yscale("log")
        for axis in (ax.xaxis, ax.yaxis):
            axis.set_major_formatter(matplotlib.ticker.ScalarFormatter())
            axis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        ax.set_xlabel("default PDI")
        ax.set_ylabel("method PDI")
        ax.set_title(f"{title}\nper instance, mean over seeds 1–4 (below diagonal = better)")
        ax.legend()
    fig.tight_layout()
    fig.savefig(out / "per_instance.png", dpi=150)
    plt.close(fig)


def gap_curve(trajectory, grid):
    """Primal-dual gap at each grid time (1 before the first incumbent and bound)."""
    g = np.ones_like(grid)
    for t, primal, dual in trajectory:
        if abs(primal) >= 1e99 or abs(dual) >= 1e99:
            continue
        g[grid >= t] = gap(primal, dual)
    return g


def fig_gap_over_time(out: Path) -> None:
    grid = np.linspace(0, HORIZON, 601)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    for label, (_, results, colour) in METHODS.items():
        curves = []
        for f in results.glob("*__s*.json"):
            if f.name.endswith(".spec.json") or int(f.stem.rsplit("__s", 1)[1]) not in OOS:
                continue
            curves.append(gap_curve(json.load(open(f))["trajectory"], grid))
        curves = np.array(curves)
        mean = curves.mean(axis=0)
        for ax in axes:
            ax.plot(grid, mean, color=colour, label=f"{label} (n={len(curves)} runs)")
    axes[0].set_ylabel("mean primal-dual gap")
    axes[0].set_title("Mean gap over time (seeds 1–4)\narea under curve = stated PDI")
    axes[1].set_yscale("log")
    axes[1].set_title("Same, log scale")
    for ax in axes:
        ax.set_xlabel("time (s)")
        ax.legend()
    fig.tight_layout()
    fig.savefig(out / "gap_over_time.png", dpi=150)
    plt.close(fig)


def fig_search(out: Path) -> None:
    default_s0 = {r["instance"]: float(r["pdi"]) for r in csv.DictReader(open(METHODS["default"][0] / "summary.csv"))
                  if r["seed"] == "0"}
    oos = per_instance("pdi")
    episodes = [json.load(open(f)) for f in sorted((RUNS / "lb_test_agent_iterative/episodes").glob("*/episode.json"))]
    max_k = max(len(e["probes"]) for e in episodes)
    ratios = np.full((len(episodes), max_k), np.nan)
    for i, e in enumerate(episodes):
        best = np.minimum.accumulate([p["pdi"] for p in e["probes"]]) / default_s0[e["instance"]]
        ratios[i, :len(best)] = best
        ratios[i, len(best):] = best[-1]  # carry the final best forward once the agent stopped
    k = np.arange(1, max_k + 1)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    ax = axes[0]
    ax.plot(k, np.median(ratios, axis=0), color=METHODS["iterative"][2], label="best probe so far (seed 0), median")
    ax.fill_between(k, *np.percentile(ratios, [25, 75], axis=0), color=METHODS["iterative"][2], alpha=0.2,
                    label="interquartile range")
    oos_ratio = np.median([oos["iterative"][e["instance"]] / oos["default"][e["instance"]] for e in episodes])
    ax.axhline(oos_ratio, color="black", ls="--", label=f"submitted config on seeds 1–4, median ({oos_ratio:.2f})")
    ax.axhline(1.0, color=METHODS["default"][2], lw=0.8, label="default")
    ax.set_xlabel("probes used")
    ax.set_ylabel("PDI / default PDI")
    ax.set_title("Iterative search progress (stated PDI)\ngap between curve and dashed line = seed-0 overfitting")
    ax.legend(fontsize=8)
    ax = axes[1]
    ax.hist([len(e["probes"]) for e in episodes], bins=range(15, 52, 2), color=METHODS["iterative"][2])
    ax.set_xlabel("probes per instance (limit 50)")
    ax.set_ylabel("instances")
    ax.set_title("Probe budget used")
    fig.tight_layout()
    fig.savefig(out / "search_progress.png", dpi=150)
    plt.close(fig)


def fig_params(out: Path) -> None:
    counts = {}
    for label in ("single-shot", "iterative"):
        c = collections.Counter()
        for r in csv.DictReader(open(METHODS[label][0] / "summary.csv")):
            c.update(json.loads(r["params"]).keys())
        counts[label] = c
    names = sorted(set().union(*counts.values()), key=lambda n: -(counts["single-shot"][n] + counts["iterative"][n]))
    y = np.arange(len(names))
    fig, ax = plt.subplots(figsize=(8, 0.32 * len(names) + 1.5))
    for offset, label in ((-0.2, "single-shot"), (0.2, "iterative")):
        ax.barh(y + offset, [counts[label][n] for n in names], height=0.4, color=METHODS[label][2], label=label)
    ax.set_yticks(y, names)
    ax.invert_yaxis()
    ax.set_xlabel("instances whose submitted config sets the parameter (of 100)")
    ax.set_title("Parameters in submitted configurations")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out / "parameters.png", dpi=150)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "results/figures"))
    out = Path(parser.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    for fig in (fig_summary, fig_scatter, fig_gap_over_time, fig_search, fig_params):
        fig(out)
        print("wrote", fig.__name__)


if __name__ == "__main__":
    main()
