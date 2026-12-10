#!/usr/bin/env bash
# Run Codex for every LLM episode of one batch, on this laptop (VPN on), while the batch's llm job runs on Jed:
#   bash scripts/codex_batch.sh hard_1 > runs/codex_hard_1.log 2>&1 &
#   (one session's log: runs/batches/hard_1/codex_logs/<method>.<instance>.log)
# It waits for the llm job, opens one SSH tunnel for all its backends (reopened after a network drop), and
# starts one Codex session per episode as soon as its backend is ready. Run it again to retry unfinished ones.
set -uo pipefail
cd "$(dirname "$0")/.."
B=${1:?usage: bash scripts/codex_batch.sh BATCH_NAME}
OUT=runs/batches/$B
mkdir -p "$OUT/codex_logs"

echo "$(date +%H:%M) waiting for the llm job of $B on Jed"
until NODE=$(ssh -q jed "cat or-opt/$OUT/codex.node 2>/dev/null") && [ -n "$NODE" ]; do sleep 30; done
ssh -q jed "cat or-opt/$OUT/codex_ports.txt" > "$OUT/codex_ports.txt"
forwards=$(awk -v node="$NODE" '{printf "-L %s:%s:%s ", $3, node, $3}' "$OUT/codex_ports.txt")
( while true; do
    ssh -q -n -N -o ServerAliveInterval=30 -o ServerAliveCountMax=4 -o ExitOnForwardFailure=yes $forwards jed
    sleep 10
  done ) &
TUNNEL=$!
echo "$(date +%H:%M) tunnel to $NODE open for $(wc -l < "$OUT/codex_ports.txt") backends"

run_one() {  # method, instance, port
    local m=$1 name=$2 port=$3 ep=$OUT/$1/episodes/$2
    if ssh -q -n jed "test -f or-opt/$ep/episode.json"; then
        echo "$(date +%H:%M) $m $name: already finished"
        return
    fi
    until curl -sf "http://127.0.0.1:$port/health" > /dev/null; do sleep 20; done  # after its harness probes
    mkdir -p "$ep"
    rm -rf "$ep/work"
    scp -q -r "jed:or-opt/$ep/work" "$ep/"
    sed -i "s#^BACKEND = .*#BACKEND = \"http://127.0.0.1:$port\"#" "$ep/work/orc"
    echo "$(date +%H:%M) $m $name: Codex started"
    ( cd "$ep/work" && ~/.codex-alibaba/codex-alibaba exec --skip-git-repo-check \
        -c sandbox_mode=workspace-write -c sandbox_workspace_write.network_access=true \
        "Follow the instructions in TASK.md. Use only ./orc. You are done when ./orc submit prints submitted." < /dev/null \
    ) > "$OUT/codex_logs/$m.$name.log" 2>&1
    if curl -sf "http://127.0.0.1:$port/health" > /dev/null; then
        echo "$(date +%H:%M) $m $name: WARNING Codex ended without submitting; run this script again to retry"
    else
        echo "$(date +%H:%M) $m $name: done"
    fi
}

sessions=()
while read -r m name port; do
    run_one "$m" "$name" "$port" &
    sessions+=($!)
    sleep 2
done < "$OUT/codex_ports.txt"  # ssh and codex above read /dev/null, so they cannot eat these lines
for pid in "${sessions[@]}"; do wait "$pid"; done
kill $TUNNEL 2>/dev/null
pkill -f -- "-n -N -o ServerAliveInterval=30 -o ServerAliveCountMax=4 -o ExitOnForwardFailure=yes $forwards" 2>/dev/null
echo "$(date +%H:%M) all sessions of $B ended"
