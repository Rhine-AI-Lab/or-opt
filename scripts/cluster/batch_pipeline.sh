#!/bin/bash
# One batch of problems through every tuning method, then the final test. Each stage is one full-node Jed job,
# run from the repository root, with Jed's shared Gurobi license (token server):
#   LIC=/ssoft/spack/pinot-noir/jed/v2/spack/etc/spack/licenses/gurobi/gurobi.lic
#   job() { sbatch --parsable --export=ALL,GRB_LICENSE_FILE=$LIC --cpus-per-task=72 --time=$1 "${@:2}"; }
#   B=benchmarks/miplib2017/batches/hard_1.txt
#   p=$(job 02:00:00 scripts/cluster/jed_job.sh bash scripts/cluster/batch_pipeline.sh $B hard prep)
#   s=$(job 06:00:00 --dependency=afterok:$p scripts/cluster/jed_job.sh bash scripts/cluster/batch_pipeline.sh $B hard search)
#   l=$(job 16:00:00 --dependency=afterok:$p scripts/cluster/jed_job.sh bash scripts/cluster/batch_pipeline.sh $B hard llm)
#   c=$(job 16:00:00 --dependency=afterok:$p scripts/cluster/jed_job.sh bash scripts/cluster/batch_pipeline.sh $B hard screen_llm)
#   b=$(job 16:00:00 --dependency=afterok:$p scripts/cluster/jed_job.sh bash scripts/cluster/batch_pipeline.sh $B hard llm_batch)
#   n=$(job 16:00:00 --dependency=afterok:$p scripts/cluster/jed_job.sh bash scripts/cluster/batch_pipeline.sh $B hard narrow)
#   r=$(job 08:00:00 --dependency=afterok:$s:$l:$c:$b:$n scripts/cluster/jed_job.sh bash scripts/cluster/batch_pipeline.sh $B hard retest)
#   job 06:00:00 --dependency=afterok:$r scripts/cluster/jed_job.sh bash scripts/cluster/batch_pipeline.sh $B hard final
# The LLM stages call OpenRouter (LLM_API_KEY in .env), or with LLM_SERVER=kuma (pass it with --export, and
# KUMA_PORT=8001 for a second server) the vLLM server of scripts/cluster/kuma_serve.sh, through an SSH tunnel via Kuma.
#
# prep:   30 s feature runs (the LLM's input) and the screen (defaults + 8 one-parameter changes, 9 probes).
# search: random search and SMAC, 15 probes each.
# llm:        the LLM alone (probe 0 = defaults), 15 probes, all problems at once.
# screen_llm: the screen's 9 probes first, then the LLM up to 15 probes.
# llm_batch:  the LLM alone, but it may probe up to 3 configurations at once (15 probes in about 5 rounds).
# narrow:     the LLM picks 2-5 parameters and their values once (run_narrow.py), then SMAC searches only those.
# retest: each method's 3 best settings and the defaults on seeds 8 9 10.
# final:  every method's two choices (best probe, retest) and the defaults twice, on seeds 1-4 and 11-14, all in
#         this one job so that the times are comparable.
# All probes solve on seeds 5 6 7. hard: PDI over 300 s.  easy: solve time with a 600 s limit (PAR2).
# test: PDI over 20 s with 11 probes, to check the steps. Every step reuses its saved results when run again.
set -euxo pipefail
BATCH=$1
TRACK=$2
STAGE=$3
PROBES=15
case "$TRACK" in
    hard) OBJ=pdi; LIMIT=300 ;;
    easy) OBJ=runtime; LIMIT=600 ;;
    test) OBJ=pdi; LIMIT=20; PROBES=11 ;;  # the screen's 9 probes plus 2
    *) echo "track must be hard, easy or test" >&2; exit 2 ;;
esac
PY=.venv/bin/python
LLM_URL=https://openrouter.ai/api/v1
OUT=runs/batches/${BATCH_NAME:-$(basename "$BATCH" .txt)}  # BATCH_NAME: rerun some problems of a batch
SLOTS="--slots-per-group 4"  # every 2nd core of the node: 36 solves at once on 72 cores
TASK="--instances @$BATCH --time-limit $LIMIT"
SEARCH="--probe-seeds 5 6 7 --eval-seeds"  # no evaluation inside the methods: the final stage does it
LLM="--model qwen/qwen3.8-27b --mode iterative --objective $OBJ
     --max-probes $PROBES --max-tokens 16384 --concurrency 10 --features $OUT/features30"
FINAL_SEEDS="1 2 3 4 11 12 13 14"
METHODS="screen llm screen_llm random smac narrow llm_batch"

run_dir() {  # where a method's probes and choice are
    case $1 in
        llm|screen_llm|llm_batch) echo "$OUT/$1" ;;
        *) echo "$OUT/$1/$OBJ" ;;
    esac
}

