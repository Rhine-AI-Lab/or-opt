#!/bin/bash
# Run one project command as a job on EPFL's Jed cluster. Submit from the repository root:
#   mkdir -p runs
#   sbatch --cpus-per-task=8 --time=00:30:00 scripts/jed_job.sh .venv/bin/python scripts/run_config.py ...
# One solve runs per 4 cores (2 solves here); a full node (--cpus-per-task=72) runs 18.
# Keep at least 3 cores per solve: the job gets 7000 MB per core and each solve may use 16 GB.
#SBATCH --job-name=or-opt
#SBATCH --account=cs-433
#SBATCH --partition=academic
#SBATCH --qos=academic
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem-per-cpu=7000M
#SBATCH --time=00:30:00
#SBATCH --output=runs/slurm-%j.out
set -euo pipefail

# Do not load Jed's gurobi module: it switches to the cluster's shared license.
export GRB_LICENSE_FILE="${GRB_LICENSE_FILE:-$HOME/gurobi-wls.lic}"
if [ -f .env ]; then
    set -a
    . ./.env
    set +a
fi
"$@"
