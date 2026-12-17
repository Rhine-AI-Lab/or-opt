#!/usr/bin/env sh
# Load Balancing test split, objectives other than PDI (protocol A, Gurobi 11.0.1).
# Two chains run side by side on disjoint solver cores and one shared vLLM server:
#   quality: 30 slots, Qwen on :8000 (GPU 1)
#   ttb:     16 slots, Qwen on :8000 too (one GPU only; probes stop at the target, so it needs fewer cores)
# Each chain: single-shot (episodes + 5-seed eval) -> iterative (<=50 probes, episodes + 5-seed eval).
set -ef  # -f: the instance glob is expanded by run_agent.py, not the shell
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
TEST='data/raw/ml4co/instances_hidden/2_load_balancing/test/*.mps.gz'
REF=results/lb_test_reference.json
CORES=$($PY -c "import sys; sys.path.insert(0, 'src'); from gurobi_steer.runner import default_cores; print(*default_cores())")
Q_CORES=$(echo $CORES | cut -d' ' -f1-30)
T_CORES=$(echo $CORES | cut -d' ' -f31-46)

chain() {  # objective port cores...
  obj=$1; port=$2; shift 2
  common="--instances $TEST --features runs/lb_test_features30 --objective $obj --reference $REF --base-url http://127.0.0.1:$port/v1 --cores $*"
  $PY scripts/methods/run_agent.py $common --mode single --concurrency 16 --out runs/lb_test_agent_single_$obj
  $PY scripts/methods/run_agent.py $common --mode iterative --max-probes 50 --max-tokens 16384 --concurrency 46 --out runs/lb_test_agent_iterative_$obj
}

chain quality 8000 $Q_CORES > runs/lb_objectives_quality.log 2>&1 &
Q=$!
chain ttb 8000 $T_CORES > runs/lb_objectives_ttb.log 2>&1 &
T=$!
wait $Q
wait $T
