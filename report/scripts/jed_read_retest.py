"""Run on Jed in ~/or-opt: one line per retest decision, with the candidates that could not be chosen.

    ssh jed 'cd ~/or-opt && python3 -' < scripts/jed_read_retest.py > data/retest_decisions.csv

A candidate is "lost" if at least one of its three retest solves had no result when the choice was made
(retest_score is null in retest.json). scripts/evaluation/retest.py cannot choose such a candidate.
"""
import glob
import json

print("batch,method,instance,candidates,lost,defaults_lost,chosen")
for f in sorted(glob.glob("runs/batches/*/retest/*/retest.json")):
    batch, method = f.split("/")[2], f.split("/")[4]
    if "smoke" in batch or "pilot" in batch:
        continue
    for instance, d in json.load(open(f)).items():
        lost = [c["config_id"] for c in d["candidates"] if c["retest_score"] is None]
        print(batch, method, instance, len(d["candidates"]), len(lost), int("default" in lost), d["chosen"], sep=",")
