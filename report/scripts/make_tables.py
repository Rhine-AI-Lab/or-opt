"""Refresh the figure data and the tables of main.tex, between the lines "%BEGIN name" and "%END name".

    ../.venv/bin/python scripts/make_tables.py
"""
import csv
import re
import statistics as st
from collections import Counter, defaultdict

from by_group import APP, CHANGES, EFFECT, TRACK, TYPE, TYPES, pair_effects
from control import best, finals
from main_tables import EXCLUDED, HERE, METHODS, ROWS, interval, log_ratios, pct, scores
from run_checks import SOLVES, clean, probes, where

NAMES = {"default": "Defaults", "screen": "Screen", "llm": "LLM", "screen_llm": "Screen+LLM", "llm_batch": "LLM batch",
         "narrow": "LLM space+SMAC", "random": "Random", "smac": "SMAC"}
BLOCKS = {}
CHOICE = {(c["round"], c["track"], c["method"], c["instance"]): clean(c["params"])
          for c in csv.DictReader(open(HERE.parent / "results/batches/choices.csv"))}
INFO = {r["instance"]: r for r in ROWS}


def num(x, d=1, sign=False):
    text = f"{x:+.{d}f}" if sign else f"{x:.{d}f}"
    if float(text) == 0:
        text = text.lstrip("+-")
    return text.replace("-", "$-$").replace("+", "$+$")


def span(values, transform=lambda x: x, d=1):
    lo, hi = interval(values, transform)
    return f"[{num(lo, d, True)}, {num(hi, d, True)}]"


def better_worse(a, b):
    r = [a[n] / max(b[n], 1e-6) for n in b]
    return f"{sum(x < 0.95 for x in r)}/{sum(x > 1.05 for x in r)}"


def hours_per_problem():
    h, count = defaultdict(float), defaultdict(set)
    for r in SOLVES:
        if r["model"] in EXCLUDED:
            continue
        key = (r["round"], r["track"], r["stage"] if r["stage"] != "retest" else "retest " + r["batch"].split("/")[1])
        h[key] += float(r["runtime"]) / 3600
        count[key].add(r["model"])
    return {k: v / len(count[k]) for k, v in h.items()}


HOURS = hours_per_problem()

# figure: change against the defaults with 95% intervals
for track in ("hard", "easy"):
    d = scores("2", track)
    names = sorted(d["default"])
    points = []
    for k, m in enumerate(METHODS):
        lr = log_ratios(d[m], d["default"], names)
        mid, (lo, hi) = pct(st.fmean(lr)), interval(lr, pct)
        points.append(f"({mid:.1f},{len(METHODS) - k}) += ({hi - mid:.1f},0) -= ({mid - lo:.1f},0)")
    BLOCKS[f"fig_{track}"] = "\n".join(points)

# main table
d = {t: scores("2", t) for t in ("hard", "easy")}
lines = []
for m in ["default"] + METHODS:
    unsolved = sum(r["status"] != "2" for r in ROWS
                   if r["round"] == "2" and r["track"] == "easy" and r["method"] == m and r["instance"] not in EXCLUDED)
    cells = [NAMES[m], "1" if m == "default" else "9" if m == "screen" else "15"]
    for t in ("hard", "easy"):
        cells.append(num(st.fmean(d[t][m].values())))
        cells += ["--", "--"] if m == "default" else better_worse(d[t][m], d[t]["default"]).split("/")
    lines.append(" & ".join(cells + [str(unsolved)]) + r" \\")
    if m == "default":
        lines.append(r"\midrule")
BLOCKS["tab_main"] = "\n".join(lines)

# paired differences; the check without an LLM uses only problems whose final score is known
known = defaultdict(dict)  # (check, track) -> problem -> final score
for t in ("hard", "easy"):
    for n in d[t]["default"]:
        c = best([probes[("2", t, "screen", n)].get(k, {}) for k in range(9)] + [probes[("2", t, "random", n)].get(k, {}) for k in range(1, 7)])
        f = finals[("2", t, n)].get(c, {})
        if len(f) == 8:
            known["random6", t][n] = st.fmean(f.values())
