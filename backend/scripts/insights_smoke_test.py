"""
Smoke test for the AI model behind Advanced Insights (conversational charts).

Sends the example requests to the configured model, checks that each answer becomes a valid chart spec and
prints how long it took. Use it to compare a local CPU model with a GPU server.

    # uses INSIGHTS_LLM_* from backend/.env, or override on the command line:
    python -m scripts.insights_smoke_test
    python -m scripts.insights_smoke_test --url http://localhost:11434/v1 --model qwen2.5:3b-instruct
    python -m scripts.insights_smoke_test --url https://<pod-id>-8000.proxy.runpod.net/v1 --model Qwen/Qwen2.5-7B-Instruct --key <api key>
"""
import argparse
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import settings
from app.services import insights_catalog as cat, insights_llm as llm

CASES = [
    ("Bar chart of logged hours by project for the last 90 days", {"dataset": "hours", "group_by": "project"}),
    ("Weekly approved vs. submitted hours as a line chart", {"dataset": "hours", "chart": "line", "group_by": "week"}),
    ("Pie chart of users by role", {"dataset": "users", "chart": "pie", "group_by": "role"}),
    ("Top 5 employees by hours this quarter", {"dataset": "hours", "group_by": "employee", "period": "this_quarter", "limit": 5}),
    ("Assignments per project role as a column chart", {"dataset": "assignments", "chart": "column", "group_by": "project_role"}),
    ("How many tasks are blocked, by project?", {"dataset": "tasks", "group_by": "project"}),
    ("Show me last month's approved hours per manager", {"dataset": "hours", "group_by": "manager", "period": "last_month"}),
    ("What is the weather in Chennai?", "error"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url"), ap.add_argument("--model"), ap.add_argument("--key")
    ap.add_argument("--timeout", type=int)
    a = ap.parse_args()
    if a.url:
        settings.INSIGHTS_LLM_BASE_URL = a.url
    if a.model:
        settings.INSIGHTS_LLM_MODEL = a.model
    if a.key:
        settings.INSIGHTS_LLM_API_KEY = a.key
    if a.timeout:
        settings.INSIGHTS_LLM_TIMEOUT_SECONDS = a.timeout
    if not llm.configured():
        sys.exit("No model configured. Set INSIGHTS_LLM_BASE_URL (or pass --url).")

    print(f"Model: {settings.INSIGHTS_LLM_MODEL} @ {settings.INSIGHTS_LLM_BASE_URL}")
    print(llm.probe()["detail"], "\n")
    passed, total_s = 0, 0.0
    for prompt, expect in CASES:
        started = time.monotonic()
        try:
            spec, _info = llm.ask_model(prompt, None, date.today())
            result = "error" if expect == "error" else spec
            problems = ["expected a refusal but got a chart"] if expect == "error" else [
                f"{k}={spec.get(k)!r} (wanted {v!r})" for k, v in expect.items() if spec.get(k) != v
            ]
        except cat.SpecError as e:
            result, problems = f"refused: {e}", [] if expect == "error" else [f"refused a valid request: {e}"]
        except llm.LlmUnavailable as e:
            result, problems = f"FAILED: {e}", [str(e)]
        took = time.monotonic() - started
        total_s += took
        passed += not problems
        print(f"{'OK  ' if not problems else 'DIFF'} {took:5.1f}s  {prompt}")
        if problems:
            print("       ", "; ".join(problems))
        print("       ", result if isinstance(result, str) else {k: result[k] for k in ("chart", "dataset", "measures", "group_by", "filters", "period", "limit")})
    print(f"\n{passed}/{len(CASES)} as expected, {total_s / len(CASES):.1f}s per request on average.")
    print("A DIFF is not always wrong (a different but valid chart); read the spec. Many DIFFs means a bigger model is needed.")


if __name__ == "__main__":
    main()
