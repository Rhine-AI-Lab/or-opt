#!/bin/bash
# Pilot on the 5 problems in benchmarks/miplib2017/easy_pilot.txt, objective runtime, 600 s.
# Three versions with the same budget of 45 probe solves per problem and method:
#   seed1:  45 probes on seed 5
#   seed3:  15 probes on seeds 5 6 7
#   retest: 11 probes on seeds 5 6 7, then the best 3 and the defaults on seeds 8 9 10 (12 solves)
# Final tests on seeds 1-4 for every chosen configuration, all in one job.
#
# Run one stage as a Jed job, from the repository root:
#   sbatch --cpus-per-task=8 --time=00:20:00 scripts/jed_job.sh bash scripts/pilot_pipeline.sh features
#   sbatch --cpus-per-task=72 --mem-per-cpu=6900M --time=24:00:00 scripts/jed_job.sh bash scripts/pilot_pipeline.sh seed1
#   (same for seed3 and retest, then final once all three have finished)
# Every stage resumes from its saved results when run again.
set -euxo pipefail
PY=.venv/bin/python
LIST=@benchmarks/miplib2017/easy_pilot.txt
OUT=runs/pilot
TASK="--instances $LIST --time-limit 600"
LLM="--base-url https://openrouter.ai/api/v1 --model qwen/qwen3.8-27b"

choose() {  # version, probe seeds, number of probes (including the defaults)
    local v=$1 seeds=$2 n=$3
    $PY scripts/run_agent.py $TASK --features $OUT/features30 --mode iterative --objective runtime \
        --max-probes "$n" --probe-seeds $seeds --eval-seeds $LLM --out $OUT/$v/llm
    $PY scripts/run_search.py --method random $TASK --match runtime=$OUT/$v/llm --probe-seeds $seeds --eval-seeds 1 \
        --out $OUT/$v/random
    $PY scripts/run_smac.py $TASK --match runtime=$OUT/$v/llm --probe-seeds $seeds --eval-seeds 1 --out $OUT/$v/smac
}

case "$1" in
    features)
        $PY scripts/run_config.py --instances $LIST --time-limit 30 --features --out $OUT/features30 ;;
    seed1)
        choose seed1 5 45 ;;
    seed3)
        choose seed3 "5 6 7" 15 ;;
    retest)
        choose retest "5 6 7" 11
        for m in llm random/runtime smac/runtime; do
            $PY scripts/retest.py --run $OUT/retest/$m $TASK --objective runtime --probe-seeds 5 6 7 \
                --out $OUT/retest/${m%%/*}_retest
        done ;;
    final)
        $PY scripts/evaluate_together.py $TASK --out $OUT/final \
            --method llm_seed1=$OUT/seed1/llm --method random_seed1=$OUT/seed1/random/runtime \
            --method smac_seed1=$OUT/seed1/smac/runtime \
            --method llm_seed3=$OUT/seed3/llm --method random_seed3=$OUT/seed3/random/runtime \
            --method smac_seed3=$OUT/seed3/smac/runtime \
            --method llm_retest=$OUT/retest/llm_retest --method random_retest=$OUT/retest/random_retest \
            --method smac_retest=$OUT/retest/smac_retest
        methods=""
        for m in llm random smac; do
            for v in seed1 seed3 retest; do methods="$methods --method ${m}_$v=$OUT/final/${m}_$v"; done
        done
        $PY scripts/compare.py --default $OUT/final/default --method repeat=$OUT/final/default_repeat $methods \
            --seeds 1 2 3 4 --reference benchmarks/miplib2017/easy_reference.json --out $OUT/final/compare.csv ;;
    *)
        echo "usage: $0 features|seed1|seed3|retest|final" >&2; exit 2 ;;
esac
