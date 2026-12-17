#!/bin/bash
# ONE INSTANCE ON JED: features, Gurobi-defaults baseline, then the backend waiting for Codex.
#
# Run it on Jed, from ~/or-opt:
#     sbatch scripts/codex/jed_episode.sh INSTANCE [PROBES] [PORT]
#     sbatch scripts/codex/jed_episode.sh bppc6-02            # 30 probes, port 8765
#
# Then, on your laptop:  bash scripts/codex/codex_from_laptop.sh INSTANCE
# Progress:              tail -f runs/slurm-oropt-<jobid>.out   (squeue -u $USER shows the job id)
#
#SBATCH --job-name=oropt
#SBATCH --partition=academic
#SBATCH --time=05:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem-per-cpu=4G
#SBATCH --output=runs/slurm-%x-%j.out
set -euo pipefail
cd ~/or-opt

N=${1:?usage: sbatch scripts/codex/jed_episode.sh INSTANCE [PROBES] [PORT]}
PROBES=${2:-30}
PORT=${3:-8765}
TL=300                                         # seconds per solve, as in the team's setup
INST=data/raw/miplib2017/instances/$N.mps.gz
RUN=runs/jed30_$N                              # Codex's episode folder
PY=.venv/bin/python
CORES=$($PY -c "import os; print(*sorted(os.sched_getaffinity(0)))")   # the CPUs Slurm gave this job
echo "instance $N on $(hostname), cores: $CORES"

# Runs run_config.py; if any solve fails, waits 60 s and retries (finished solves are cached).
# Gives up after 5 tries instead of starting a backend that would crash.
solve() {
    local out=$1; shift
    for try in 1 2 3 4 5; do
        $PY scripts/methods/run_config.py "$@" --cores $CORES --out $out
        grep -q "worker failed" $out/summary.csv || return 0
        echo "try $try: some solves failed (full error above), retrying in 60 s"
        sleep 60
    done
    echo "GAVE UP: Gurobi keeps failing on $(hostname)"
    exit 1
}

echo "[1/3] features: 30 s with Gurobi defaults (what Codex reads at the start)"
solve runs/jed_features30_$N --instances $INST --time-limit 30 --features

echo "[2/3] baseline: Gurobi defaults, $TL s, seeds 1-4 (the score to beat)"
solve runs/jed_defaults300_$N --instances $INST --seeds 1 2 3 4 --time-limit $TL --params '{}'

echo "[3/3] backend: waiting for Codex on port $PORT, $PROBES probes"
rm -f $RUN.node
$PY scripts/codex/orc_backend.py --instance $INST --features runs/jed_features30_$N \
    --max-probes $PROBES --max-calls 300 --time-limit $TL --probe-seeds 5 6 7 --eval-seeds 1 2 3 4 \
    --cores $CORES --host 0.0.0.0 --port $PORT --out $RUN &
BACKEND=$!
until curl -sf http://127.0.0.1:$PORT/health > /dev/null; do
    kill -0 $BACKEND 2>/dev/null || { echo "GAVE UP: backend crashed (see above)"; exit 1; }
    sleep 2
done
hostname > $RUN.node                           # tells the laptop script which node to connect to
echo "backend ready on $(hostname):$PORT"
wait $BACKEND                                  # returns after Codex submits and seeds 1-4 are evaluated
rm -f $RUN.node

$PY - $N <<'EOF'
import csv, json, statistics, sys
n = sys.argv[1]
d = [float(r["pdi"]) for r in csv.DictReader(open(f"runs/jed_defaults300_{n}/summary.csv")) if r["pdi"]]
c = json.load(open(f"runs/jed30_{n}/summary.json"))
print(f"RESULT {n}: defaults PDI {statistics.fmean(d):.2f}, Codex PDI {c['mean']['pdi']:.2f}, Codex submitted {c['params']}")
EOF
