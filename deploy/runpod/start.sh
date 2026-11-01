#!/usr/bin/env bash
# Starts the chat model (port 8000) and the embedding model (port 8001) on one GPU.
#
# Environment (set these in the RunPod template):
#   VLLM_API_KEY          required - the bearer key the Tsheet backend sends (AI_LLM_API_KEY / AI_EMBED_API_KEY)
#   HF_TOKEN              only for gated/private models
#   CHAT_MODEL            default Qwen/Qwen2.5-7B-Instruct
#   EMBED_MODEL           default BAAI/bge-m3  (1024 dimensions)
#   CHAT_GPU_UTIL         default 0.72   share of GPU memory for the chat model
#   EMBED_GPU_UTIL        default 0.18   share for the embedding model   (the two must add to <= ~0.92)
#   CHAT_MAX_LEN          default 6144   context length (tokens) - raise on a 48 GB card
#   ENABLE_CHAT / ENABLE_EMBED   "1" (default) or "0" to run only one of the two
set -euo pipefail
: "${VLLM_API_KEY:?Set VLLM_API_KEY in the RunPod template (any long random string)}"
CHAT_MODEL="${CHAT_MODEL:-Qwen/Qwen2.5-7B-Instruct}"
EMBED_MODEL="${EMBED_MODEL:-BAAI/bge-m3}"
CHAT_GPU_UTIL="${CHAT_GPU_UTIL:-0.72}"
EMBED_GPU_UTIL="${EMBED_GPU_UTIL:-0.18}"
CHAT_MAX_LEN="${CHAT_MAX_LEN:-6144}"
ENABLE_CHAT="${ENABLE_CHAT:-1}"
ENABLE_EMBED="${ENABLE_EMBED:-1}"
mkdir -p "${HF_HOME:-/workspace/hf}"

pids=()
if [ "$ENABLE_CHAT" = 1 ]; then
  echo "[start] chat model $CHAT_MODEL on :8000"
  python3 -m vllm.entrypoints.openai.api_server \
    --model "$CHAT_MODEL" --served-model-name "$CHAT_MODEL" \
    --host 0.0.0.0 --port 8000 --api-key "$VLLM_API_KEY" \
    --dtype auto --max-model-len "$CHAT_MAX_LEN" --gpu-memory-utilization "$CHAT_GPU_UTIL" \
    --max-num-seqs 16 &
  pids+=($!)
  # Start the second model only after the first has claimed its memory, otherwise both measure free memory at once.
  if [ "$ENABLE_EMBED" = 1 ]; then
    for _ in $(seq 1 180); do
      curl -sf -H "Authorization: Bearer $VLLM_API_KEY" http://127.0.0.1:8000/v1/models >/dev/null 2>&1 && break
      sleep 5
    done
  fi
fi
if [ "$ENABLE_EMBED" = 1 ]; then
  echo "[start] embedding model $EMBED_MODEL on :8001"
  python3 -m vllm.entrypoints.openai.api_server \
    --model "$EMBED_MODEL" --served-model-name "$EMBED_MODEL" --task embed \
    --host 0.0.0.0 --port 8001 --api-key "$VLLM_API_KEY" \
    --dtype auto --max-model-len 8192 --gpu-memory-utilization "$EMBED_GPU_UTIL" &
  pids+=($!)
fi

# If either server dies, exit so RunPod restarts the pod instead of leaving half the service down.
wait -n "${pids[@]}"
echo "[start] a model server exited - stopping"
kill "${pids[@]}" 2>/dev/null || true
exit 1
