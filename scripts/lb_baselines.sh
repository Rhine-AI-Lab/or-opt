#!/usr/bin/env sh
# Load Balancing (ML4CO) baselines for the GRIMIP comparison: 30 s feature runs
# and default Gurobi 11.0.1 on 5 seeds, for the valid and the hidden test split.
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python
VALID='data/raw/ml4co/instances/2_load_balancing/valid/*.mps.gz'
TEST='data/raw/ml4co/instances_hidden/2_load_balancing/test/*.mps.gz'
$PY scripts/run_config.py --instances "$VALID" --time-limit 30 --features --out runs/lb_valid_features30
$PY scripts/run_config.py --instances "$TEST" --time-limit 30 --features --out runs/lb_test_features30
$PY scripts/run_config.py --instances "$TEST" --seeds 0 1 2 3 4 --out runs/lb_test_default
$PY scripts/run_config.py --instances "$VALID" --seeds 0 1 2 3 4 --out runs/lb_valid_default
