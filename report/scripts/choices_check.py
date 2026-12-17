"""Recompute every choice from the raw solves and compare it with results/batches/choices.csv.

    ../.venv/bin/python scripts/choices_check.py > data/choices_check.txt

Three-seed choice: the tested setting with the lowest mean score on seeds 5-7 (ties: the earliest test).
An LLM agent submits its own choice, so here we count how often it is not the best mean, and by how much.
"""
import csv
import statistics as st
from collections import Counter, defaultdict

from main_tables import HERE, METHODS
from run_checks import clean, probes

choices = list(csv.DictReader(open(HERE.parent / "results/batches/choices.csv")))
count, worse = Counter(), defaultdict(list)
for c in choices:
    m = c["method"]
    if m not in METHODS:
        continue
    key = (c["round"], m)
    count[key, "searches"] += 1
    tests = probes[(c["round"], c["track"], m, c["instance"])]
    means = {}
    for k in sorted(tests):
        if len(tests[k]) == 3:
            setting = clean(next(iter(tests[k].values()))["params"])
            score = st.fmean(r["score"] for r in tests[k].values())
            means[setting] = min(score, means.get(setting, score))
    first = tests.get(0, {})
    count[key, "test 0 is not a complete run of the defaults"] += len(first) < 3 or clean(next(iter(first.values()))["params"]) != "{}"
    best = min(means, key=means.get)
    if best == clean(c["params"]):
        count[key, "best mean"] += 1
    elif means[clean(c["params"])] <= means[best] * (1 + 1e-9):
        count[key, "equal to the best mean"] += 1
    else:
        count[key, "not the best mean"] += 1
        worse[key].append((means[clean(c["params"])] / means[best] - 1, c["instance"]))

for key in sorted({k for k, _ in count}):
    print(f"round {key[0]} {key[1]:11s}", {w: n for (k, w), n in count.items() if k == key and n},
          f"largest loss {100 * max(worse[key])[0]:.1f}% ({max(worse[key])[1]})" if worse[key] else "")
for rnd in "12":
    agents = [(rnd, m) for m in ("llm", "screen_llm", "llm_batch")]
    print(f"round {rnd}, LLM agents: searches {sum(count[k, 'searches'] for k in agents)}, not the best mean {sum(count[k, 'not the best mean'] for k in agents)}, "
          f"largest loss {100 * max(x[0] for k in agents for x in worse[k]):.1f}%")
