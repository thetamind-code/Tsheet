"""National holidays for the Leave Calendars: each person sees their own organization's holidays
(the organization's holiday list is set up by the superuser in Org Settings)."""
from datetime import date, datetime

from fastapi import APIRouter, Depends, Query

from app.db.database import Database, get_db
from app.dependencies import get_current_user
from app.services import org_scope

router = APIRouter(prefix="/holidays", tags=["holidays"])


def day_str(v) -> str:
    if isinstance(v, str):
        return v[:10]
    return (v.date() if isinstance(v, datetime) else v).isoformat()


@router.get("")
def list_holidays(from_: date = Query(alias="from"), to: date = Query(),
                  organization_id: str | None = Query(default=None),
                  user=Depends(get_current_user), db: Database = Depends(get_db)):
    """Holidays of the caller's organization inside a date range (what the calendars paint).
    The superuser has no organization of their own and can pass `organization_id` to look at one."""
    org = organization_id if (user["role"] == "admin" and user.get("is_superuser")) else org_scope.home_org(db, user)
    if not org:
        return {"country": None, "currency": None, "holidays": []}
    st = db.fetch_one("SELECT country_code, currency FROM organization_settings WHERE organization_id = ?", (org,))
    rows = db.fetch_all(
        "SELECT id, holiday_date, name FROM holidays WHERE organization_id = ? AND holiday_date >= ? AND holiday_date <= ? "
        "ORDER BY holiday_date", (org, from_.isoformat(), to.isoformat()))
    return {"country": (st or {}).get("country_code"), "currency": (st or {}).get("currency"),
            "holidays": [{"id": r["id"], "date": day_str(r["holiday_date"]), "name": r["name"]} for r in rows]}
