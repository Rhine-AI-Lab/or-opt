"""Figures for results/SUMMARY.md and results/README.md.

    .venv/bin/python scripts/lab_experiments/plot_results.py [--out results/figures]

Every figure states the task, the instance set, the time limit, the objective the
agent was tuned on and the seeds shown. Conventions used throughout:

- "seed" = Gurobi's Seed parameter (the solver's random seed), not an LLM seed.
  Each configuration is solved 5 times, with Seed = 0..4.
- The iterative agent ran its probes with Seed 0, so seed 0 is "in sample"; seeds
  1-4 were never seen by it ("out of sample"). Unless a panel says otherwise,
  numbers are per-instance means over seeds 1-4, then averaged over instances.
- All metrics are lower-is-better; "change" = (method - default) / default, so
  negative = better than default.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from gurobi_steer.metrics import all_scores  # noqa: E402
from gurobi_steer.pdi import gap  # noqa: E402

RUNS = ROOT / "runs"
OOS = (1, 2, 3, 4)
COLOURS = {"default": "#7f7f7f", "single-shot": "#d62728", "iterative": "#1f77b4"}
SETUP = "Gurobi 11.0.1, 1 thread"
SEED_NOTE = ("seed = Gurobi's random seed (Seed parameter); the iterative agent probed on seed 0, "
             "so seeds 1–4 are unseen. Lower is better; change < 0 = better than default.")
METRIC_LABELS = {
    "pdi": "PDI, stated definition (s)",
    "pdi_recorded": "PDI over recorded points, GRIMIP's (s)",
    "quality": "final primal gap to optimum",
    "runtime": "time to proven optimality, PAR2 (s)",
}

# Each task: instances, limit, reference file, default run and the agent runs (label -> (objective, run dir)).
TASKS = {
    "lb": dict(
        title="ML4CO Load Balancing, 100 test instances, 300 s",
        default=RUNS / "lb_test_default/results", reference=None,
        runs={"single-shot": ("pdi", RUNS / "lb_test_agent_single/eval"),
              "iterative": ("pdi", RUNS / "lb_test_agent_iterative/eval")}),
    "hard": dict(
        title="MIPLIB 2017 hard, 95 instances with a published optimum, 300 s",
        default=RUNS / "miplib_hard_default/results", reference=ROOT / "benchmarks/miplib2017/hard_reference.json",
        runs={"single-shot, tuned for quality": ("quality", RUNS / "miplib_hard_single_quality/eval"),
              "iterative, tuned for quality": ("quality", RUNS / "miplib_hard_iterative_quality/eval"),
              "single-shot, tuned for PDI": ("pdi", RUNS / "miplib_hard_single_pdi/eval"),
              "iterative, tuned for PDI": ("pdi", RUNS / "miplib_hard_iterative_pdi/eval")}),
    "easy": dict(
        title="MIPLIB 2017 easy, 100 instances default solves in 10–300 s, 600 s limit",
        default=RUNS / "miplib_easy_default/results", reference=ROOT / "benchmarks/miplib2017/easy_reference.json",
        runs={"single-shot": ("runtime", RUNS / "miplib_easy_single_runtime/eval"),
              "iterative": ("runtime", RUNS / "miplib_easy_iterative_runtime/eval")}),
}
GRIMIP_PDI = {"lb": 45.6, "hard": 12.7}  # reported PDI improvement over default (%)


def colour(label: str) -> str:
    return COLOURS["iterative" if label.startswith("iterative") else "single-shot" if label.startswith("single") else "default"]


_cache: dict = {}


def load(run_dir: Path, reference: Path | None) -> dict[str, dict[int, dict]]:
    """instance -> seed -> metric -> value."""
    key = (run_dir, reference)
    if key not in _cache:
        ref = json.loads(reference.read_text()) if reference else None
        out: dict[str, dict[int, dict]] = collections.defaultdict(dict)
        for f in sorted(run_dir.glob("*__s*.json")):
            if f.name.endswith(".spec.json"):
                continue
            name, seed = f.stem.rsplit("__s", 1)
            out[name][int(seed)] = all_scores(json.loads(f.read_text()), ref[name] if ref else None)
        _cache[key] = out
    return _cache[key]


def means(data: dict, metric: str, seeds=OOS) -> dict[str, float]:
    return {n: float(np.mean([v[metric] for s, v in by.items() if s in seeds])) for n, by in data.items()
            if any(s in seeds for s in by)}


def bootstrap_ci(values, n=10000, seed=0):
    rng = np.random.default_rng(seed)
    values = np.asarray(values)
    return np.percentile(values[rng.integers(0, len(values), (n, len(values)))].mean(axis=1), [2.5, 97.5])


def change(task: str, label: str, metric: str, seeds=OOS) -> float:
    t = TASKS[task]
    base = means(load(t["default"], t["reference"]), metric, seeds)
    m = means(load(t["runs"][label][1], t["reference"]), metric, seeds)
    common = sorted(set(base) & set(m))
    b = np.mean([base[i] for i in common])
    return (np.mean([m[i] for i in common]) - b) / b * 100


def bar_panel(ax, task: str, metric: str, labels: list[str], title: str) -> None:
    t = TASKS[task]
    base = means(load(t["default"], t["reference"]), metric)
    names = ["default", *labels]
    vals = [base] + [means(load(t["runs"][l][1], t["reference"]), metric) for l in labels]
    mean = [np.mean(list(v.values())) for v in vals]
    ci = [bootstrap_ci(list(v.values())) for v in vals]
    err = np.array([[m - lo, hi - m] for m, (lo, hi) in zip(mean, ci)]).T
    x = np.arange(len(names))
    ax.bar(x, mean, yerr=err, capsize=4, color=[colour(n) for n in names])
    for i, m in enumerate(mean):
        text = f"{m:.3g}" if i == 0 else f"{m:.3g}\n({(m - mean[0]) / mean[0] * 100:+.1f}%)"
        ax.text(i, m * 0.5, text, ha="center", color="white", fontweight="bold", fontsize=9)
    ax.set_xticks(x, [n.replace(", ", ",\n") for n in names], fontsize=8)
    ax.set_ylabel(f"{METRIC_LABELS[metric]}\nmean over instances")
    ax.set_title(title, fontsize=10)


def caption(fig, text: str, y: float = 0.005) -> None:
    fig.text(0.5, y, text, ha="center", va="bottom", fontsize=8, color="#444444", wrap=True)


def fig_overview(out: Path) -> None:
    panels = [
        ("lb", "pdi_recorded", ["single-shot", "iterative"],
         "Load Balancing (100 inst., 300 s)\ntuned for PDI → PDI over recorded points"),
        ("hard", "quality", ["single-shot, tuned for quality", "iterative, tuned for quality"],
         "MIPLIB hard (95 inst., 300 s)\ntuned for quality → final primal gap"),
        ("hard", "pdi_recorded", ["single-shot, tuned for PDI", "iterative, tuned for PDI"],
         "MIPLIB hard (95 inst., 300 s)\ntuned for PDI → PDI over recorded points"),
        ("easy", "runtime", ["single-shot", "iterative"],
         "MIPLIB easy (100 inst., 600 s)\ntuned for runtime → time to optimality"),
    ]
    fig, axes = plt.subplots(1, 4, figsize=(18, 5.2))
    for ax, (task, metric, labels, title) in zip(axes, panels):
        bar_panel(ax, task, metric, [l for l in labels], title)
    fig.suptitle(f"All experiments: default Gurobi vs the agent's submitted configuration — {SETUP}; "
                 "mean over seeds 1–4 (unseen by the agent) ± 95% bootstrap CI over instances", fontsize=11)
    caption(fig, SEED_NOTE)
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    fig.savefig(out / "overview.png", dpi=150)
    plt.close(fig)


def fig_seed_overfitting(out: Path) -> None:
    rows = [("Load Balancing\ntuned for PDI → PDI (GRIMIP's)", "lb", "iterative", "pdi_recorded"),
            ("MIPLIB hard\ntuned for PDI → PDI (GRIMIP's)", "hard", "iterative, tuned for PDI", "pdi_recorded"),
            ("MIPLIB hard\ntuned for quality → primal gap", "hard", "iterative, tuned for quality", "quality"),
            ("MIPLIB easy\ntuned for runtime → time to optimality", "easy", "iterative", "runtime")]
    y = np.arange(len(rows))
    seed0 = [change(t, l, m, seeds=(0,)) for _, t, l, m in rows]
    oos = [change(t, l, m) for _, t, l, m in rows]
    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.barh(y - 0.2, seed0, height=0.38, color="#9ecae1", label="seed 0 (the seed the agent probed on)")
    ax.barh(y + 0.2, oos, height=0.38, color=COLOURS["iterative"], label="seeds 1–4 (unseen)")
    for yi, (_, task, _, metric) in enumerate(rows):
        if task in GRIMIP_PDI and metric == "pdi_recorded":
            ax.plot(-GRIMIP_PDI[task], yi, marker="D", color="black", ms=7,
                    label="GRIMIP paper (seeds not stated)" if yi == 0 else None)
    for yi, (a, b) in enumerate(zip(seed0, oos)):
        ax.text(a - 1, yi - 0.2, f"{a:+.1f}%", va="center", ha="right" if a < 0 else "left", fontsize=8)
        ax.text(b - 1 if b < 0 else b + 1, yi + 0.2, f"{b:+.1f}%", va="center", ha="right" if b < 0 else "left", fontsize=8)
    ax.axvline(0, color="black", lw=0.8)
    ax.set_yticks(y, [r[0] for r in rows], fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(-60, 45)
    ax.set_xlabel("change vs default (%), negative = better")
    ax.set_title("Iterative agent: gain on the probed seed vs on unseen seeds (seed overfitting)\n"
                 f"{SETUP}; same submitted configuration evaluated on Gurobi seeds 0–4", fontsize=10)
    ax.legend(fontsize=8, loc="upper right")
    caption(fig, "seed = Gurobi's random seed. The agent chose its configuration from ~30 probes on seed 0; the "
                 "difference between the two bars is mostly luck on that seed.")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(out / "seed_overfitting.png", dpi=150)
    plt.close(fig)


def scatter_panel(ax, task: str, labels: list[str], metric: str, title: str, floor: float | None = None) -> None:
    t = TASKS[task]
    base = means(load(t["default"], t["reference"]), metric)
    lo, hi = np.inf, -np.inf
    for label in labels:
        m = means(load(t["runs"][label][1], t["reference"]), metric)
        inst = sorted(set(m) & set(base))
        x = np.array([base[i] for i in inst])
        y = np.array([m[i] for i in inst])
        if floor is not None:
            x, y = np.maximum(x, floor), np.maximum(y, floor)
        ax.scatter(x, y, s=16, alpha=0.7, color=colour(label),
                   label=f"{label}: better on {np.mean(y < x):.0%}, worse on {np.mean(y > x):.0%}")
        lo, hi = min(lo, x.min(), y.min()), max(hi, x.max(), y.max())
    ax.plot([lo, hi], [lo, hi], "k--", lw=0.8)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel(f"default: {METRIC_LABELS[metric]}")
    ax.set_ylabel(f"agent: {METRIC_LABELS[metric]}")
    ax.set_title(title, fontsize=10)
    ax.legend(fontsize=7)


def fig_per_instance(out: Path) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(13, 11))
    scatter_panel(axes[0, 0], "lb", ["single-shot", "iterative"], "pdi_recorded",
                  "Load Balancing (100 inst., 300 s), tuned for PDI\nPDI over recorded points")
    scatter_panel(axes[0, 1], "hard", ["single-shot, tuned for quality", "iterative, tuned for quality"], "quality",
                  "MIPLIB hard (95 inst., 300 s), tuned for quality\nfinal primal gap (values < 1e-4 shown at 1e-4)",
                  floor=1e-4)
    scatter_panel(axes[1, 0], "hard", ["single-shot, tuned for PDI", "iterative, tuned for PDI"], "pdi_recorded",
                  "MIPLIB hard (95 inst., 300 s), tuned for PDI\nPDI over recorded points (values < 0.1 shown at 0.1)",
                  floor=0.1)
    scatter_panel(axes[1, 1], "easy", ["single-shot", "iterative"], "runtime",
                  "MIPLIB easy (100 inst., 600 s), tuned for runtime\ntime to optimality, PAR2 (unsolved = 1200 s)")
    fig.suptitle(f"Per instance: one point per instance, value = mean over seeds 1–4; below the diagonal = agent "
                 f"better than default ({SETUP})", fontsize=11)
    caption(fig, SEED_NOTE)
    fig.tight_layout(rect=(0, 0.03, 1, 0.97))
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
    grid = np.linspace(0, 300.0, 601)
    sets = [("lb", ["default", "single-shot", "iterative"], "Load Balancing (100 inst.), tuned for PDI"),
            ("hard", ["default", "single-shot, tuned for PDI", "iterative, tuned for PDI"],
             "MIPLIB hard (95 inst.), tuned for PDI")]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    for ax, (task, labels, title) in zip(axes, sets):
        t = TASKS[task]
        for label in labels:
            run = t["default"] if label == "default" else t["runs"][label][1]
            curves = [gap_curve(json.load(open(f))["trajectory"], grid) for f in run.glob("*__s*.json")
                      if not f.name.endswith(".spec.json") and int(f.stem.rsplit("__s", 1)[1]) in OOS]
            ax.plot(grid, np.mean(curves, axis=0), color=colour(label), label=f"{label} ({len(curves)} runs)")
        ax.set_yscale("log")
        ax.set_xlabel("time (s)")
        ax.set_ylabel("mean primal-dual gap (log scale)")
        ax.set_title(f"{title}\nmean gap over all runs on seeds 1–4; area under curve = stated PDI", fontsize=10)
        ax.legend(fontsize=8)
    fig.suptitle(f"Gap over the 300 s run ({SETUP}); gap = min(1, |primal − dual| / |primal|), 1 before the first "
                 "solution", fontsize=11)
    caption(fig, SEED_NOTE)
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    fig.savefig(out / "gap_over_time.png", dpi=150)
    plt.close(fig)


def fig_search(out: Path) -> None:
    sets = [("lb", "iterative", "lb_test_agent_iterative", "pdi", "Load Balancing, tuned for PDI (stated)"),
            ("hard", "iterative, tuned for quality", "miplib_hard_iterative_quality", "quality",
             "MIPLIB hard, tuned for quality"),
            ("hard", "iterative, tuned for PDI", "miplib_hard_iterative_pdi", "pdi", "MIPLIB hard, tuned for PDI (stated)"),
            ("easy", "iterative", "miplib_easy_iterative_runtime", "runtime", "MIPLIB easy, tuned for runtime")]
    fig, axes = plt.subplots(2, 4, figsize=(19, 8.5))
    for col, (task, label, run, metric, title) in enumerate(sets):
        t = TASKS[task]
        d0 = means(load(t["default"], t["reference"]), metric, seeds=(0,))
        oos_b, oos_m = means(load(t["default"], t["reference"]), metric), means(load(t["runs"][label][1], t["reference"]), metric)
        episodes = [json.load(open(f)) for f in sorted((RUNS / run / "episodes").glob("*/episode.json"))]
        episodes = [e for e in episodes if e["probes"] and d0.get(e["instance"], 0) > 0]
        max_k = max(len(e["probes"]) for e in episodes)
        ratios = np.full((len(episodes), max_k), np.nan)
        for i, e in enumerate(episodes):
            best = np.minimum.accumulate([p.get("score", p["pdi"]) for p in e["probes"]]) / d0[e["instance"]]
            ratios[i, :len(best)] = best
            ratios[i, len(best):] = best[-1]
        k = np.arange(1, max_k + 1)
        ax = axes[0, col]
        ax.plot(k, np.median(ratios, axis=0), color=COLOURS["iterative"], label="best probe so far (seed 0), median")
        ax.fill_between(k, *np.percentile(ratios, [25, 75], axis=0), color=COLOURS["iterative"], alpha=0.2,
                        label="interquartile range")
        r = [oos_m[e["instance"]] / oos_b[e["instance"]] for e in episodes if oos_b.get(e["instance"], 0) > 0 and e["instance"] in oos_m]
        ax.axhline(np.median(r), color="black", ls="--", label=f"submitted config, seeds 1–4, median ({np.median(r):.2f})")
        ax.axhline(1.0, color=COLOURS["default"], lw=0.8, label="default")
        ax.set_xlabel("probes used")
        ax.set_ylabel("score / default score (seed 0)")
        ax.set_title(f"{title}\n(instances where default scores > 0 on seed 0: {len(episodes)})", fontsize=10)
        ax.legend(fontsize=7)
        ax = axes[1, col]
        ax.hist([len(e["probes"]) for e in episodes], bins=range(0, 52, 2), color=COLOURS["iterative"])
        ax.set_xlabel("probes per instance (limit 50)")
        ax.set_ylabel("instances")
    fig.suptitle(f"Iterative search: how the best probe improves (top) and how many probes are used (bottom) "
                 f"({SETUP}; each probe = one full-length solve on seed 0)", fontsize=11)
    caption(fig, "Gap between the blue curve's end and the dashed line = seed-0 overfitting. " + SEED_NOTE)
    fig.tight_layout(rect=(0, 0.03, 1, 0.96))
    fig.savefig(out / "search_progress.png", dpi=150)
    plt.close(fig)


def fig_params(out: Path) -> None:
    sets = [("lb_test_agent_single", "lb_test_agent_iterative", "Load Balancing (100), tuned for PDI"),
            ("miplib_hard_single_quality", "miplib_hard_iterative_quality", "MIPLIB hard (95), tuned for quality"),
            ("miplib_hard_single_pdi", "miplib_hard_iterative_pdi", "MIPLIB hard (95), tuned for PDI"),
            ("miplib_easy_single_runtime", "miplib_easy_iterative_runtime", "MIPLIB easy (100), tuned for runtime")]
    import csv
    fig, axes = plt.subplots(1, 4, figsize=(19, 6.5), sharey=True)
    counts_all = []
    for single, iterative, _ in sets:
        c = {}
        for label, run in (("single-shot", single), ("iterative", iterative)):
            rows = list(csv.DictReader(open(RUNS / run / "summary.csv")))
            cnt = collections.Counter()
            for r in rows:
                cnt.update(json.loads(r["params"]).keys())
            c[label] = {k: v / len(rows) * 100 for k, v in cnt.items()}
        counts_all.append(c)
    names = sorted({n for c in counts_all for d in c.values() for n in d},
                   key=lambda n: -sum(d.get(n, 0) for c in counts_all for d in c.values()))
    y = np.arange(len(names))
    for ax, c, (_, _, title) in zip(axes, counts_all, sets):
        for offset, label in ((-0.2, "single-shot"), (0.2, "iterative")):
            ax.barh(y + offset, [c[label].get(n, 0) for n in names], height=0.4, color=COLOURS[label], label=label)
        ax.set_title(title, fontsize=10)
        ax.set_xlabel("% of instances whose submitted\nconfiguration sets the parameter")
        ax.set_xlim(0, 100)
    axes[0].set_yticks(y, names)
    axes[0].invert_yaxis()
    axes[0].legend()
    fig.suptitle("Which Gurobi parameters the agents change (all other parameters stay at their defaults)", fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(out / "parameters.png", dpi=150)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "results/figures"))
    out = Path(parser.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    for fig in (fig_overview, fig_seed_overfitting, fig_per_instance, fig_gap_over_time, fig_search, fig_params):
        fig(out)
        print("wrote", fig.__name__)


if __name__ == "__main__":
    main()
