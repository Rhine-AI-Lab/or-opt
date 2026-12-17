"""Control for "screen, then LLM": the screen's 9 probes plus the first 6 random-search probes, without any LLM.

    ../.venv/bin/python scripts/control.py > data/control.txt

Both probe sets are saved, on the same seeds 5-7, so the control's choice needs no new solve. Its final score is
known only when that setting was also in the final test of some method.
"""
import statistics as st
from collections import Counter, defaultdict

from main_tables import EXCLUDED, interval, log_ratios, pct, scores
from run_checks import SOLVES, clean, probes

finals = defaultdict(lambda: defaultdict(dict))  # (round, track, instance) -> setting -> seed -> score
for r in SOLVES:
    if r["stage"] == "final" and "default_repeat" not in r["file"]:
        finals[(r["round"], r["track"], r["model"])][clean(r["params"])].setdefault(r["seed"], r["score"])


def best(candidates):
    """First setting with the lowest mean on the probe seeds."""
    full = [(st.fmean(x["score"] for x in p.values()), i, clean(next(iter(p.values()))["params"])) for i, p in enumerate(candidates) if len(p) == 3]
    return min(full)[2] if full else "{}"


if __name__ == "__main__":
    for rnd, track in (("2", "hard"), ("2", "easy"), ("1", "hard"), ("1", "easy")):
        d = scores(rnd, track)
        names = sorted(d["default"])
        known, missing, source = {}, [], Counter()
        for n in names:
            screen = [probes[(rnd, track, "screen", n)].get(k, {}) for k in range(9)]
            rand = [probes[(rnd, track, "random", n)].get(k, {}) for k in range(1, 7)]
            c = best(screen + rand)
            source["screen setting" if c == best(screen) else "random setting"] += 1
            f = finals[(rnd, track, n)].get(c, {})
            if len(f) == 8:
                known[n] = st.fmean(f.values())
            else:
                missing.append(n)
        print(f"\nround {rnd} {track}: {len(names)} problems, choice is a {dict(source)}; final score known for {len(known)}, missing for {len(missing)}")
        ns = sorted(known)
        for a, x in (("control", known), ("screen", d["screen"]), ("screen_llm", d["screen_llm"]), ("random", d["random"])):
            print(f"   on the {len(ns)} known problems, {a:11s} change {pct(st.fmean(log_ratios(x, d['default'], ns))):+.1f}%")
        diff = [d["screen_llm"][n] - known[n] for n in ns]
        print("   screen_llm - control: %+.1f [%+.1f, %+.1f]" % (st.fmean(diff), *interval(diff)))
        for a in ("screen", "screen_llm", "random"):
            print(f"   on the {len(missing)} missing problems, {a:11s} change {pct(st.fmean(log_ratios(d[a], d['default'], missing))):+.1f}%")
        secs = 8 * sum(st.fmean(float(r['runtime']) for p in [probes[(rnd, track, 'random', n)].get(k, {}) for k in range(1, 7)] for r in p.values()) for n in missing)
        print(f"   new solves needed: {8 * len(missing)}, about {secs / 3600:.0f} solve hours")
