#!/usr/bin/env sh
# Load Balancing agent experiments (protocol A, GRIMIP-comparable), test split.
# 1) 5-seed evaluation of the single-shot configurations (episodes are cached),
# 2) iterative agent with up to 50 probes of 300 s, then its 5-seed evaluation,
# 3) valid-split default runs (only used to check which split matches GRIMIP).
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python
TEST='data/raw/ml4co/instances_hidden/2_load_balancing/test/*.mps.gz'
VALID='data/raw/ml4co/instances/2_load_balancing/valid/*.mps.gz'
$PY scripts/run_agent.py --instances "$TEST" --features runs/lb_test_features30 --mode single --concurrency 16 --out runs/lb_test_agent_single
$PY scripts/run_agent.py --instances "$TEST" --features runs/lb_test_features30 --mode iterative --max-probes 50 --max-tokens 16384 --concurrency 46 --out runs/lb_test_agent_iterative
$PY scripts/run_config.py --instances "$VALID" --seeds 0 1 2 3 4 --out runs/lb_valid_default
