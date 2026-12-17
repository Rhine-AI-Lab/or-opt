#!/usr/bin/env sh
# Load Balancing (ML4CO), GRIMIP-comparable protocol A, Gurobi 11.0.1.
# Test split: features -> default (5 seeds, CPU) || single-shot episodes (GPU)
# -> single-shot evaluation -> iterative agent (<=50 probes) -> valid-split default.
set -e
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
TEST='data/raw/ml4co/instances_hidden/2_load_balancing/test/*.mps.gz'
VALID='data/raw/ml4co/instances/2_load_balancing/valid/*.mps.gz'
$PY scripts/methods/run_config.py --instances "$TEST" --time-limit 30 --features --out runs/lb_test_features30
$PY scripts/methods/run_config.py --instances "$TEST" --seeds 0 1 2 3 4 --out runs/lb_test_default > runs/lb_test_default.log 2>&1 &
DEFAULT_PID=$!
$PY scripts/methods/run_agent.py --instances "$TEST" --features runs/lb_test_features30 --mode single --concurrency 16 --eval-seeds --out runs/lb_test_agent_single
wait $DEFAULT_PID
$PY scripts/methods/run_agent.py --instances "$TEST" --features runs/lb_test_features30 --mode single --concurrency 16 --out runs/lb_test_agent_single
$PY scripts/methods/run_agent.py --instances "$TEST" --features runs/lb_test_features30 --mode iterative --max-probes 50 --max-tokens 16384 --concurrency 46 --out runs/lb_test_agent_iterative
$PY scripts/methods/run_config.py --instances "$VALID" --time-limit 30 --features --out runs/lb_valid_features30
$PY scripts/methods/run_config.py --instances "$VALID" --seeds 0 1 2 3 4 --out runs/lb_valid_default
