# AI on a RunPod GPU

Tsheet's AI features (document search answers, AI insights, chat) talk to **OpenAI-compatible endpoints**, so the
GPU side is just a vLLM server. Nothing in the app is RunPod-specific; you can move to another provider by
changing three URLs in `.env`.

| What | Model (default) | Port | Used for |
|---|---|---|---|
| Chat | `Qwen/Qwen2.5-7B-Instruct` | 8000 | document answers, insights |
| Embeddings | `BAAI/bge-m3` (1024-dim) | 8001 | indexing and searching documents |

Voice dictation is **not** on the GPU: it uses a hosted speech-to-text (`STT_PROVIDER=gemini` or `elevenlabs`).

## Option A - a Pod (simplest, always on)

1. **Network Volume** (Storage -> New, 40 GB, same data centre as the pod). Models download once and survive restarts.
2. **Template** (Templates -> New):
   * Container image: `ghcr.io/<owner>/tsheet-gpu:latest` (built by `.github/workflows/gpu-image.yml`;
     make the GHCR package public, or add registry credentials).
   * Expose HTTP ports: `8000,8001`
   * Volume mount path: `/workspace`
   * Environment variables:
     `VLLM_API_KEY=<long random string, openssl rand -hex 32>`
     (optional: `HF_TOKEN`, `CHAT_MODEL`, `EMBED_MODEL`, `CHAT_GPU_UTIL`, `EMBED_GPU_UTIL`, `CHAT_MAX_LEN`)
3. **Deploy** on a GPU with **24 GB** (RTX 4090 / L4 / A5000) for the 7B chat model + embeddings; with 48 GB
   (L40S / A6000) raise `CHAT_MAX_LEN` to 16384. Pick *Secure Cloud* for production.
4. First start downloads the models (several minutes). Watch the pod logs for both servers listening.
5. In Tsheet's `/opt/tsheet/deploy/.env` set (pod id is in the RunPod console):
   ```
   AI_LLM_BASE_URL=https://<pod-id>-8000.proxy.runpod.net/v1
   AI_LLM_API_KEY=<the VLLM_API_KEY>
   AI_EMBED_BASE_URL=https://<pod-id>-8001.proxy.runpod.net/v1
   AI_EMBED_API_KEY=<the VLLM_API_KEY>
   ```
   then `./scripts/update.sh` (or `docker compose ... up -d backend`).
6. Test from the VPS:
   ```bash
   curl -s https://<pod-id>-8000.proxy.runpod.net/v1/models -H "Authorization: Bearer $KEY"
   curl -s https://<pod-id>-8001.proxy.runpod.net/v1/embeddings -H "Authorization: Bearer $KEY" \
        -H 'Content-Type: application/json' -d '{"model":"BAAI/bge-m3","input":"hello"}' | head -c 200
   ```

Things to know:
* **The pod id changes if you delete and recreate the pod** - update the two URLs. Stopping and starting the same pod keeps it.
* The RunPod HTTP proxy cuts a request after about **100 seconds**. Keep `AI_LLM_TIMEOUT_SECONDS` below that (default 90) and
  `RAG_LLM_MAX_TOKENS` modest. The backend already falls back to the built-in parser for Insights if the GPU is unreachable.
* **Security:** the endpoints are on a public URL protected only by `VLLM_API_KEY`. Use a long random key and never put it in the frontend.
  For tighter control use a RunPod TCP port with an IP allow-list, or Option B.
* **Cost:** a pod bills while it runs. Stop it outside business hours if usage is office-hours only (the app keeps
  working without AI answers while it is stopped).

## Option B - Serverless (scales to zero, pay per second)

Better when usage is spread thin. Create two Serverless endpoints with RunPod's *vLLM* worker template - one for the chat model, one
for the embedding model - then:
```
AI_LLM_BASE_URL=https://api.runpod.ai/v2/<chat-endpoint-id>/openai/v1
AI_LLM_API_KEY=<your RunPod API key>
AI_EMBED_BASE_URL=https://api.runpod.ai/v2/<embed-endpoint-id>/openai/v1
AI_EMBED_API_KEY=<your RunPod API key>
```
Set "Active workers" to 1 during office hours if you cannot accept a cold start of a minute or two on the first question.
The `tsheet-gpu` image is not needed for this option.

## Changing the embedding model later
Vectors from different embedding models cannot be mixed. If you change `AI_EMBED_MODEL` / `AI_EMBED_DIM`, re-index
the documents (AI powered Search) and drop the old Milvus collection or change `RAG_MILVUS_COLLECTION`.
