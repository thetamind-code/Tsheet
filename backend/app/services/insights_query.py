"""Compiles a normalized chart spec (see insights_catalog) into one parameterized SELECT and runs it.
Only names from the catalog are ever put into the SQL text; every user-supplied value is a bound parameter."""
from datetime import date
from typing import Optional

from app.db.database import Database
from app.services.insights_catalog import DATASETS, resolve_period


def build_sql(spec: dict, *, organization_id: Optional[str], today: date, engine: str = "sqlite") -> tuple[str, list]:
    ds = DATASETS[spec["dataset"]]
    dim = ds.dims[spec["group_by"]] if spec["group_by"] else None
    where: list[str] = []
    params: list = []

    if organization_id and ds.org_sql:
        where.append(ds.org_sql)
        params += [organization_id] * ds.org_params

    window = resolve_period(spec["period"], today) if ds.date_col else None
    if window:
        where.append(f"{ds.date_col} >= ? AND {ds.date_col} <= ?")
        params += [window[0].isoformat(), window[1].isoformat() + "T23:59:59.999999"] if spec["dataset"] == "users" else [window[0].isoformat(), window[1].isoformat()]

    for name, value in spec["filters"].items():
        if name in ds.flags:
            sql, n = ds.flags[name]
            where.append(sql)
            params += [today.isoformat()] * n
            continue
        col, allowed = ds.filters[name]
        if allowed:
            where.append(f"{col} IN ({', '.join('?' for _ in value)})")
            params += list(value)
        else:
            where.append(f"LOWER({col}) LIKE ?")
            params.append(f"%{value.lower()}%")

    pick = lambda m: (ds.measures[m].sql_mysql if engine == "mysql" and ds.measures[m].sql_mysql else ds.measures[m].sql)
    measure_sql = ", ".join(f"{pick(m)} AS m{i}" for i, m in enumerate(spec["measures"]))
    if dim is None:  # a single number
        sql = f"SELECT {measure_sql} FROM {ds.from_sql}"
        if where:
            sql += " WHERE " + " AND ".join(where)
        return sql, params
    order = {
        "value_desc": "m0 DESC, label ASC",
        "value_asc": "m0 ASC, label ASC",
        "label_asc": "label ASC",
        "chronological": "label DESC",  # newest N, flipped back to oldest-first below
    }[spec["sort"]]
    sql = f"SELECT {dim.sql} AS label, {measure_sql} FROM {ds.from_sql}"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += f" GROUP BY {dim.sql} ORDER BY {order} LIMIT {int(spec['limit'])}"
    return sql, params


def run(db: Database, spec: dict, *, organization_id: Optional[str], today: Optional[date] = None) -> dict:
    today = today or date.today()
    ds = DATASETS[spec["dataset"]]
    if ds.custom:
        from app.services import insights_utilization

        return insights_utilization.run(db, spec, organization_id=organization_id, today=today)
    sql, params = build_sql(spec, organization_id=organization_id, today=today, engine=db.engine)
    rows = db.fetch_all(sql, params)
    if not spec["group_by"]:
        row = rows[0] if rows else {}
        series = [{"key": m, "name": ds.measures[m].label, "unit": ds.measures[m].unit, "values": [round(float(row.get(f"m{i}") or 0), 2)]} for i, m in enumerate(spec["measures"])]
        return {"dimension": "", "labels": ["Total"], "series": series, "columns": [s["name"] for s in series], "rows": [[s["values"][0] for s in series]]}
    if spec["sort"] == "chronological":
        rows.reverse()

    def num(v) -> float:
        return round(float(v or 0), 2)

    pretty = ds.dims[spec["group_by"]].pretty
    labels = [
        ("(none)" if r["label"] is None else (str(r["label"]).replace("_", " ").capitalize() if pretty else str(r["label"])))
        for r in rows
    ]
    series = [
        {"key": m, "name": ds.measures[m].label, "unit": ds.measures[m].unit, "values": [num(r[f"m{i}"]) for r in rows]}
        for i, m in enumerate(spec["measures"])
    ]
    return {
        "dimension": ds.dims[spec["group_by"]].label,
        "labels": labels,
        "series": series,
        "columns": [ds.dims[spec["group_by"]].label] + [s["name"] for s in series],
        "rows": [[labels[i]] + [s["values"][i] for s in series] for i in range(len(labels))],
    }
