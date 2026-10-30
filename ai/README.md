# AI model for Advanced Insights (conversational charts)

The Advanced Insights tab turns a sentence ("hours by project last month as a pie chart") into a chart.
The model only ever returns a small **chart description** (JSON). The backend validates it against a fixed list of
datasets and runs it as parameterized SQL, so the model never sees your data and can't run code or free-form SQL.

The backend talks to **any OpenAI-compatible chat endpoint**, so the same code runs on CPU or GPU — only three
settings in `backend/.env` change:

| | `INSIGHTS_LLM_BASE_URL` | `INSIGHTS_LLM_MODEL` | `INSIGHTS_LLM_API_KEY` |
|---|---|---|---|
| Local CPU (Ollama) | `http://localhost:11434/v1` | `qwen2.5:3b-instruct` | *(empty)* |
| GPU (vLLM on RunPod) | `https://<pod-id>-8000.proxy.runpod.net/v1` | `Qwen/Qwen2.5-7B-Instruct` | the key you started vLLM with |
| No model | *(empty)* | | keyword matching only |

If the model can't be reached, the tab falls back to simple keyword matching (and says so), so charts keep working.

## 1. Local test on CPU (Ollama)

```bash
docker compose -f ai/docker-compose.cpu.yml up -d          # downloads qwen2.5:3b-instruct (~2 GB) the first time
docker compose -f ai/docker-compose.cpu.yml logs -f ollama-pull   # wait for "success"
```

Put the CPU settings from the table in `backend/.env` and restart the backend. If the backend runs **in Docker**,
`localhost` means the backend container itself: use `http://host.docker.internal:11434/v1`, or add the `ollama`
service to your own compose file and use `http://ollama:11434/v1`.

Expect roughly 5–30 seconds per chart for a 3B model on a laptop CPU (needs ~4 GB free RAM). Smaller/faster:
`qwen2.5:1.5b-instruct`. Better but slower on CPU: `qwen2.5:7b-instruct` (~8 GB RAM).

## 2. GPU on RunPod (vLLM)

1. RunPod → **Pods → Deploy**. Pick a GPU with ≥ 16 GB (e.g. RTX A4000/A5000/4090) for a 7B model.
2. Template: **Custom** → image `vllm/vllm-openai:latest` (or RunPod's *vLLM* template).
3. **Container start command / args**:
   ```
   --model Qwen/Qwen2.5-7B-Instruct --max-model-len 4096 --api-key <make-up-a-long-secret>
   ```
4. **Expose HTTP port** `8000`. Container disk ≥ 30 GB; add a volume mounted at `/root/.cache/huggingface` if you
   want restarts to skip the download.
5. When the pod is running, the endpoint is `https://<pod-id>-8000.proxy.runpod.net/v1`. Check it:
   ```bash
   curl -H "Authorization: Bearer <secret>" https://<pod-id>-8000.proxy.runpod.net/v1/models
   ```
6. Put the GPU settings from the table in `backend/.env` and restart the backend.

Cost control: a pod bills while it runs. Stop it when you're not testing, or use **RunPod Serverless (vLLM worker)** —
it exposes the same OpenAI-compatible `/v1` URL under `https://api.runpod.ai/v2/<endpoint-id>/openai/v1` and scales to zero.
Any other GPU host works the same way (Lambda, Vast.ai, your own server): run vLLM, use its `/v1` URL.
`ai/docker-compose.gpu.yml` does this on a machine where you already have Docker + the NVIDIA runtime.

## 3. Check that a model works

From `backend/` (or `docker compose exec backend ...`):

```bash
python -m scripts.insights_smoke_test                                   # uses backend/.env
python -m scripts.insights_smoke_test --url http://localhost:11434/v1 --model qwen2.5:3b-instruct
python -m scripts.insights_smoke_test --url https://<pod-id>-8000.proxy.runpod.net/v1 --model Qwen/Qwen2.5-7B-Instruct --key <secret>
```

It runs eight example requests (including one that should be refused), shows the chart spec each produced and the
time taken, so you can compare CPU and GPU. In the app, the Advanced Insights tab shows a dot with the model name
(green = reachable, red = unreachable → keyword fallback) and each chart's footer says which engine built it.

## Notes

- Data scope: an admin tied to one organization only gets that organization's data; the superuser gets everything.
- Privacy: only the user's sentence (and the previous chart spec for follow-ups) is sent to the model, never timesheet data.
- The feature is gated by the `advanced_insights` feature like the other admin reports.

## Improving accuracy (examples, eval, fine-tuning)

The model is shown the 6 stored examples most similar to each question (few-shot), picked from
`backend/app/data/insights_examples.jsonl`. If that file is missing, 5 fixed examples are used instead.

```bash
cd backend
python -m scripts.generate_insights_examples   # rebuild ~860 examples (+ ai/training/insights_finetune.jsonl); re-run after changing the catalog
python -m scripts.insights_eval --rules        # accuracy of the keyword fallback (no model needed)
python -m scripts.insights_eval --model --limit 60   # accuracy of the configured model, with retrieved examples
python -m scripts.insights_eval --model --no-shots   # same, without examples (shows how much they help)
```

Add your own real questions to `backend/app/data/insights_extra.jsonl` (one JSON per line:
`{"prompt": "...", "spec": {"dataset": "...", "measures": [...], "group_by": "...", "chart": "bar"}}`
or `{"prompt": "...", "error": "why it can't be charted"}`), re-run the generator, and they are validated, split and used.

Fine-tuning: `ai/training/insights_finetune.jsonl` is in chat format (system / user / assistant), usable with
Axolotl, Unsloth or TRL for a LoRA on Qwen2.5-3B/7B-Instruct. Train on all rows, then serve the merged model through
Ollama or vLLM and set `INSIGHTS_LLM_MODEL`. Retrieval alone usually gets a 7B model most of the way; fine-tune only if
the eval shows misses.
