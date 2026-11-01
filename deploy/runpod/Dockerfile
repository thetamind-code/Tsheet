# GPU image for RunPod: serves BOTH models behind OpenAI-compatible APIs using vLLM.
#   port 8000  chat model        (answers, insights)      /v1/chat/completions
#   port 8001  embedding model   (document search)        /v1/embeddings
# Built and pushed to GHCR by .github/workflows/gpu-image.yml; RunPod pulls it as a custom container image.
# The vLLM tag is pinned on purpose: a floating tag can change command-line flags under you. Check that the tag
# below still exists on https://hub.docker.com/r/vllm/vllm-openai/tags before building, and upgrade deliberately.
FROM vllm/vllm-openai:v0.10.1.1

COPY start.sh /start.sh
RUN chmod +x /start.sh

# Models download into /workspace (mount a RunPod Network Volume there so they survive pod restarts).
ENV HF_HOME=/workspace/hf \
    HF_HUB_ENABLE_HF_TRANSFER=0

EXPOSE 8000 8001
ENTRYPOINT ["/bin/bash", "/start.sh"]
