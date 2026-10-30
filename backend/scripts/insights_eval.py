"""
How accurate is chart-building? Scores the stored examples (app/data/insights_examples.jsonl).

  python -m scripts.insights_eval --rules                 score the built-in keyword parser (no model needed)
  python -m scripts.insights_eval --model --limit 60      score the configured AI model (uses INSIGHTS_LLM_* settings),
                                                          with few-shot examples picked from the TRAIN split only
  options: --split eval|train|all (default eval)   --no-shots (model without retrieved examples)   --show-failures N

A spec counts as correct when dataset, measures, group_by, chart and filters all match (period/sort/limit are reported
separately because people phrase those loosely).
"""
import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services import insights_catalog as cat
from app.services import insights_llm as llm

TODAY = date(2026, 10, 16)
FIELDS = ("dataset", "measures", "group_by", "chart", "filters", "period", "sort", "limit")


def norm_filters(f):
    return {k: sorted(v) if isinstance(v, list) else v for k, v in (f or {}).items()}


def same(a, b, field):
    if field == "filters":
        return {k: (str(v).lower() if not isinstance(v, list) else v) for k, v in norm_filters(a.get(field)).items()} == \
               {k: (str(v).lower() if not isinstance(v, list) else v) for k, v in norm_filters(b.get(field)).items()}
    if field == "measures":
        return list(a.get(field) or []) == list(b.get(field) or [])
    return a.get(field) == b.get(field)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--split", default="eval", choices=["eval", "train", "all"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-shots", action="store_true")
    ap.add_argument("--show-failures", type=int, default=10)
    a = ap.parse_args()
    if not (a.rules or a.model):
        ap.error("choose --rules or --model")

    all_ex = llm.load_examples()
    rows = [e for e in all_ex if a.split == "all" or e.get("split") == a.split]
    if a.limit:
        rows = rows[:: max(1, len(rows) // a.limit)][: a.limit]
    # for model scoring, only show examples from the train split so we never leak the answer
    train_only = [e for e in all_ex if e.get("split") == "train"]
    if a.model and not llm.configured():
        sys.exit("INSIGHTS_LLM_BASE_URL is not set.")

    hits = defaultdict(int)
    total = full = errors_ok = errors_n = 0
    kind_total, kind_full = defaultdict(int), defaultdict(int)
    failures = []
    started = time.monotonic()
    for e in rows:
        kind = "refusal" if "error" in e else ("follow-up" if e.get("previous") else "fresh")
        got, err = None, None
        try:
            if a.rules:
                got = cat.normalize(llm.parse_rules(e["prompt"], e.get("previous"), TODAY), TODAY)
            else:
                shots = None if a.no_shots else _pick(train_only, e)
                msgs = [{"role": "system", "content": llm.system_prompt(TODAY, shots if shots is not None else None)},
                        {"role": "user", "content": llm.user_prompt(e["prompt"], e.get("previous"))}]
                raw = llm.call_model(msgs)
                if raw.get("error"):
                    err = str(raw["error"])
                else:
                    got = cat.normalize(raw, TODAY)
        except cat.SpecError as ex:
            err = str(ex)
        except llm.LlmUnavailable as ex:
            sys.exit(f"Model unavailable: {ex}")
        kind_total[kind] += 1
        if kind == "refusal":
            errors_n += 1
            ok = got is None
            errors_ok += ok
            kind_full[kind] += ok
            if not ok:
                failures.append((e["prompt"], "should refuse", got and got["title"]))
            continue
        total += 1
        if got is None:
            failures.append((e["prompt"], e["spec"]["dataset"] + "/" + ",".join(e["spec"]["measures"]) + "/" + e["spec"]["group_by"], f"error: {err}"))
            continue
        core_ok = True
        for f in FIELDS:
            if same(got, e["spec"], f):
                hits[f] += 1
            elif f in ("dataset", "measures", "group_by", "chart", "filters"):
                core_ok = False
        if core_ok:
            full += 1
            kind_full[kind] += 1
        else:
            failures.append((e["prompt"], _short(e["spec"]), _short(got)))
    secs = time.monotonic() - started
    print(f"{'model' if a.model else 'keyword parser'} on the {a.split} split: {len(rows)} examples in {secs:.0f}s")
    if total:
        print(f"  charts fully right (dataset+measures+group_by+chart+filters): {full}/{total} = {100 * full / total:.0f}%")
        for f in FIELDS:
            print(f"    {f:9} {100 * hits[f] / total:5.1f}%")
    for k in ("fresh", "follow-up", "refusal"):
        if kind_total[k]:
            print(f"  {k:10} {kind_full[k]}/{kind_total[k]}")
    for p, want, got in failures[: a.show_failures]:
        print(f"  ✗ {p!r}\n      want {want}\n      got  {got}")


def _short(s):
    return f"{s['dataset']}/{','.join(s['measures'])}/{s['group_by']}/{s['chart']}/{json.dumps(s.get('filters') or {})}"


def _pick(train, e):
    saved = llm._examples_cache
    llm._examples_cache = train
    try:
        return llm.pick_examples(e["prompt"], e.get("previous"), exclude_prompt=e["prompt"]) or None
    finally:
        llm._examples_cache = saved


if __name__ == "__main__":
    main()
