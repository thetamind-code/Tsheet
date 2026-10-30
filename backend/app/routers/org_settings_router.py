"""Org Settings (superuser, or the admin of that organization): per organization, the country whose national holidays its Leave Calendars show
(plus that organization's editable holiday list) and its default currency."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database, get_db
from app.dependencies import require_admin
from app.gateway.errors import ConflictError, NotFoundError
from app.services import org_scope
from app.routers.holidays import day_str

def _guard(org_id: str, user: dict = Depends(require_admin)) -> dict:
    """The superuser reaches every organization; an admin only their own."""
    org_scope.ensure_org(user, org_id)
    return user


router = APIRouter(prefix="/org-settings", tags=["org-settings"], dependencies=[Depends(_guard)])

CURRENCIES = ["INR", "USD", "EUR", "GBP", "AED", "SGD", "AUD", "CAD", "JPY", "CHF", "CNY", "SAR", "ZAR", "NZD", "MYR"]


def supported_countries() -> list[str]:
    try:
        import holidays
        return sorted(c for c in holidays.list_supported_countries() if len(c) == 2 and c.isalpha())
    except ImportError:
        return []


def _org(db: Database, org_id: str) -> dict:
    org = db.fetch_one("SELECT id, name FROM organizations WHERE id = ?", (org_id,))
    if not org:
        raise NotFoundError("Organization not found.")
    return org


def _settings(db: Database, org_id: str) -> dict:
    return db.fetch_one("SELECT country_code, currency FROM organization_settings WHERE organization_id = ?", (org_id,)) or {}


def _holidays(db: Database, org_id: str, year: int) -> list[dict]:
    rows = db.fetch_all("SELECT id, holiday_date, name FROM holidays WHERE organization_id = ? AND holiday_date >= ? "
                        "AND holiday_date <= ? ORDER BY holiday_date", (org_id, f"{year}-01-01", f"{year}-12-31"))
    return [{"id": r["id"], "date": day_str(r["holiday_date"]), "name": r["name"]} for r in rows]


@router.get("/{org_id}")
def get_settings(org_id: str, year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
                 db: Database = Depends(get_db)):
    org = _org(db, org_id)
    st = _settings(db, org_id)
    return {"organization_id": org["id"], "organization_name": org["name"], "country": st.get("country_code"),
            "currency": st.get("currency"), "countries": supported_countries(), "currencies": CURRENCIES,
            "year": year, "holidays": _holidays(db, org_id, year)}


class SettingsIn(BaseModel):
    country: Optional[str] = Field(default=None, max_length=2)
    currency: Optional[str] = Field(default=None, max_length=3)


@router.put("/{org_id}")
def save_settings(org_id: str, body: SettingsIn, db: Database = Depends(get_db)):
    """Sets both values; an empty value clears it."""
    _org(db, org_id)
    country = (body.country or "").strip().upper() or None
    currency = (body.currency or "").strip().upper() or None
    if country and country not in supported_countries():
        raise ConflictError("That country isn't supported.")
    if currency and not (len(currency) == 3 and currency.isalpha()):
        raise ConflictError("Currency must be a 3-letter code such as INR or USD.")
    now = utcnow_iso()
    if db.fetch_one("SELECT 1 AS x FROM organization_settings WHERE organization_id = ?", (org_id,)):
        db.execute_write("UPDATE organization_settings SET country_code = ?, currency = ?, updated_at = ? WHERE organization_id = ?",
                         (country, currency, now, org_id))
    else:
        db.execute_write("INSERT INTO organization_settings (organization_id, country_code, currency, updated_at) VALUES (?, ?, ?, ?)",
                         (org_id, country, currency, now))
    db.commit()
    return {"country": country, "currency": currency}


class LoadIn(BaseModel):
    year: int = Field(ge=2000, le=2100)


@router.post("/{org_id}/holidays/load")
def load_year(org_id: str, body: LoadIn, db: Database = Depends(get_db)):
    """Add the organization's country's official holidays for a year. Days already listed are kept."""
    _org(db, org_id)
    country = _settings(db, org_id).get("country_code")
    if not country:
        raise ConflictError("Choose a country for this organization first.")
    try:
        import holidays
    except ImportError:
        raise ConflictError("The 'holidays' package isn't installed on the server (pip install holidays).")
    added = 0
    for day, name in sorted(holidays.country_holidays(country, years=body.year).items()):
        if db.fetch_one("SELECT id FROM holidays WHERE organization_id = ? AND holiday_date = ?", (org_id, day.isoformat())):
            continue
        db.execute_write("INSERT INTO holidays (id, organization_id, holiday_date, name, created_at) VALUES (?, ?, ?, ?, ?)",
                         (new_uuid(), org_id, day.isoformat(), name[:150], utcnow_iso()))
        added += 1
    db.commit()
    return {"added": added}


class HolidayIn(BaseModel):
    date: date
    name: str = Field(min_length=1, max_length=150)


@router.post("/{org_id}/holidays", status_code=201)
def add_holiday(org_id: str, body: HolidayIn, db: Database = Depends(get_db)):
    _org(db, org_id)
    if db.fetch_one("SELECT id FROM holidays WHERE organization_id = ? AND holiday_date = ?", (org_id, body.date.isoformat())):
        raise ConflictError("There is already a holiday on that date.")
    hid = new_uuid()
    db.execute_write("INSERT INTO holidays (id, organization_id, holiday_date, name, created_at) VALUES (?, ?, ?, ?, ?)",
                     (hid, org_id, body.date.isoformat(), body.name.strip(), utcnow_iso()))
    db.commit()
    return {"id": hid, "date": body.date.isoformat(), "name": body.name.strip()}


@router.delete("/{org_id}/holidays/{holiday_id}", status_code=204)
def delete_holiday(org_id: str, holiday_id: str, db: Database = Depends(get_db)):
    if not db.fetch_one("SELECT id FROM holidays WHERE id = ? AND organization_id = ?", (holiday_id, org_id)):
        raise NotFoundError("Holiday not found.")
    db.execute_write("DELETE FROM holidays WHERE id = ?", (holiday_id,))
    db.commit()
