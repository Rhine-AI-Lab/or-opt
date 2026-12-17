"""Run on Jed in ~/or-opt: one CSV line per search of an LLM agent, with its number of tests, time and tokens.

    ssh jed 'cd ~/or-opt && python3 -' < scripts/jed_read_llm_runs.py > data/llm_runs.csv

llm_s is the time spent waiting for the LLM. cutoffs counts the replies that reached the token limit.
"""
import csv
import json
import sys
from pathlib import Path

out = csv.writer(sys.stdout)
out.writerow(["batch", "method", "instance", "turns", "n_probes", "auto", "llm_s", "tool_s", "prompt_tokens",
              "completion_tokens", "cutoffs", "replies"])
for batch in sorted(Path("runs/batches").iterdir()):
    if batch.name.startswith("smoke"):  # small test runs
        continue
    for method in ("llm", "screen_llm", "llm_batch"):
        for path in sorted((batch / method / "episodes").glob("*/episode.json")):
            d = json.loads(path.read_text())
            total = d["totals"]
            reasons = []  # why each reply ended
            for line in open(path.parent / "events.jsonl"):
                if '"llm_call"' in line:
                    event = json.loads(line)
                    if event.get("event", event.get("type")) == "llm_call" or "finish_reason" in event:
                        reasons.append(event.get("finish_reason"))
            out.writerow([batch.name, method, d["instance"], d["turns"], len(d["probes"]), d["submitted"].get("auto"),
                          round(total["llm_s"], 1), round(total["tool_s"], 1), total["prompt_tokens"],
                          total["completion_tokens"], reasons.count("length"), len(reasons)])
