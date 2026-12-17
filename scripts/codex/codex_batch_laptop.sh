#!/usr/bin/env bash
# MANY CODEX SESSIONS FROM ONE LAPTOP TERMINAL (Gurobi on Jed, Codex here).
#
# 1. On Jed, start one job per instance, ports 8765, 8766, ... in the SAME order as below:
#      cd ~/or-opt; i=0; for n in A B C; do sbatch scripts/codex/jed_episode.sh $n 15 $((8765+i)); i=$((i+1)); done
# 2. On the laptop (VPN on), from the or-opt folder:
#      nohup bash scripts/codex/codex_batch_laptop.sh A B C > runs/codex_batch.log 2>&1 &
#    Progress:     tail -f runs/codex_batch.log
#    One session:  tail -f runs/codex_batch_logs/<instance>.log
#
# For each instance it waits for the Jed backend, copies Codex's folder here, opens a tunnel that
# reconnects by itself after a network drop, and runs Codex without a window (codex exec).
# Keep the laptop awake and online until the log says "All done".
set -uo pipefail
cd "$(dirname "$0")/../.."
LOGS=runs/codex_batch_logs
mkdir -p "$LOGS"

run_one() {   # $1 = instance, $2 = port
    local N=$1 PORT=$2 RUN=runs/jed30_$1 NODE
    until NODE=$(ssh -q jed "cat or-opt/$RUN.node 2>/dev/null") && [ -n "$NODE" ]; do sleep 30; done

    # Codex's folder (TASK.md, orc), with orc pointed at this laptop's end of the tunnel.
    mkdir -p "$RUN"
    mkdir -p "$RUN/episodes/$N"; scp -q -r "jed:or-opt/$RUN/episodes/$N/work" "$RUN/episodes/$N/"
    sed -i "s#^BACKEND = .*#BACKEND = os.environ.get(\"ORC_BACKEND\", \"http://127.0.0.1:$PORT\")#" "$RUN/episodes/$N/work/orc"

    # Tunnel laptop:PORT -> NODE:PORT. If the network drops, ssh exits and the loop reopens it.
    ( while true; do
        ssh -q -N -o ServerAliveInterval=30 -o ServerAliveCountMax=4 -o ExitOnForwardFailure=yes \
            -L "$PORT:$NODE:$PORT" jed
        sleep 10
      done ) &
    local TUNNEL=$!
    sleep 5

    echo "$(date +%H:%M) $N: Codex started (port $PORT, node $NODE)"
    ( cd "$RUN/episodes/$N/work" && ~/.codex-alibaba/codex-alibaba exec --skip-git-repo-check \
        -c sandbox_mode=workspace-write -c sandbox_workspace_write.network_access=true \
        "Follow the instructions in TASK.md. Use only ./orc. You are done when ./orc submit prints submitted." \
    ) > "$LOGS/$N.log" 2>&1
    echo "$(date +%H:%M) $N: Codex finished"

    kill "$TUNNEL" 2>/dev/null
    pkill -f -- "-L $PORT:$NODE:$PORT" 2>/dev/null
}

i=0
for N in "$@"; do
    run_one "$N" $((8765 + i)) &
    i=$((i + 1))
    sleep 2
done
wait
echo "$(date +%H:%M) All done. Results on Jed: grep RESULT ~/or-opt/runs/slurm-oropt-*.out"
