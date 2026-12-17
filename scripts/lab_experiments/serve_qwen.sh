#!/usr/bin/env bash
# Serve the local Qwen3.8-27B with vLLM (OpenAI-compatible API).
#   GPU=1 PORT=8000 scripts/lab_experiments/serve_qwen.sh
# VLLM_BIN: bin directory of an environment with vLLM installed.
# Thinking is chosen per request via chat_template_kwargs.enable_thinking.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VLLM="${VLLM_BIN:-$HOME/micromamba/envs/vllm/bin}"
export PATH="$VLLM:$PATH"
export CUDA_VISIBLE_DEVICES="${GPU:-1}"
exec "$VLLM/vllm" serve "$ROOT/models/Qwen3.8-27B" \
  --served-model-name qwen38-27b \
  --host 127.0.0.1 --port "${PORT:-8000}" \
  --dtype bfloat16 --gpu-memory-utilization 0.90 \
  --max-model-len "${MAX_LEN:-65536}" \
  --generation-config vllm \
  --enable-auto-tool-choice --tool-call-parser qwen3_xml \
  --reasoning-parser qwen3
