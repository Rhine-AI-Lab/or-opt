#!/usr/bin/env sh
# MIPLIB 2017 agent experiments (protocol A, Gurobi 11.0.1, 1 thread). Run after scripts/lab_experiments/miplib_screen.sh.
# Two chains side by side on disjoint solver cores, sharing one vLLM server:
#   hard (95 instances, 300 s; 30 slots, Qwen :8000): objective quality (primal gap to the published optimum),
#        then pdi (GRIMIP's metric on GRIMIP's MIPLIB set); single-shot then iterative (<=50 probes)
#   easy (100 instances solved by default in 10-300 s, 600 s limit; 16 slots, Qwen :8000, shared with the hard chain: one GPU only): objective runtime
set -ef  # -f: instance specs are expanded by the Python scripts
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
SOLU=data/raw/miplib2017/miplib2017-v37.solu
CORES=$($PY -c "import sys; sys.path.insert(0, 'src'); from gurobi_steer.runner import default_cores; print(*default_cores())")
H_CORES=$(echo $CORES | cut -d' ' -f1-30)
E_CORES=$(echo $CORES | cut -d' ' -f31-46)

hard() {
  common="--instances @benchmarks/miplib2017/hard_candidates.txt --features runs/miplib_hard_features30 --reference benchmarks/miplib2017/hard_reference.json --base-url http://127.0.0.1:8000/v1 --cores $H_CORES"
  for obj in quality pdi; do
    $PY scripts/methods/run_agent.py $common --objective $obj --mode single --concurrency 16 --out runs/miplib_hard_single_$obj
  done
  for obj in quality pdi; do
    $PY scripts/methods/run_agent.py $common --objective $obj --mode iterative --max-probes 50 --max-tokens 16384 --concurrency 46 --out runs/miplib_hard_iterative_$obj
  done
}

easy() {
  $PY scripts/lab_experiments/miplib_select_easy.py --screen runs/miplib_easy_screen --solu $SOLU --out benchmarks/miplib2017/easy_selected.txt
  E=@benchmarks/miplib2017/easy_selected.txt
  $PY scripts/methods/run_config.py --instances $E --time-limit 30 --features --cores $E_CORES --out runs/miplib_easy_features30
  $PY scripts/methods/run_config.py --instances $E --time-limit 600 --seeds 0 1 2 3 4 --cores $E_CORES --out runs/miplib_easy_default
  $PY scripts/lab_experiments/miplib_reference.py --solu $SOLU --runs runs/miplib_easy_features30 --out benchmarks/miplib2017/easy_reference.json
  common="--instances $E --features runs/miplib_easy_features30 --reference benchmarks/miplib2017/easy_reference.json --objective runtime --time-limit 600 --base-url http://127.0.0.1:8000/v1 --cores $E_CORES"
  $PY scripts/methods/run_agent.py $common --mode single --concurrency 16 --out runs/miplib_easy_single_runtime
  $PY scripts/methods/run_agent.py $common --mode iterative --max-probes 50 --max-tokens 16384 --concurrency 46 --out runs/miplib_easy_iterative_runtime
}

hard > runs/miplib_hard_chain.log 2>&1 &
H=$!
easy > runs/miplib_easy_chain.log 2>&1 &
EC=$!
wait $H
wait $EC
