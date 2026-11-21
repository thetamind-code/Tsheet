"""USD exchange rates for the Org Settings page.

Source: ExchangeRate-API's open endpoint (no key; refreshes once a day; caching allowed; attribution link required,
which the page shows). To switch to a paid real-time provider, replace `_download()`: it only has to return
({CODE: units per 1 USD}, as_of, next_update).

A request NEVER waits for the provider when it already has a table:
  * the cached table is served at once, even if it is older than TTL_SECONDS; a refresh runs in a background thread
    (only one at a time per worker process);
  * only the very first request of a worker that has nothing cached yet waits, and for at most FIRST_WAIT_SECONDS;
  * after a failed download no new attempt is made for RETRY_AFTER_SECONDS, so a provider outage or a blocked network
    can't make every request wait for the full timeout;
  * `stale` is True only when the table is older than STALE_AFTER_SECONDS (the provider publishes once a day).
"""
import threading
import time
from typing import Optional

import httpx

from app.gateway.errors import AppError, NotFoundError

URL = "https://open.er-api.com/v6/latest/USD"
SOURCE_NAME = "Exchange Rate API"
SOURCE_URL = "https://www.exchangerate-api.com"
TTL_SECONDS = 3600              # after this, refresh in the background (the old table keeps being served meanwhile)
STALE_AFTER_SECONDS = 26 * 3600  # older than this the provider has missed its daily update: flag the rate as stale
RETRY_AFTER_SECONDS = 60        # pause between download attempts after a failure
FIRST_WAIT_SECONDS = 3.0        # longest a request waits when this worker has no table at all yet
TIMEOUT = httpx.Timeout(4.0, connect=2.5)

_lock = threading.Lock()  # guards _cache only; never held while downloading
_cache: dict = {"rates": None, "as_of": None, "next_update": None, "fetched": 0.0, "failed_at": 0.0, "inflight": None}


def _download() -> tuple[dict[str, float], Optional[str], Optional[str]]:
    r = httpx.get(URL, timeout=TIMEOUT, headers={"User-Agent": "Tsheet/1.0"})
    r.raise_for_status()
    data = r.json()
    if data.get("result") != "success" or not isinstance(data.get("rates"), dict):
        raise ValueError(f"unexpected response: {data.get('error-type', 'no rates')}")
    rates = {str(k).upper(): float(v) for k, v in data["rates"].items() if isinstance(v, (int, float)) and v > 0}
    return rates, data.get("time_last_update_utc"), data.get("time_next_update_utc")


def _refresh(done: threading.Event) -> None:
    """Runs in a background thread."""
    try:
        rates, as_of, nxt = _download()
        with _lock:
            _cache.update(rates=rates, as_of=as_of, next_update=nxt, fetched=time.time(), failed_at=0.0)
    except Exception:
        with _lock:
            _cache["failed_at"] = time.time()
    finally:
        with _lock:
            _cache["inflight"] = None
        done.set()


def _kick() -> Optional[threading.Event]:
    """Start a background refresh unless one is already running or the last attempt failed a moment ago.
    Returns the event that is set when the running refresh ends, or None if nothing is running."""
    with _lock:
        if _cache["inflight"] is not None:
            return _cache["inflight"]
        if _cache["failed_at"] and time.time() - _cache["failed_at"] < RETRY_AFTER_SECONDS:
            return None
        done = threading.Event()
        _cache["inflight"] = done
    threading.Thread(target=_refresh, args=(done,), daemon=True, name="fx-refresh").start()
    return done


def warm() -> None:
    """Fire-and-forget: make sure a table is loaded or loading (called when the Org Settings page opens)."""
    with _lock:
        fresh = _cache["rates"] is not None and time.time() - _cache["fetched"] < TTL_SECONDS
    if not fresh:
        _kick()


def _table() -> tuple[dict, Optional[str], Optional[str], bool]:
    """(rates, as_of, next_update, stale)"""
    with _lock:
        rates, fetched = _cache["rates"], _cache["fetched"]
        as_of, nxt = _cache["as_of"], _cache["next_update"]
    age = time.time() - fetched
    if rates is not None:
        if age >= TTL_SECONDS:
            _kick()  # refresh in the background, answer now with what we have
        return rates, as_of, nxt, age >= STALE_AFTER_SECONDS
    # Nothing cached in this worker yet: wait a little for the first download, never for the full timeout.
    done = _kick()
    if done is not None:
        done.wait(FIRST_WAIT_SECONDS)
    with _lock:
        if _cache["rates"] is not None:
            return _cache["rates"], _cache["as_of"], _cache["next_update"], False
    raise AppError("Live exchange rates are loading. Please try again in a moment.", code="FX_UNAVAILABLE", status_code=503)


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
