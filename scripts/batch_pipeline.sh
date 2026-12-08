#!/bin/bash
# One batch of problems through every tuning method, then the final test. Run from the repository root on Jed:
#   sbatch --job-name=tune --cpus-per-task=72 --time=24:00:00 scripts/jed_job.sh \
#       bash scripts/batch_pipeline.sh benchmarks/miplib2017/batches/hard_1.txt hard tune
#   (once tune has finished, the same with "final" instead of "tune")
#
# tune:  30 s feature runs (the LLM's input), then one method after another, each with 15 probes on seeds 5 6 7:
#        the screen (9 probes), LLM alone, screen then LLM, random search, SMAC. Then each method's 3 best
#        settings and the defaults on seeds 8 9 10 (the retest).
# final: every method's two choices (best probe, retest) and the defaults twice, on seeds 1-4 and 11-14, all in
#        this one job so that the times are comparable.
# hard:  score PDI over 300 s.  easy: solve time with a 600 s limit (PAR2).  test: PDI over 20 s, to check the steps.
# Every step reuses its saved results when the stage is run again.
set -euxo pipefail
BATCH=$1
TRACK=$2
STAGE=$3
case "$TRACK" in
    hard) OBJ=pdi; LIMIT=300 ;;
    easy) OBJ=runtime; LIMIT=600 ;;
    test) OBJ=pdi; LIMIT=20 ;;  # a quick check that every step runs
    *) echo "track must be hard, easy or test" >&2; exit 2 ;;
esac
PY=.venv/bin/python
OUT=runs/batches/$(basename "$BATCH" .txt)
TASK="--instances @$BATCH --time-limit $LIMIT"
PROBES="--probe-seeds 5 6 7 --eval-seeds"  # no evaluation inside the methods: the final stage does it
LLM="--base-url https://openrouter.ai/api/v1 --model qwen/qwen3.8-27b --mode iterative --objective $OBJ
     --max-probes 15 --concurrency 10 --features $OUT/features30"
FINAL_SEEDS="1 2 3 4 11 12 13 14"
METHODS="screen llm screen_llm random smac"

run_dir() {  # where a method's probes and choice are
    case $1 in
        llm|screen_llm) echo "$OUT/$1" ;;
        *) echo "$OUT/$1/$OBJ" ;;
    esac
}

case "$STAGE" in
    tune)
        $PY scripts/run_config.py --instances "@$BATCH" --time-limit 30 --features --out "$OUT/features30"
        $PY scripts/run_search.py --method screen $TASK --objective $OBJ $PROBES --out "$OUT/screen"
        $PY scripts/run_agent.py $TASK $LLM $PROBES --out "$OUT/llm"
        $PY scripts/run_agent.py $TASK $LLM --screen "$OUT/screen" $PROBES --out "$OUT/screen_llm"
        $PY scripts/run_search.py --method random $TASK --probes 15 --objective $OBJ $PROBES --out "$OUT/random"
        $PY scripts/run_smac.py $TASK --probes 15 --objective $OBJ $PROBES --out "$OUT/smac"
        for m in $METHODS; do
            $PY scripts/retest.py --run "$(run_dir $m)" $TASK --objective $OBJ --probe-seeds 5 6 7 \
                --retest-seeds 8 9 10 --eval-seeds $FINAL_SEEDS --out "$OUT/retest/$m"
        done ;;
    final)
        methods=""
        for m in $METHODS; do
            methods="$methods --method $m=$(run_dir $m) --method ${m}_retest=$OUT/retest/$m"
        done
        $PY scripts/evaluate_together.py $TASK --eval-seeds $FINAL_SEEDS $methods --out "$OUT/final" ;;
    *)
        echo "usage: $0 BATCH_FILE hard|easy|test tune|final" >&2; exit 2 ;;
esac
