"""Org Settings (superuser, or the admin of that organization): per organization, the country whose national holidays its Leave Calendars show
(plus that organization's editable holiday list) and its default currency."""
from datetime import date
from datetime import date as _date
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from app.core.security import new_uuid, utcnow_iso
from app.db.database import Database, get_db
from app.dependencies import require_admin
from app.gateway.errors import ConflictError, NotFoundError
from app.services import org_scope
from app.routers.holidays import day_str
from app.services import holiday_import, fx_service
from app.services.leave_import import ImportFileError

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
    return db.fetch_one("SELECT country_code, currency, idle_timeout_minutes FROM organization_settings WHERE organization_id = ?", (org_id,)) or {}


def _holidays(db: Database, org_id: str, year: int) -> list[dict]:
    rows = db.fetch_all("SELECT id, holiday_date, name FROM holidays WHERE organization_id = ? AND holiday_date >= ? "
                        "AND holiday_date <= ? ORDER BY holiday_date", (org_id, f"{year}-01-01", f"{year}-12-31"))
    return [{"id": r["id"], "date": day_str(r["holiday_date"]), "name": r["name"]} for r in rows]


@router.get("/{org_id}/fx-rate")
def fx_rate(org_id: str, currency: str = Query(min_length=3, max_length=3), db: Database = Depends(get_db)):
    """Live USD rate for a currency (what the Org Settings page shows beside the currency picker)."""
    _org(db, org_id)
    return fx_service.rate_for(currency)


@router.get("/{org_id}")
def get_settings(org_id: str, year: int = Query(default_factory=lambda: date.today().year, ge=2000, le=2100),
                 db: Database = Depends(get_db)):
    org = _org(db, org_id)
    st = _settings(db, org_id)
    fx_service.warm()  # start loading the exchange-rate table now, so the page's /fx-rate request finds it ready
    return {"organization_id": org["id"], "organization_name": org["name"], "country": st.get("country_code"),
            "currency": st.get("currency"), "idle_timeout_minutes": st.get("idle_timeout_minutes"), "countries": supported_countries(), "currencies": CURRENCIES,
            "year": year, "holidays": _holidays(db, org_id, year)}


class SettingsIn(BaseModel):
    country: Optional[str] = Field(default=None, max_length=2)
    currency: Optional[str] = Field(default=None, max_length=3)
    # Minutes of inactivity before the organization's people are signed out; empty / 0 = never.
    idle_timeout_minutes: Optional[int] = Field(default=None, ge=0, le=1440)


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
    existing = db.fetch_one("SELECT idle_timeout_minutes FROM organization_settings WHERE organization_id = ?", (org_id,))
    if "idle_timeout_minutes" in body.model_fields_set:
        idle = body.idle_timeout_minutes or None
        if idle is not None and idle < 5:
            raise ConflictError("The idle timeout must be at least 5 minutes (or empty for no timeout).")
    else:
        idle = (existing or {}).get("idle_timeout_minutes")  # not sent: keep what is saved
    now = utcnow_iso()
    if existing is not None:
        db.execute_write("UPDATE organization_settings SET country_code = ?, currency = ?, idle_timeout_minutes = ?, updated_at = ? WHERE organization_id = ?",
                         (country, currency, idle, now, org_id))
    else:
        db.execute_write("INSERT INTO organization_settings (organization_id, country_code, currency, idle_timeout_minutes, updated_at) VALUES (?, ?, ?, ?, ?)",
                         (org_id, country, currency, idle, now))
    db.commit()
    return {"country": country, "currency": currency, "idle_timeout_minutes": idle}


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


class HolidayPatch(BaseModel):
    date: Optional[_date] = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=150)


