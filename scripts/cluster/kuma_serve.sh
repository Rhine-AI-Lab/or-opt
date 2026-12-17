#!/bin/bash
# Serve Qwen3.8-27B with vLLM on 2 L40S GPUs of EPFL's Kuma cluster, for the LLM stages of batch_pipeline.sh
# (LLM_SERVER=kuma). Submit on Kuma from ~/or-opt (the home folder is shared with Jed):
#   sbatch scripts/cluster/kuma_serve.sh [PORT]      (default 8000; a second server takes another port, e.g. 8001)
# The node name goes to runs/kuma_server_PORT.txt; Jed jobs reach it through an SSH tunnel via Kuma's login node.
# Setup, once: vLLM 0.32.0+cu129 in /scratch/$USER/vllm-cu129 (Kuma's driver supports CUDA 12.6, so the default
# CUDA 13 build fails) and the model in /scratch/$USER/hf (scratch is wiped after 30 days).
#SBATCH --job-name=vllm-serve
#SBATCH --account=cs-433
#SBATCH --qos=academic
#SBATCH --partition=l40s
#SBATCH --gres=gpu:2
#SBATCH --cpus-per-task=16
#SBATCH --time=24:00:00
#SBATCH --output=runs/kuma-serve-%j.out
set -euo pipefail
PORT=${1:-8000}
export HF_HOME=/scratch/$USER/hf HF_HUB_OFFLINE=1
export VLLM_USE_FLASHINFER_SAMPLER=0  # FlashInfer's sampler compiles CUDA code at start, and Kuma has no nvcc
. /scratch/$USER/vllm-cu129/bin/activate
trap "rm -f runs/kuma_server_$PORT.txt" EXIT
hostname -f > runs/kuma_server_$PORT.txt
# Both names: the OpenRouter one, so the pipeline's --model does not change, and the one of serve_qwen.sh.
vllm serve Qwen/Qwen3.8-27B --served-model-name qwen/qwen3.8-27b qwen38-27b --host 0.0.0.0 --port $PORT \
    --dtype bfloat16 --tensor-parallel-size 2 --gpu-memory-utilization 0.90 --max-model-len 131072 \
    --generation-config vllm --enable-auto-tool-choice --tool-call-parser qwen3_xml --reasoning-parser qwen3
