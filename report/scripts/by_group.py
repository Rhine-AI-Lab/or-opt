"""Gains per variable type and per application, and what each single change of the screen does in each group.

    ../.venv/bin/python scripts/by_group.py > data/by_group.txt

The effect of a single change is its mean score on the screen's three test seeds divided by the mean score of the
defaults on the same seeds. "Other problems" picks, for every problem, the change with the best mean effect on the
other problems of its group, and then looks at the effect of this change on the problem itself.
"""
import json
import math
import random
import statistics as st
from collections import Counter, defaultdict

from main_tables import EXCLUDED, METHODS, ROWS, interval, log_ratios, pct, scores
from run_checks import clean, probes

TYPES = ["pure binary", "binary + continuous", "general integer"]
CHANGES = ["defaults", "MIPFocus=1", "MIPFocus=2", "MIPFocus=3", "Method=2", "Heuristics=0.2", "Cuts=0", "Cuts=2", "Presolve=2"]
INFO = {r["instance"]: r for r in ROWS if r["round"] == "2" and r["instance"] not in EXCLUDED}
TRACK, TYPE, APP = ({n: r[c] for n, r in INFO.items()} for c in ("track", "variable_type", "application"))


def effect(n, k):
    """Log ratio of change k against the defaults on the test seeds, None if a solve is missing."""
    tests = probes[("2", TRACK[n], "screen", n)]
    if len(tests[k]) < 3 or len(tests[0]) < 3:
        return None
    a, b = (st.fmean(r["score"] for r in tests[i].values()) for i in (k, 0))
    return math.log(max(a, 1e-6) / max(b, 1e-6))


EFFECT = {n: [effect(n, k) for k in range(9)] for n in INFO}


def pair_effects(track, app, first, second):
    """For every problem of an application where some method tested both changes together: the log ratios against the
    defaults of the first change, of the second change, and of both."""
    both = dict(c.split("=") for c in (first, second))
    out = []
    for n in sorted(INFO):
        if TRACK[n] != track or APP[n] != app:
            continue
        found = [t for m in METHODS for t in probes[("2", track, m, n)].values()
                 if len(t) == 3 and json.loads(clean(next(iter(t.values()))["params"])) == {k: int(v) for k, v in both.items()}]
        if found:
            default = st.fmean(r["score"] for r in probes[("2", track, "screen", n)][0].values())
            out.append((effect(n, CHANGES.index(first)), effect(n, CHANGES.index(second)),
                        math.log(st.fmean(r["score"] for r in found[0].values()) / default)))
    return out


def mean_effect(names, k):
    values = [EFFECT[n][k] for n in names if EFFECT[n][k] is not None]
    return st.fmean(values) if values else 0.0


def text(values):
    lo, hi = interval(values, pct)
    return f"{pct(st.fmean(values)):+6.1f}% [{lo:+6.1f}, {hi:+6.1f}] n={len(values)}"


def from_other_problems(names, group):
    """problem -> (change picked on the other problems of the group, its effect on this problem)"""
    out = {}
    for n in names:
        others = [o for o in names if o != n and group(o) == group(n)]
        if len(others) < 3 or None in EFFECT[n]:
            continue
        k = min(range(9), key=lambda i: mean_effect(others, i))
        out[n] = (CHANGES[k], EFFECT[n][k])
    return out


def explained(values, groups):
    """Share of the variance of the values that lies between the groups, and a permutation p-value."""
    def between(g):
        d = defaultdict(list)
        for v, x in zip(values, g):
            d[x].append(v)
        return sum(len(v) * (st.fmean(v) - mean) ** 2 for v in d.values())
    mean = st.fmean(values)
    total = sum((v - mean) ** 2 for v in values)
    real, rng, count = between(groups), random.Random(0), 0
    for _ in range(5000):
        count += between(rng.sample(groups, len(groups))) >= real
    return real / total, (count + 1) / 5001


