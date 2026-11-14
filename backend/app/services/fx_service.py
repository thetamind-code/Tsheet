"""USD exchange rates for the Org Settings page.

Source: ExchangeRate-API's open endpoint (no key; refreshes once a day; caching allowed; attribution link required,
which the page shows). The whole table is cached for an hour so we make at most ~24 outbound calls a day no matter
how many people open the page. If the provider is down we keep serving the last table we have, flagged as stale.
To switch to a paid real-time provider, replace `_download()`: it only has to return ({CODE: units per 1 USD}, as_of).
"""
import threading
import time
from typing import Optional

import httpx

from app.gateway.errors import AppError, NotFoundError

URL = "https://open.er-api.com/v6/latest/USD"
SOURCE_NAME = "Exchange Rate API"
SOURCE_URL = "https://www.exchangerate-api.com"
TTL_SECONDS = 3600
TIMEOUT_SECONDS = 6

_lock = threading.Lock()
_cache: dict = {"rates": None, "as_of": None, "next_update": None, "fetched": 0.0}


def _download() -> tuple[dict[str, float], Optional[str], Optional[str]]:
    r = httpx.get(URL, timeout=TIMEOUT_SECONDS, headers={"User-Agent": "Tsheet/1.0"})
    r.raise_for_status()
    data = r.json()
    if data.get("result") != "success" or not isinstance(data.get("rates"), dict):
        raise ValueError(f"unexpected response: {data.get('error-type', 'no rates')}")
    rates = {str(k).upper(): float(v) for k, v in data["rates"].items() if isinstance(v, (int, float)) and v > 0}
    return rates, data.get("time_last_update_utc"), data.get("time_next_update_utc")


def _table() -> tuple[dict, Optional[str], Optional[str], bool]:
    """(rates, as_of, next_update, stale)"""
    with _lock:
        fresh = _cache["rates"] and time.time() - _cache["fetched"] < TTL_SECONDS
        if not fresh:
            try:
                rates, as_of, nxt = _download()
                _cache.update(rates=rates, as_of=as_of, next_update=nxt, fetched=time.time())
            except Exception:
                if not _cache["rates"]:
                    raise AppError("Live exchange rates are unavailable right now. Please try again in a moment.",
                                   code="FX_UNAVAILABLE", status_code=503)
                return _cache["rates"], _cache["as_of"], _cache["next_update"], True
        return _cache["rates"], _cache["as_of"], _cache["next_update"], False


def rate_for(currency: str) -> dict:
    cur = (currency or "").strip().upper()
    if len(cur) != 3 or not cur.isalpha():
        raise AppError("Currency must be a 3-letter code such as INR or USD.", code="VALIDATION_ERROR", status_code=422)
    rates, as_of, nxt, stale = _table()
    if cur == "USD":
        per_usd = 1.0
    elif cur in rates:
        per_usd = rates[cur]
    else:
        raise NotFoundError(f"No exchange rate is published for {cur}.")
    return {
        "base": "USD", "currency": cur,
        "per_usd": per_usd,                 # 1 USD = per_usd CUR
        "usd_per_unit": 1.0 / per_usd,      # 1 CUR = usd_per_unit USD
        "as_of": as_of, "next_update": nxt, "stale": stale,
        "source": SOURCE_NAME, "source_url": SOURCE_URL,
    }