lines = []
for other, name in (("screen", "Screen"), ("random6", "Screen+6 random$^{a}$"), ("random", "Random"), ("llm", "LLM"), ("smac", "SMAC")):
    cells = [name]
    for t in ("hard", "easy"):
        x = known.get((other, t)) or d[t][other]
        diff = [d[t]["screen_llm"][n] - x[n] for n in sorted(x)]
        cells.append(f"{num(st.fmean(diff), 1, True)} {span(diff)}" + (f" ({len(x)})" if (other, t) in known else ""))
    lines.append(" & ".join(cells) + r" \\")
BLOCKS["tab_pairs"] = "\n".join(lines)

# per application
APPS = {"MIPLIB": "MIPLIB 2017 (mixed)", "CA": "Combinatorial auctions", "EXAM": "Course exam scheduling", "GISP": "Generalized independent set",
        "IP": "Item placement", "LB": "Load balancing", "MIRP": "Maritime inventory routing", "MIS": "Maximum independent set",
        "MMCN": "Middle-mile network design", "MVC": "Minimum vertex cover", "SC": "Set covering", "SRPN": "Seismic-resilient pipes",
        "WF_OTS": "Wildfire-aware line switching"}
TYPE_NAMES = {"pure binary": "Only yes/no", "binary + continuous": "Yes/no + continuous", "general integer": "General integers"}
SHORT = {"CA": "Auctions", "EXAM": "Exam timetables", "GISP": "Indep. set, general", "IP": "Item placement", "MIPLIB": "MIPLIB",
         "MIS": "Indep. set, maximum", "MMCN": "Truck network", "MVC": "Vertex cover", "SC": "Set covering", "SRPN": "Pipe network",
         "WF_OTS": "Wildfire"}


def groups(track):
    """(name, long name, problems) of the variable types, then of the applications"""
    names = sorted(n for n in TRACK if TRACK[n] == track)
    out = [(TYPE_NAMES[v], TYPE_NAMES[v], [n for n in names if TYPE[n] == v]) for v in TYPES]
    out += [(SHORT.get(a, a), APPS[a], [n for n in names if APP[n] == a]) for a in APPS]
    return [g for g in out if g[2]]


def change(track, method, names):
    return pct(st.fmean(log_ratios(d[track][method], d[track]["default"], names)))


def single(names, k):
    x = pct(st.fmean(EFFECT[n][k] for n in names if EFFECT[n][k] is not None))
    return rf"\textbf{{{num(x, 0, True)}}}" if round(x) <= -5 else num(x, 0, True)


# gain per group and method (appendix), and the effect of the single changes (main text: five of them, appendix: all)
for t in ("hard", "easy"):
    lines, effects, short = [], [], []
    for name, long_name, names in groups(t):
        if long_name == APPS["MIPLIB"]:
            for x in (lines, effects, short):
                x.append(r"\addlinespace")
        lines.append(" & ".join([long_name, str(len(names)), num(st.fmean(d[t]["default"][n] for n in names))]
                                + [num(change(t, m, names), 0, True) for m in METHODS]) + r" \\")
        effects.append(" & ".join([long_name, str(len(names))] + [single(names, k) for k in range(1, 9)]) + r" \\")
        if len(names) >= 4:
            short.append((change(t, "screen_llm", names), " & ".join([name, str(len(names)), num(change(t, "screen_llm", names), 0, True)]
                          + [single(names, CHANGES.index(c)) for c in ("MIPFocus=1", "Method=2", "Heuristics=0.2", "Cuts=0", "Cuts=2")]) + r" \\"))
    BLOCKS[f"tab_apps_{t}"] = "\n".join(lines)
    BLOCKS[f"tab_effects_{t}"] = "\n".join(effects)
    if t == "hard":
        rows = [x for x in short if x != r"\addlinespace"]
        BLOCKS["tab_groups"] = "\n".join([x[1] for x in rows[:3]] + [r"\midrule"] + [x[1] for x in sorted(rows[3:])])

# two changes that work better together
lines = []
for a, first, second in (("WF_OTS", "MIPFocus=1", "Method=2"), ("SC", "Cuts=0", "MIPFocus=3"), ("GISP", "Cuts=0", "MIPFocus=3")):
    e = pair_effects("hard", a, first, second)
    cells = [SHORT[a], str(len(e)), rf"\texttt{{{first}}}", rf"\texttt{{{second}}}"] + [num(pct(st.fmean(x)), 0, True) for x in zip(*e)]
    lines.append(" & ".join(cells) + r" \\")