def main():
    for track in ("hard", "easy"):
        names = sorted(n for n in INFO if TRACK[n] == track)
        d = scores("2", track)
        gain = {m: dict(zip(names, log_ratios(d[m], d["default"], names))) for m in METHODS}
        sets = [("all " + t, [n for n in names if TYPE[n] == t]) for t in TYPES]
        sets += [("MIPLIB " + t, [n for n in names if TYPE[n] == t and APP[n] == "MIPLIB"]) for t in TYPES]
        sets += [(a, [n for n in names if APP[n] == a]) for a in sorted(set(APP.values()))]
        print(f"\n### {track}: gain on the final seeds")
        for g, ns in sets:
            for m in METHODS if ns else []:
                print(f"{g:28s} {m:11s} {text([gain[m][n] for n in ns])}")
        print(f"\n### {track}: effect of the single changes on the test seeds")
        for g, ns in sets + [("all", names)]:
            for k in range(1, 9) if ns else []:
                v = [EFFECT[n][k] for n in ns if EFFECT[n][k] is not None]
                print(f"{g:28s} {CHANGES[k]:15s} {text(v)}  better {sum(x < math.log(.95) for x in v)} worse {sum(x > math.log(1.05) for x in v)}")

        print(f"\n### {track}: one change picked on the other problems of the group")
        app = [n for n in names if APP[n] != "MIPLIB"]
        picks = {"application": from_other_problems(app, APP.get), "variable type": from_other_problems(app, TYPE.get),
                 "no group": from_other_problems(app, lambda n: 0)}
        common = sorted(set.intersection(*(set(p) for p in picks.values())))
        for g, p in picks.items():
            print(f"{g:15s} {text([p[n][1] for n in common])}")
        for g in ("variable type", "no group"):
            diff = [picks["application"][n][1] - picks[g][n][1] for n in common]
            print(f"application against {g}: {text(diff)}")
        for m in METHODS:
            print(f"   {m:11s} on these problems, final seeds {text([gain[m][n] for n in common])}")
        for a in sorted({APP[n] for n in common}):
            ns = [n for n in common if APP[n] == a]
            print(f"   {a:8s} {Counter(picks['application'][n][0] for n in ns).most_common(2)} {text([picks['application'][n][1] for n in ns])}")
        if track == "easy":
            continue

        print("\n### hard: share of the differences between problems that the group explains")
        big = [n for n in app if sum(APP[o] == APP[n] for o in app) >= 4]
        for m in METHODS:
            v = [gain[m][n] for n in big]
            print(f"gain of {m:11s} n={len(big)} application %.2f p=%.4f  " % explained(v, [APP[n] for n in big])
                  + "type %.2f p=%.4f  " % explained(v, [TYPE[n] for n in big])
                  + f"type, all {len(names)} problems %.3f p=%.4f" % explained([gain[m][n] for n in names], [TYPE[n] for n in names]))
        for k in range(1, 9):
            ns = [n for n in big if EFFECT[n][k] is not None]
            v = [EFFECT[n][k] for n in ns]
            print(f"effect of {CHANGES[k]:15s} n={len(ns)} application %.2f p=%.4f  " % explained(v, [APP[n] for n in ns]) + "type %.2f p=%.4f" % explained(v, [TYPE[n] for n in ns]))
        print("variable types per application", dict(Counter((APP[n], TYPE[n]) for n in names)))

        print("\n### two changes alone and together, on the test seeds (problems where both were tested together)")
        for a, first, second in (("WF_OTS", "MIPFocus=1", "Method=2"), ("SC", "Cuts=0", "MIPFocus=3"), ("GISP", "Cuts=0", "MIPFocus=3")):
            e = pair_effects(track, a, first, second)
            print(a, first, second, f"n={len(e)}", [f"{pct(st.fmean(x)):+.1f}%" for x in zip(*e)], "per problem", [[round(pct(v)) for v in x] for x in e])


if __name__ == "__main__":
    main()
