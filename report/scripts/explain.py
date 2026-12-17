"""Where the gains come from: what "screen, then LLM" chooses, and whether solutions or bounds improve.

    ../.venv/bin/python scripts/explain.py > data/explain.txt
"""
import csv
import json
import statistics as st
from collections import Counter, defaultdict

from control import best, finals
from main_tables import EXCLUDED, HERE, METHODS, ROWS, interval, log_ratios, pct, scores
from run_checks import SOLVES, clean, probes

choice = {(c["round"], c["track"], c["method"], c["instance"]): json.loads(clean(c["params"]))
          for c in csv.DictReader(open(HERE.parent / "results/batches/choices.csv"))}
info = {r["instance"]: r for r in ROWS}
sense = {r["model"]: int(float(r["sense"])) for r in SOLVES}

print("### control against screen_llm and screen, as ratios")
for track in ("hard", "easy"):
    d = scores("2", track)
    known = {}
    for n in d["default"]:
        c = best([probes[("2", track, "screen", n)].get(k, {}) for k in range(9)] + [probes[("2", track, "random", n)].get(k, {}) for k in range(1, 7)])
        f = finals[("2", track, n)].get(c, {})
        if len(f) == 8:
            known[n] = st.fmean(f.values())
    ns = sorted(known)
    lr = log_ratios(known, d["default"], ns)
    print(track, len(ns), "control vs defaults %+.1f%% [%+.1f, %+.1f]" % (pct(st.fmean(lr)), *interval(lr, pct)))
    for a in ("screen_llm", "screen"):
        lr = log_ratios(d[a], known, ns)
        diff = [d[a][n] - known[n] for n in ns]
        print(f"   {a} vs control: ratio %+.1f%% [%+.1f, %+.1f]   diff %+.1f [%+.1f, %+.1f]" % (pct(st.fmean(lr)), *interval(lr, pct), st.fmean(diff), *interval(diff)))

print("\n### is the 3-seed choice of screen_llm one of the screen's 9 settings? (round 2)")
for track in ("hard", "easy"):
    c = Counter()
    sizes = defaultdict(list)
    for (r, t, m, n), params in choice.items():
        if r == "2" and t == track and n not in EXCLUDED:
            sizes[m].append(len(params))
            if m == "screen_llm":
                sc = {clean(next(iter(p.values()))["params"]) for p in probes[("2", track, "screen", n)].values() if p}
                c["defaults" if not params else "screen setting" if json.dumps(dict(sorted(params.items()))) in sc else "LLM setting"] += 1
    print(track, dict(c), " mean number of changed parameters:", {m: round(st.fmean(v), 1) for m, v in sizes.items()})

print("\n### parameter values chosen by screen_llm, round 2 hard")
c = Counter(f"{k}={v}" for (r, t, m, n), p in choice.items() if (r, t, m) == ("2", "hard", "screen_llm") and n not in EXCLUDED for k, v in p.items())
print(c.most_common(25))
print("by parameter", Counter(k for (r, t, m, n), p in choice.items() if (r, t, m) == ("2", "hard", "screen_llm") and n not in EXCLUDED for k in p).most_common())
for app in ("WF_OTS", "GISP", "MVC", "IP", "EXAM"):
    for m in ("screen", "screen_llm", "smac"):
        print(app, m, [p for (r, t, mm, n), p in sorted(choice.items(), key=lambda x: x[0]) if (r, t, mm) == ("2", "hard", m) and info[n]["application"] == app])

print("\n### final solution and bound, relative to the best solution of any final solve of the problem (hard, round 2)")
rows = defaultdict(list)
for r in ROWS:
    if r["round"] == "2" and r["track"] == "hard" and r["instance"] not in EXCLUDED:
        rows[r["instance"]].append(r)
prim, dual = defaultdict(dict), defaultdict(dict)
for n, rs in rows.items():
    s = sense[n]
    ref = min(s * float(r["obj_val"]) for r in rs if r["obj_val"])
    scale = max(abs(ref), 1e-9)
    for m in ["default"] + METHODS:
        sel = [r for r in rs if r["method"] == m]
        prim[m][n] = st.fmean(min(1, (s * float(r["obj_val"]) - ref) / scale) if r["obj_val"] else 1 for r in sel)
        dual[m][n] = st.fmean(min(1, max(0, (ref - s * float(r["obj_bound"])) / scale)) if r["obj_bound"] and abs(float(r["obj_bound"])) < 1e99 else 1 for r in sel)
for m in ["default"] + METHODS:
    dp = [prim[m][n] - prim["default"][n] for n in rows]
    dd = [dual[m][n] - dual["default"][n] for n in rows]
    print(f"{m:11s} distance of solution {100 * st.fmean(prim[m].values()):5.2f}% (change {100 * st.fmean(dp):+.2f} [{100 * interval(dp)[0]:+.2f}, {100 * interval(dp)[1]:+.2f}])  "
          f"distance of bound {100 * st.fmean(dual[m].values()):5.2f}% (change {100 * st.fmean(dd):+.2f} [{100 * interval(dd)[0]:+.2f}, {100 * interval(dd)[1]:+.2f}])")

print("\n### break-even, round 2 easy: tuning hours per problem / PAR2 seconds saved per solve")
d = scores("2", "easy")
hours = defaultdict(float)
for r in SOLVES:
    if r["round"] == "2" and r["track"] == "easy" and r["model"] not in EXCLUDED:
        if r["stage"] in METHODS:
            hours[r["stage"]] += float(r["runtime"]) / 3600 / 48
        elif r["stage"] == "retest" and r["seed"] in ("8", "9", "10"):
            hours[r["batch"].split("/")[1] + "_retest"] += float(r["runtime"]) / 3600 / 48
for m in METHODS:
    for v in ("", "_retest"):
        h = hours[m] + (hours[m + "_retest"] if v else 0)
        save = st.fmean(d["default"][n] - d[m + v][n] for n in d["default"])
        print(f"{m + v:18s} {h:.2f} h  saved {save:.1f} s  solves to break even {h * 3600 / save:.0f}")