BLOCKS["tab_combo"] = "\n".join(lines)

# outcomes of the hard final solves
lines = []
for m in ["default"] + METHODS:
    cells = [NAMES[m]]
    for t in ("hard", "easy"):
        rs = [r for r in ROWS if r["round"] == "2" and r["track"] == t and r["method"] == m and r["instance"] not in EXCLUDED]
        c = Counter(r["status"] for r in rs)
        cells += [str(c["2"]), str(c["9"])]
        if t == "hard":
            gaps = [min(float(r["gap"]), 1.0) if r["obj_val"] else 1.0 for r in rs]
            cells += [str(sum(not r["obj_val"] for r in rs)), num(100 * st.median(gaps)), num(100 * st.fmean(gaps))]
        else:
            solved = [float(r["runtime"]) for r in rs if r["status"] == "2"]
            cells += [num(st.median(solved)), num(st.fmean(solved))]
    lines.append(" & ".join(cells) + r" \\")
BLOCKS["tab_outcomes"] = "\n".join(lines)

# single solves: first problem (alphabetical) of every application, final seed 1
first = {}
for n in sorted(INFO):
    if INFO[n]["round"] == "2" and n not in EXCLUDED:
        first.setdefault((INFO[n]["track"], INFO[n]["application"]), n)


def value(x):
    x = float(x)
    if x == int(x) and abs(x) < 1e9:
        return num(x, 0)
    return num(x, 1 if abs(x) >= 1e6 else 2 if abs(x) >= 1000 else 4)


def setting(text):
    p = eval(text)  # our own JSON dictionaries
    return "defaults" if not p else ", ".join(f"{k}={v}" for k, v in p.items())


lines = []
for t in ("hard", "easy"):
    lines.append(rf"\multicolumn{{8}}{{l}}{{\emph{{{t.capitalize()} problems (time limit {300 if t == 'hard' else 600}\,s)}}}} \\")
    for a in APPS:
        if (t, a) not in first:
            continue
        n = first[(t, a)]
        for m in ("default", "screen_llm"):
            r = next(x for x in ROWS if x["instance"] == n and x["method"] == m and x["seed"] == "1")
            status = "optimal" if r["status"] == "2" else "time limit"
            name = (r"\texttt{" + n.replace("_", r"\_") + "}") if m == "default" else ""
            lines.append(" & ".join([name, setting(CHOICE.get(("2", t, m, n), "{}")), status, value(r["obj_val"]), value(r["obj_bound"]),
                                     num(100 * float(r["gap"]), 2), num(float(r["runtime"])), num(float(r["pdi"])) if t == "hard" else "--"]) + r" \\")
    if t == "hard":
        lines.append(r"\midrule")
BLOCKS["tab_solves"] = "\n".join(lines)

# cost
llm = defaultdict(list)
for e in csv.DictReader(open(HERE / "data/llm_runs.csv")):
    llm[(*where(e["batch"]), e["method"])].append(e)
lines = []
for t in ("hard", "easy"):
    for m in METHODS:
        es = llm.get(("2", t, m))
        cells = [t.capitalize() if m == "screen" else "", NAMES[m], num(HOURS[("2", t, m)], 2)]
        if es and "llm_s" in es[0]:
            cells += [num(st.median(float(e["llm_s"]) for e in es) / 60), str(sum(int(e["n_probes"]) < 15 for e in es)) + f"/{len(es)}",
                      f"{sum(int(e['cutoffs']) for e in es)}/{sum(int(e['replies']) for e in es)}"]
        else:
            cells += ["--", "--", "--"]
        lines.append(" & ".join(cells) + r" \\")
    if t == "hard":
        lines.append(r"\midrule")
BLOCKS["tab_cost"] = "\n".join(lines)

if __name__ == "__main__":
    path = HERE / "main.tex"
    text = path.read_text() if path.exists() else ""
    for name, body in BLOCKS.items():
        pattern = re.compile(rf"(%BEGIN {name}\n).*?(%END {name}\n)", re.S)
        if not pattern.search(text):
            print("no block in main.tex:", name)
            continue
        text = pattern.sub(lambda m: m.group(1) + body + "\n" + m.group(2), text)
    if text:
        path.write_text(text)
    (HERE / "data/latex_blocks.txt").write_text("\n\n".join(f"### {k}\n{v}" for k, v in BLOCKS.items()))
