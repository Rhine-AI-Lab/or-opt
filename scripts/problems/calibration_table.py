"""Sort calibration runs (defaults, one seed, 300 s for hard or 600 s for easy) into tracks, per variable type.

    python scripts/problems/calibration_table.py runs/calibration_hard/summary.csv

Tracks: "hard" (a solution, not proven optimal in the limit), "easy" (proven optimal in 30 s to the limit),
"too easy" (under 30 s), "no solution" and "failed" (a crash or any other Gurobi status). Writes
hard_track.txt and easy_track.txt next to the summary, one model path per line, for --instances @FILE.
"""
import csv
import sys
from collections import Counter
from pathlib import Path

OPTIMAL, TIME_LIMIT = "2", "9"  # Gurobi status codes


def variable_type(row: dict) -> str:
    if float(row["integers"]) > 0:
        return "general integer"
    if float(row["continuous"]) > 0:
        return "binary + continuous"
    return "pure binary"


def track(run: dict) -> str:
    if run["error"] or not run["status"]:
        return "failed"
    if run["status"] == OPTIMAL:
        runtime = float(run["runtime"])
        return "too easy" if runtime < 30 else "easy"  # optimal within the run's limit (300 s hard, 600 s easy)
    if run["status"] != TIME_LIMIT:
        return "failed"  # e.g. bley_xs1: status 5 (unbounded) after 0.1 s, though it has a solution
    if not run["obj_val"]:
        return "no solution"
    return "hard"


def main() -> None:
    summary = Path(sys.argv[1])
    meta_file = Path(__file__).resolve().parents[2] / "benchmarks/miplib2017/collection_meta.csv"
    meta = {row["instance"]: row for row in csv.DictReader(open(meta_file))}
    runs = list(csv.DictReader(open(summary)))

    counts = Counter()
    lists = {"hard": [], "easy": []}
    for run in runs:
        t = track(run)
        counts[(t, variable_type(meta[run["instance"]]))] += 1
        if t in lists:
            lists[t].append(f"data/raw/miplib2017/instances/{run['instance']}.mps.gz")
        if t == "failed":
            print(f"failed: {run['instance']}: {run['error'][:120]}")

    types = ["pure binary", "binary + continuous", "general integer"]
    print(f"\n{'track':12}" + "".join(f"{t:>22}" for t in types) + f"{'total':>8}")
    for t in ["hard", "easy", "too easy", "no solution", "failed"]:
        row = [counts[(t, v)] for v in types]
        print(f"{t:12}" + "".join(f"{n:>22}" for n in row) + f"{sum(row):>8}")

    for name, paths in lists.items():
        (summary.parent / f"{name}_track.txt").write_text("".join(p + "\n" for p in sorted(paths)))
    print(f"\nwrote {summary.parent / 'hard_track.txt'} and {summary.parent / 'easy_track.txt'}")


if __name__ == "__main__":
    main()
