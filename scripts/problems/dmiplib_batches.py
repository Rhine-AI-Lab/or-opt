"""Sort the Distributional MIPLIB selection run into tracks and draw batches that mix applications.

    python scripts/problems/dmiplib_batches.py runs/calibration_dmiplib/summary.csv --per-app 8 --out benchmarks/dmiplib/batches

Same track rule as calibration_table.py (defaults, seed 5, 600 s). The application is the first part of the name
(SC_medium_003 -> SC). Within each track, at most --per-app problems per application are kept, drawn at random
(--seed), and the applications take turns, so every batch mixes applications. Writes OUT/dmip_<track>_<k>.txt.
"""
import argparse
import csv
import random
from collections import Counter, defaultdict
from pathlib import Path

from calibration_table import track

ROOT = Path(__file__).resolve().parents[2]

parser = argparse.ArgumentParser()
parser.add_argument("summary")
parser.add_argument("--per-app", type=int, default=8)
parser.add_argument("--size", type=int, default=10)
parser.add_argument("--seed", type=int, default=0)
parser.add_argument("--out", required=True)
args = parser.parse_args()

paths = {Path(l.strip()).name.split(".")[0]: l.strip()
         for l in open(ROOT / "benchmarks/dmiplib/candidates.txt") if l.strip() and not l.startswith("#")}
runs = list(csv.DictReader(open(args.summary)))
counts = Counter()
by_track = defaultdict(lambda: defaultdict(list))
for run in sorted(runs, key=lambda r: r["instance"]):
    t = track(run)
    app = run["instance"].split("_")[0] if not run["instance"].startswith("WF_OTS") else "WF_OTS"
    counts[(app, t)] += 1
    if t in ("hard", "easy"):
        by_track[t][app].append(paths[run["instance"]])

apps = sorted({a for a, _ in counts})
tracks = ["hard", "easy", "too easy", "no solution", "failed"]
print(f"{'application':12}" + "".join(f"{t:>13}" for t in tracks))
for a in apps:
    print(f"{a:12}" + "".join(f"{counts[(a, t)]:>13}" for t in tracks))

rng = random.Random(args.seed)
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
for t in ("hard", "easy"):
    queues = {}
    for a in sorted(by_track[t]):
        members = list(by_track[t][a])
        rng.shuffle(members)
        queues[a] = members[:args.per_app]
    order = []
    while any(queues.values()):
        for a in queues:
            if queues[a]:
                order.append(queues[a].pop(0))
    for b in range(0, len(order), args.size):
        batch = order[b:b + args.size]
        f = out / f"dmip_{t}_{b // args.size + 1}.txt"
        header = f"# Distributional MIPLIB, {t} track, batch {b // args.size + 1}: drawn by scripts/problems/dmiplib_batches.py (seed {args.seed})\n"
        f.write_text(header + "".join(p + "\n" for p in batch))
        mix = Counter(Path(p).name.split("_")[0] for p in batch)
        print(f"{f}: {len(batch)} problems, " + ", ".join(f"{a} {n}" for a, n in sorted(mix.items())))