pick_port() {  # the Kuma server (8000 or 8001) used by fewer of our running jobs, counted from runs/kuma_jobs
    local best=${KUMA_PORT:-8000} best_n=1000000 n m port
    mkdir -p runs/kuma_jobs
    for port in 8000 8001; do
        [ -s runs/kuma_server_$port.txt ] || continue
        n=0
        for m in runs/kuma_jobs/$port.*; do
            [ -e "$m" ] || continue
            squeue -h -j "${m##*.}" 2>/dev/null | grep -q . && n=$((n + 1)) || rm -f "$m"  # drop finished jobs
        done
        if [ $n -lt $best_n ]; then best=$port; best_n=$n; fi
    done
    echo $best
}

kuma_tunnel() {  # forward local port 18000 to the vLLM server on Kuma, and wait until it answers
    local node
    local port
    port=$(pick_port)
    touch runs/kuma_jobs/$port.${SLURM_JOB_ID:-$$}
    local file=runs/kuma_server_$port.txt
    for i in $(seq 1 2160); do  # up to 6 hours: the server job may still be waiting for GPUs
        [ -s $file ] && break
        sleep 10
    done
    while true; do  # reopen the tunnel if it drops, or if a new server job starts on another node
        node=$(cat $file 2>/dev/null) || true
        if [ -n "$node" ]; then
            ssh -i ~/.ssh/id_cluster -o IdentitiesOnly=yes -o BatchMode=yes -o ExitOnForwardFailure=yes \
                -o ServerAliveInterval=30 -N -L 18000:$node:$port kuma.hpc.epfl.ch &
            tunnel=$!
            while kill -0 $tunnel 2>/dev/null && [ "$(cat $file 2>/dev/null)" = "$node" ]; do sleep 30; done
            kill $tunnel 2>/dev/null || true
        fi
        sleep 10
    done &
    trap "kill $! 2>/dev/null; rm -f runs/kuma_jobs/$port.${SLURM_JOB_ID:-$$}" EXIT
    for i in $(seq 1 90); do  # loading the model takes about 5 minutes
        curl -sf http://127.0.0.1:18000/health && break
        sleep 10
    done
    curl -sf http://127.0.0.1:18000/health  # stop the job here if the server never answered
    LLM_URL=http://127.0.0.1:18000/v1
    export LLM_API_KEY=local  # the OpenRouter key must not go to this server
}

case "$STAGE" in
    prep)
        $PY scripts/methods/run_config.py --instances "@$BATCH" --time-limit 30 --features $SLOTS --out "$OUT/features30"
        $PY scripts/methods/run_search.py --method screen $TASK --objective $OBJ $SEARCH $SLOTS --out "$OUT/screen" ;;
    search)
        $PY scripts/methods/run_search.py --method random $TASK --probes $PROBES --objective $OBJ $SEARCH $SLOTS --out "$OUT/random"
        $PY scripts/methods/run_smac.py $TASK --probes $PROBES --objective $OBJ $SEARCH $SLOTS --out "$OUT/smac" ;;
    llm|screen_llm)
        if [ "${LLM_SERVER:-openrouter}" = kuma ]; then
            kuma_tunnel
        fi
        screen=()
        [ $STAGE = screen_llm ] && screen=(--screen "$OUT/screen")
        $PY scripts/methods/run_agent.py $TASK $LLM --base-url $LLM_URL "${screen[@]}" $SEARCH $SLOTS --out "$OUT/$STAGE" ;;
    llm_batch)
        if [ "${LLM_SERVER:-openrouter}" = kuma ]; then
            kuma_tunnel
        fi
        $PY scripts/methods/run_agent.py $TASK $LLM --parallel-probes 3 --base-url $LLM_URL $SEARCH $SLOTS --out "$OUT/llm_batch" ;;
    narrow)
        if [ "${LLM_SERVER:-openrouter}" = kuma ]; then
            kuma_tunnel
        fi
        $PY scripts/methods/run_narrow.py $TASK --features "$OUT/features30" --objective $OBJ --base-url $LLM_URL \
            --out "$OUT/narrow/space"
        $PY scripts/methods/run_smac.py $TASK --probes $PROBES --objective $OBJ $SEARCH $SLOTS --space "$OUT/narrow/space" \
            --out "$OUT/narrow" ;;
    retest)
        for m in $METHODS; do
            $PY scripts/evaluation/retest.py --run "$(run_dir $m)" $TASK --objective $OBJ --probe-seeds 5 6 7 \
                --retest-seeds 8 9 10 --eval-seeds $FINAL_SEEDS $SLOTS --out "$OUT/retest/$m"
        done ;;
    final)
        methods=""
        for m in $METHODS; do
            methods="$methods --method $m=$(run_dir $m) --method ${m}_retest=$OUT/retest/$m"
        done
        $PY scripts/evaluation/evaluate_together.py $TASK --eval-seeds $FINAL_SEEDS $SLOTS $methods --out "$OUT/final" ;;
    *)
        echo "usage: $0 BATCH_FILE hard|easy|test prep|search|llm|screen_llm|llm_batch|narrow|retest|final" >&2; exit 2 ;;
esac
