"""Conversational insights: sentence -> chart spec (AI model, or keyword parser) -> data."""
import logging
from datetime import date
from typing import Optional

from app.core.config import settings
from app.db.database import Database
from app.dependencies import is_superuser
from app.services import insights_catalog as cat, insights_llm as llm, insights_query

log = logging.getLogger("tsheet.insights")


def _fmt(v: float, unit: str) -> str:
    return f"{v:,.1f}{unit}".replace(".0" + unit, unit) if unit else f"{v:,.2f}".rstrip("0").rstrip(".")


def _summary(spec: dict, data: dict) -> str:
    if not data["labels"]:
        return "No data matched that request."
    if not spec["group_by"]:
        parts = [f"{x['name']}: {_fmt(x['values'][0], x['unit'])}" for x in data["series"]]
        when = f" ({cat.PERIODS[spec['period']]})" if spec["period"] != "all_time" else ""
        return "; ".join(parts) + when + "."
    first = data["series"][0]
    pairs = list(zip(data["labels"], first["values"]))
    total = sum(first["values"])
    ds = cat.DATASETS[spec["dataset"]]
    unit = first["unit"]
    if first["key"] == "avg_bill_rate":
        return f"{len(pairs)} groups; highest is {max(pairs, key=lambda p: p[1])[0]} at {_fmt(max(v for _l, v in pairs), '')}."
    top = max(pairs, key=lambda p: p[1])
    share = f" ({round(top[1] / total * 100)}%)" if total and len(pairs) > 1 and not ds.dims[spec["group_by"]].time else ""
    return f"{_fmt(total, unit)} in total across {len(pairs)} {'periods' if ds.dims[spec['group_by']].time else 'groups'}; highest is {top[0]} with {_fmt(top[1], unit)}{share}."


def scope_for(user: dict) -> Optional[str]:
    """An admin tied to one organization only sees that organization's data; the superuser (or an unscoped admin) sees all."""
    if is_superuser(user):
        return None
    return user.get("organization_id")


def status() -> dict:
    return llm.probe()


def build_chart(db: Database, user: dict, prompt: str, previous: Optional[dict] = None, today: Optional[date] = None) -> dict:
    today = today or date.today()
    prompt = (prompt or "").strip()
    if not prompt:
        return {"ok": False, "message": "Describe the chart you want."}
    if previous:
        try:
            previous = cat.normalize(previous, today)
        except cat.SpecError:
            previous = None

    warnings: list[str] = []
    spec: Optional[dict] = None
    info: dict = {}

    try:
        if llm.configured():
            try:
                spec, info = llm.ask_model(prompt, previous, today)
            except llm.LlmUnavailable as e:
                log.warning("Insights model unavailable: %s", e)
                if not settings.INSIGHTS_LLM_FALLBACK_TO_RULES:
                    return {"ok": False, "message": f"The AI model isn't available right now. {e}"}
                warnings.append(f"The AI model wasn't available ({e}) so I used basic keyword matching instead.")
        if spec is None:
            spec = cat.normalize(llm.parse_rules(prompt, previous, today), today)
            info = {"engine": "keywords", "model": None, "seconds": 0}
    except cat.SpecError as e:
        return {"ok": False, "message": str(e), "warnings": warnings}

    try:
        data = insights_query.run(db, spec, organization_id=scope_for(user), today=today)
    except Exception:
        log.exception("Insights query failed for spec %s", spec)
        return {"ok": False, "message": "I understood the request but couldn't read that data. Try rephrasing it.", "warnings": warnings}

    ds = cat.DATASETS[spec["dataset"]]
    units = {s["unit"] for s in data["series"]}
    return {
        "ok": True,
        "message": _summary(spec, data),
        "title": spec["title"],
        "chart": spec["chart"],
        "spec": spec,
        "unit": units.pop() if len(units) == 1 else "",
        "dataset_label": ds.label,
        "period_label": cat.PERIODS[spec["period"]] if spec["period"] != "all_time" else "",
        "engine": info,
        "warnings": warnings,
        **data,
    }
