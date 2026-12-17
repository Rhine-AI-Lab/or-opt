#!/usr/bin/env sh
# MIPLIB 2017 screening with default Gurobi 11.0.1 (1 thread).
#   hard: 30 s feature runs (agent input) -> default 300 s on seeds 0-4 (baseline)
#   easy: one 600 s default run per candidate, to select instances solved in 10-300 s
set -e
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
$PY scripts/methods/run_config.py --instances @benchmarks/miplib2017/hard_candidates.txt --time-limit 30 --features --out runs/miplib_hard_features30
$PY scripts/methods/run_config.py --instances @benchmarks/miplib2017/easy_candidates.txt --time-limit 600 --out runs/miplib_easy_screen
$PY scripts/methods/run_config.py --instances @benchmarks/miplib2017/hard_candidates.txt --seeds 0 1 2 3 4 --out runs/miplib_hard_default
