"""What Screen+LLM combines, compared with a fixed rule, using only solves that are already saved.

    ../.venv/bin/python scripts/combinations.py > data/combinations.txt

1. How often the chosen setting contains a change that was harmful when the screen tested it alone.
2. The rule "combine the two best single changes of the screen": how many of these pairs some method already tested
   on the probe seeds, and how they compare with the single changes and with the choice of Screen+LLM.
"""
import csv
import json
import statistics as st
from collections import Counter, defaultdict

from control import finals
from main_tables import EXCLUDED, HERE, interval, log_ratios, pct, scores
from run_checks import SOLVES, clean, probes

CHOICE = {(c["round"], c["track"], c["method"], c["instance"]): clean(c["params"])
          for c in csv.DictReader(open(HERE.parent / "results/batches/choices.csv"))}
METHODS = {"screen", "llm", "screen_llm", "llm_batch", "narrow", "random", "smac"}

tested = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))  # (round, track, instance) -> setting -> seed -> scores
for r in SOLVES:
    if r["stage"] in METHODS:
        tested[(r["round"], r["track"], r["model"])][clean(r["params"])][r["seed"]].append(r["score"])


def probe_mean(key, setting):
    s = tested[key].get(setting, {})
    return st.fmean(st.fmean(v) for v in s.values()) if set(s) == {"5", "6", "7"} else None


def fixed_rule(rnd, track):
    """Final scores of the rule (screen, then the pair of its two best changes) where they are known, and the counts."""
    d = scores(rnd, track)
    rule, pair_ratio, status = {}, [], Counter()
    for n in sorted(d["default"]):
        key = (rnd, track, n)
        base, single = probe_mean(key, "{}"), single_changes(key)
        good = sorted(((s, c) for c, s in single.items() if s < base), key=lambda x: x[0])  # ties: earliest test
        pick = clean(json.dumps(dict([good[0][1]]))) if good else "{}"  # the screen's choice
        second = next((c for _, c in good if c[0] != good[0][1][0]), None) if good else None
        if second is None:
            status["fewer than two useful changes"] += 1
        else:
            pair = clean(json.dumps(dict([good[0][1], second])))
            s = probe_mean(key, pair)
            if s is None:
                status["pair never tested"] += 1
                continue
            pair_ratio.append(s / good[0][0])
            status["pair better than the best single change" if s < good[0][0] else "pair not better"] += 1
            if s < good[0][0]:
                pick = pair
        f = finals[key].get(pick, {})
        if len(f) == 8:
            rule[n] = st.fmean(f.values())
        else:
            status["choice of the rule not in the final test"] += 1
    return rule, pair_ratio, status


def single_changes(key):
    """(parameter, value) -> mean score of this single change on the probe seeds, from the screen."""
    out = {}
    for _, p in sorted(probes[(key[0], key[1], "screen", key[2])].items()):
        setting = clean(next(iter(p.values()))["params"])
        if setting != "{}" and len(p) == 3:
            out[next(iter(json.loads(setting).items()))] = st.fmean(r["score"] for r in p.values())
    return out


def main():
    for rnd, track in (("2", "hard"), ("2", "easy"), ("1", "hard"), ("1", "easy")):
        d = scores(rnd, track)
        names = sorted(d["default"])
        multi = with_bad = with_bad5 = 0
        for n in names:
            key = (rnd, track, n)
            chosen = json.loads(CHOICE[(rnd, track, "screen_llm", n)])
            if len(chosen) > 1:
                multi += 1
                single, base = single_changes(key), probe_mean(key, "{}")
                ratios = [single[c] / base for c in chosen.items() if c in single]
                with_bad += any(x > 1 for x in ratios)
                with_bad5 += any(x > 1.05 for x in ratios)
        print(f"\n### round {rnd} {track}: {len(names)} problems")
        print(f"Screen+LLM choices with 2 or more changes: {multi}; with a change that was worse than the defaults alone: {with_bad}; worse by more than 5%: {with_bad5}")
        rule, pair_ratio, status = fixed_rule(rnd, track)
        print("rule 'two best single changes':", dict(status))
        print(f"pair against the best single change, on the probe seeds: median ratio {st.median(pair_ratio):.3f}")
        ns, out = sorted(rule), [n for n in names if n not in rule]
        print(f"final score of the rule known for {len(ns)} problems")
        for m, x in (("rule", rule), ("screen", d["screen"]), ("screen_llm", d["screen_llm"])):
            lr = log_ratios(x, d["default"], ns)
            print("   %-11s %+.1f%% [%+.1f, %+.1f]" % (m, pct(st.fmean(lr)), *interval(lr, pct)))
        diff = [d["screen_llm"][n] - rule[n] for n in ns]
        lr = log_ratios(d["screen_llm"], rule, ns)
        print("   screen_llm - rule: %+.1f s [%+.1f, %+.1f]   ratio %+.1f%% [%+.1f, %+.1f]" % (st.fmean(diff), *interval(diff), pct(st.fmean(lr)), *interval(lr, pct)))
        for m in ("screen", "screen_llm"):
            print(f"   on the {len(out)} other problems, {m}: {pct(st.fmean(log_ratios(d[m], d['default'], out))):+.1f}%")
        need = sum(log_ratios(d["screen_llm"], d["default"], names)) - sum(log_ratios(rule, d["default"], ns))
        print(f"   to match Screen+LLM over all problems, the rule needs {pct(need / len(out)):+.1f}% on the {len(out)} others")


if __name__ == "__main__":
    main()
