#!/bin/bash
# SCREEN MIPLIB HARD CANDIDATES: a 30 s default run on each, to pick instances worth a Codex episode.
#
# Run it on Jed, from ~/or-opt:
#     sbatch scripts/codex/jed_screen.sh
# Result (about 10-20 min):  tail -40 runs/slurm-screen-<jobid>.out
#
# Keeps instances where Gurobi's defaults find a solution within 30 s but leave a gap of 1-80%:
# there is a signal for probes (unlike atm20-100, no solution) and room to improve
# (unlike allcolor10, 99% gap with a bound that never moves).
#
#SBATCH --job-name=screen
#SBATCH --partition=academic
#SBATCH --time=01:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=32
#SBATCH --mem-per-cpu=4G
#SBATCH --output=runs/slurm-%x-%j.out
set -uo pipefail
cd ~/or-opt
PY=.venv/bin/python
mkdir -p data/raw/miplib2017/instances
LIST=runs/screen_list.txt
: > $LIST

echo "[1/2] downloading the hard candidates (files over 30 MB are skipped)"
grep -v '^#' benchmarks/miplib2017/hard_candidates.txt | while read -r f; do
    n=$(basename "$f" .mps.gz)
    if [ ! -f "$f" ]; then
        curl -fsSL --max-filesize 30000000 -o "$f" "https://miplib.zib.de/WebData/instances/$n.mps.gz" \
            || { rm -f "$f"; echo "  skipped $n (too big or download failed)"; continue; }
    fi
    echo "$f" >> $LIST
done
echo "$(wc -l < $LIST) instances to screen"

echo "[2/2] 30 s default run on each, all 32 cores in parallel"
CORES=$($PY -c "import os; print(*sorted(os.sched_getaffinity(0)))")
$PY scripts/methods/run_config.py --instances @$LIST --time-limit 30 --features --cores $CORES --out runs/screen30

$PY - <<'EOF'
import csv
rows = list(csv.DictReader(open("runs/screen30/summary.csv")))
done = {"bppc6-02", "2club200v15p5scn", "allcolor10", "atm20-100"}
good = [r for r in rows if r["status"] == "9" and r["obj_val"] and r["gap"]
        and 0.01 <= float(r["gap"]) <= 0.8 and r["instance"] not in done]
good.sort(key=lambda r: float(r["gap"]))
print(f"\n{len(rows)} screened, {len(good)} good candidates (solution in 30 s, gap 1-80%, not run yet):")
for r in good:
    print(f"  {r['instance']:30} gap after 30 s: {float(r['gap']):6.1%}")
print("\nPick ~10 of these for the next batch.")
EOF
