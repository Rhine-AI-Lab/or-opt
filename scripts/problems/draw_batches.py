"""Draw batches of problems at random from a track list, with every variable type in every batch.

    python scripts/problems/draw_batches.py runs/calibration_hard/hard_track.txt --name hard --batches 5 --size 10 \
        --out benchmarks/miplib2017/batches [--exclude benchmarks/miplib2017/easy_pilot.txt]

Within each variable type the problems are shuffled (--seed), keeping at most 2 per MIPLIB group. The types then
take turns, so each batch gets about the same number of each type while they last. Writes OUT/<name>_<k>.txt.
"""
import argparse
import csv
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def variable_type(row: dict) -> str:
    if float(row["integers"]) > 0:
        return "general integer"
    if float(row["continuous"]) > 0:
        return "binary + continuous"
    return "pure binary"


def read_list(path: str) -> list[str]:
    return [l.strip() for l in Path(path).read_text().splitlines() if l.strip() and not l.startswith("#")]


parser = argparse.ArgumentParser()
parser.add_argument("track_list")
parser.add_argument("--name", required=True)
parser.add_argument("--batches", type=int, default=5)
parser.add_argument("--size", type=int, default=10)
parser.add_argument("--seed", type=int, default=0)
parser.add_argument("--exclude", default=None, help="list of problems to leave out (e.g. the pilot problems)")
parser.add_argument("--out", required=True)
args = parser.parse_args()

meta = {row["instance"]: row for row in csv.DictReader(open(ROOT / "benchmarks/miplib2017/collection_meta.csv"))}
excluded = set(read_list(args.exclude)) if args.exclude else set()
paths = [p for p in read_list(args.track_list) if p not in excluded]
name_of = {p: Path(p).name.split(".")[0] for p in paths}

rng = random.Random(args.seed)
queues = {}
for kind in ["pure binary", "binary + continuous", "general integer"]:
    members = sorted(p for p in paths if variable_type(meta[name_of[p]]) == kind)
    rng.shuffle(members)
    kept, per_group = [], {}
    for p in members:
        group = meta[name_of[p]]["group"]
        if group != "–" and per_group.get(group, 0) >= 2:
            continue
        per_group[group] = per_group.get(group, 0) + 1
        kept.append(p)
    queues[kind] = kept
    print(f"{kind}: {len(kept)} usable of {len(members)}")

order = []
while any(queues.values()) and len(order) < args.batches * args.size:
    for kind in queues:
        if queues[kind] and len(order) < args.batches * args.size:
            order.append(queues[kind].pop(0))

out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
for b in range(args.batches):
    batch = order[b * args.size:(b + 1) * args.size]
    if not batch:
        break
    f = out / f"{args.name}_{b + 1}.txt"
    header = f"# {args.name} batch {b + 1}, drawn by scripts/problems/draw_batches.py from {args.track_list} (seed {args.seed})\n"
    f.write_text(header + "".join(p + "\n" for p in batch))
    kinds = [variable_type(meta[name_of[p]]) for p in batch]
    print(f"{f}: {len(batch)} problems, " + ", ".join(f"{k} {kinds.count(k)}" for k in queues))