@router.patch("/{org_id}/holidays/{holiday_id}")
def edit_holiday(org_id: str, holiday_id: str, body: HolidayPatch, db: Database = Depends(get_db)):
    row = db.fetch_one("SELECT id, holiday_date, name FROM holidays WHERE id = ? AND organization_id = ?", (holiday_id, org_id))
    if not row:
        raise NotFoundError("Holiday not found.")
    new_date = body.date.isoformat() if body.date else day_str(row["holiday_date"])
    new_name = body.name.strip() if body.name else row["name"]
    if not new_name:
        raise ConflictError("Name can't be empty.")
    if new_date != day_str(row["holiday_date"]) and db.fetch_one(
            "SELECT id FROM holidays WHERE organization_id = ? AND holiday_date = ? AND id <> ?", (org_id, new_date, holiday_id)):
        raise ConflictError("There is already a holiday on that date.")
    db.execute_write("UPDATE holidays SET holiday_date = ?, name = ? WHERE id = ?", (new_date, new_name, holiday_id))
    db.commit()
    return {"id": holiday_id, "date": new_date, "name": new_name}


# ---- .xlsx import -----------------------------------------------------------------------------

@router.get("/{org_id}/holidays-template")
def holiday_template(org_id: str, year: Optional[int] = Query(default=None, ge=2000, le=2100), db: Database = Depends(get_db)):
    """The upload template. Pre-filled with the organization's holidays for `year` (so they can be edited and re-uploaded);
    if there are none yet, with the country's official holidays for that year; otherwise one example row."""
    _org(db, org_id)
    year = year or date.today().year
    rows = [(date.fromisoformat(h["date"]), h["name"]) for h in _holidays(db, org_id, year)]
    if not rows:
        country = _settings(db, org_id).get("country_code")
        if country:
            try:
                import holidays as _h
                rows = sorted(_h.country_holidays(country, years=year).items())
            except Exception:
                rows = []
    return Response(
        content=holiday_import.template(rows, year),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="holidays-template.xlsx"'},
    )


async def _read(file: UploadFile) -> bytes:
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise HTTPException(400, "Upload an .xlsx file")
    data = await file.read(holiday_import.MAX_BYTES + 1)
    if len(data) > holiday_import.MAX_BYTES:
        raise HTTPException(413, "File is larger than 1 MB")
    return data


def _existing(db: Database, org_id: str) -> dict[str, str]:
    return {day_str(r["holiday_date"]): r["name"] for r in
            db.fetch_all("SELECT holiday_date, name FROM holidays WHERE organization_id = ?", (org_id,))}


@router.post("/{org_id}/holidays-import/preview")
async def import_preview(org_id: str, file: UploadFile = File(...), db: Database = Depends(get_db)):
    _org(db, org_id)
    data = await _read(file)
    try:
        rows = holiday_import.parse(data, _existing(db, org_id))
    except ImportFileError as e:
        raise HTTPException(400, str(e))
    return {"rows": rows, "new": sum(r["status"] == "new" for r in rows),
            "update": sum(r["status"] == "update" for r in rows), "problems": sum(r["status"] == "error" for r in rows)}


@router.post("/{org_id}/holidays-import")
async def import_holidays(org_id: str, file: UploadFile = File(...), db: Database = Depends(get_db)):
    """Adds new dates and renames existing ones; rows with problems are skipped. Validated again here."""
    _org(db, org_id)
    data = await _read(file)
    try:
        rows = holiday_import.parse(data, _existing(db, org_id))
    except ImportFileError as e:
        raise HTTPException(400, str(e))
    added = updated = 0
    for r in rows:
        if r["status"] == "new":
            db.execute_write("INSERT INTO holidays (id, organization_id, holiday_date, name, created_at) VALUES (?, ?, ?, ?, ?)",
                             (new_uuid(), org_id, r["date"], r["name"], utcnow_iso()))
            added += 1
        elif r["status"] == "update":
            db.execute_write("UPDATE holidays SET name = ? WHERE organization_id = ? AND holiday_date = ?", (r["name"], org_id, r["date"]))
            updated += 1
    db.commit()
    return {"added": added, "updated": updated, "skipped": sum(r["status"] == "error" for r in rows)}
