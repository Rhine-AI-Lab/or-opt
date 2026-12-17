"""Numbers of the report that need the raw runs: cost, lost solves, luck on the probe seeds, reruns, control.

    ../.venv/bin/python scripts/run_checks.py > data/run_checks.txt

Reads data/all_solves.csv.gz (every solve on Jed, scripts/jed_read_solves.py), data/llm_runs.csv and results/batches.
"""
import csv
import gzip
import json
import statistics as st
from collections import Counter, defaultdict

from main_tables import EXCLUDED, HERE, METHODS, ROWS, scores

ROUND1 = {f"{t}_{k}" for t in ("hard", "easy") for k in range(1, 6)}
SOLVES = [r for r in csv.DictReader(gzip.open(HERE / "data/all_solves.csv.gz", "rt"))]


def where(batch):
    b = batch.split("/")[0]
    return ("1" if b in ROUND1 else "2"), ("easy" if "easy" in b else "hard")


def score(r, track):
    if track == "hard":
        return float(r["pdi"])
    return float(r["runtime"]) if r["status"] == "2" else 1200.0


for r in SOLVES:
    r["round"], r["track"] = where(r["batch"])
    r["score"] = score(r, r["track"])

probes = defaultdict(lambda: defaultdict(dict))  # (round, track, method, instance) -> probe -> seed -> row
for r in SOLVES:
    if r["stage"] in METHODS:
        probes[(r["round"], r["track"], r["stage"], r["model"])][int(r["file"].split("__")[0].split("_")[1])][r["seed"]] = r

DEFAULTS = {"MIPFocus": 0, "Heuristics": 0.05, "Cuts": -1, "Presolve": -1, "Method": -1, "VarBranch": -1, "GomoryPasses": -1,
            "CoverCuts": -1, "FlowCoverCuts": -1, "MIRCuts": -1, "CliqueCuts": -1, "ZeroHalfCuts": -1, "BranchDir": 0,
            "Symmetry": -1, "NodeMethod": -1}


def clean(text):
    """A setting without the parameters that are at Gurobi's default."""
    return json.dumps({k: v for k, v in sorted(json.loads(text).items()) if v != DEFAULTS[k]})


def main():
    print("versions", Counter(r["gurobi"] for r in SOLVES), "threads", Counter(r["threads"] for r in SOLVES),
          "model unchanged", Counter(r["fp_same"] for r in SOLVES), "statuses", Counter(r["status"] for r in SOLVES))
    print("solves per stage and round", sorted(Counter((r["stage"], r["round"]) for r in SOLVES).items()))
    print("solve hours per stage and round", {k: round(v / 3600) for k, v in sorted(
        (lambda d: [d.__setitem__((r["stage"], r["round"]), d[(r["stage"], r["round"])] + float(r["runtime"])) for r in SOLVES] and d)(defaultdict(float)).items())})

    print("\n### cost per problem")
    llm = defaultdict(list)
    for e in csv.DictReader(open(HERE / "data/llm_runs.csv")):
        llm[(*where(e["batch"]), e["method"])].append(e)
    for rnd in "12":
        for track in ("hard", "easy"):
            for m in METHODS:
                sel = {k: v for k, v in probes.items() if k[:3] == (rnd, track, m)}
                if not sel:
                    continue
                solves = [r for p in sel.values() for s in p.values() for r in s.values()]
                hours = sum(float(r["runtime"]) for r in solves) / 3600
                n = len(sel)
                line = (f"round {rnd} {track} {m:11s} problems {n}  probes/problem {sum(len(p) for p in sel.values()) / n:.1f}  solves {len(solves)}  "
                        f"hours {hours:.0f}  h/problem {hours / n:.2f}  s/solve {3600 * hours / len(solves):.0f}")
                if es := llm.get((rnd, track, m)):
                    line += (f"  LLM min/problem mean {st.fmean(float(e['llm_s']) for e in es) / 60:.1f} median {st.median(float(e['llm_s']) for e in es) / 60:.1f}"
                             f"  early stops {sum(int(e['n_probes']) < 15 for e in es)}/{len(es)}  cut-off replies {sum(int(e['cutoffs']) for e in es)}/{sum(int(e['replies']) for e in es)}")
                print(line)
    for rnd in "12":
        for track in ("hard", "easy"):
            rs = [r for r in SOLVES if r["stage"] == "retest" and r["round"] == rnd and r["track"] == track and r["seed"] in ("8", "9", "10")]
            per = defaultdict(float)
            for r in rs:
                per[r["batch"].split("/")[1]] += float(r["runtime"]) / 3600
            n = len({r["model"] for r in rs})
            print(f"retest hours per problem, round {rnd} {track}:", {m: round(h / n, 2) for m, h in per.items()})

    print("\n### probes with a missing seed")
    for rnd in "12":
        for m in METHODS:
            sel = {k: v for k, v in probes.items() if k[0] == rnd and k[2] == m}
            if sel:
                full = 9 if m == "screen" else 15
                expected = sum(3 * (full if m in ("screen", "random", "smac", "narrow") else len(p)) for p in sel.values())
                got = sum(len(s) for p in sel.values() for s in p.values())
                d0 = [k[3] for k, p in sel.items() if len(p.get(0, {})) < 3]
                print(f"round {rnd} {m:11s} expected {expected} saved {got} missing {expected - got}  problems without full default probe {len(d0)}")

    print("\n### final score of the 3-seed choice / its score on the probe seeds (non-default choices)")
    choice = {(c["round"], c["track"], c["method"], c["instance"]): json.loads(c["params"])
              for c in csv.DictReader(open(HERE.parent / "results/batches/choices.csv"))}
    final = {(rnd, t): scores(rnd, t) for rnd in "12" for t in ("hard", "easy")}
    for rnd in "12":
        for track in ("hard", "easy"):
            for m in METHODS:
                ratios = []
                for n in final[(rnd, track)].get(m, {}):
                    want = choice[(rnd, track, m, n)]
                    if clean(json.dumps(want)) == "{}":
                        continue
                    for p in probes[(rnd, track, m, n)].values():
                        any_row = next(iter(p.values()))
                        if len(p) == 3 and clean(any_row["params"]) == clean(json.dumps(want)):
                            s = st.fmean(r["score"] for r in p.values())
                            if s > 0:
                                ratios.append(final[(rnd, track)][m][n] / s)
                            break
                if ratios:
                    print(f"round {rnd} {track} {m:11s} n={len(ratios)} median {st.median(ratios):.2f}  above 1.5: {sum(x > 1.5 for x in ratios)}")

    print("\n### final solves: node and job of each solve, round 2")
    jobs = [j for j in csv.DictReader(open(HERE / "data/slurm_jobs.csv"), delimiter="|") if j["JobName"].endswith("final") and "smoke" not in j["JobName"]]
    by_batch = defaultdict(Counter)
    for r in SOLVES:
        if r["stage"] == "final":
            by_batch[(r["round"], r["batch"])][r["host"]] += 1
    two = {k: v for k, v in by_batch.items() if len(v) > 1}
    for rnd in "12":
        tot = sum(sum(v.values()) for k, v in by_batch.items() if k[0] == rnd)
        off = sum(sum(v.values()) - max(v.values()) for k, v in by_batch.items() if k[0] == rnd)
        print(f"round {rnd}: {tot} distinct final solves, {off} on a node other than the batch's main node, batches with 2+ nodes {sum(k[0] == rnd for k in two)} of {sum(k[0] == rnd for k in by_batch)}")


if __name__ == "__main__":
    main()
