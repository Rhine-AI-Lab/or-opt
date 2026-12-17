#!/usr/bin/env bash
# CODEX ON YOUR LAPTOP, GUROBI ON JED.
# Start the Jed job first (sbatch scripts/codex/jed_episode.sh INSTANCE), then run, on your laptop, with the VPN on:
#     bash scripts/codex/codex_from_laptop.sh INSTANCE [PORT]
# It waits for the Jed backend, copies Codex's folder here, opens an SSH tunnel, and starts Codex.
# Keep this terminal open until Codex has submitted.
set -euo pipefail
cd "$(dirname "$0")/../.."

N=${1:?usage: bash scripts/codex/codex_from_laptop.sh INSTANCE [PORT]}
PORT=${2:-8765}
RUN=runs/jed30_$N                              # same folder name as on Jed

echo "Waiting for the backend on Jed (the baseline runs first, about 6 min)..."
until NODE=$(ssh -q jed "cat or-opt/$RUN.node 2>/dev/null") && [ -n "$NODE" ]; do sleep 20; done
echo "Backend is on $NODE, port $PORT"

# 1. Bring Codex's folder (TASK.md and orc) to the laptop.
mkdir -p "$RUN"
mkdir -p "$RUN/episodes/$N"; scp -q -r "jed:or-opt/$RUN/episodes/$N/work" "$RUN/episodes/$N/"

# 2. Make orc talk to the tunnel's end on this laptop.
sed -i "s#^BACKEND = .*#BACKEND = os.environ.get(\"ORC_BACKEND\", \"http://127.0.0.1:$PORT\")#" "$RUN/episodes/$N/work/orc"

# 3. Open the tunnel: laptop port -> Jed node port. It closes when this script ends.
ssh -q -N -o ServerAliveInterval=30 -o ServerAliveCountMax=4 -L "$PORT:$NODE:$PORT" jed &   # keepalive: notices a dead link instead of hanging
TUNNEL=$!
trap 'kill $TUNNEL 2>/dev/null' EXIT
sleep 4
curl -sf "http://127.0.0.1:$PORT/health" > /dev/null && echo "Tunnel OK" || { echo "Tunnel failed"; exit 1; }

# 4. Start Codex in the folder, with its first instruction already typed.
cd "$RUN/episodes/$N/work"
~/.codex-alibaba/codex-alibaba -c sandbox_workspace_write.network_access=true \
    "Follow the instructions in TASK.md. Use only ./orc."
