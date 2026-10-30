"""Pure date rules for leaves: no database, no web framework."""
from datetime import date, timedelta


def is_weekend(d: date) -> bool:
    return d.weekday() >= 5


def each_day(a: date, b: date):
    d = a
    while d <= b:
        yield d
        d += timedelta(days=1)


def working_days(from_date: date, to_date: date, day_part: str = "full") -> float:
    """Mon to Fri days in the range. A half day counts 0.5 (single date only)."""
    if from_date == to_date and day_part != "full":
        return 0.0 if is_weekend(from_date) else 0.5
    return float(sum(1 for d in each_day(from_date, to_date) if not is_weekend(d)))


def ranges_conflict(a_from: date, a_to: date, a_part: str, b_from: date, b_to: date, b_part: str) -> bool:
    """True when two leaves share a working day. A morning and an afternoon half on one day do not clash."""
    lo, hi = max(a_from, b_from), min(a_to, b_to)
    if hi < lo:
        return False
    if (a_from == a_to == b_from == b_to and a_part != "full" and b_part != "full" and a_part != b_part):
        return False
    return any(not is_weekend(d) for d in each_day(lo, hi))


def days_in_year(from_date: date, to_date: date, day_part: str, year: int) -> float:
    lo, hi = max(from_date, date(year, 1, 1)), min(to_date, date(year, 12, 31))
    if hi < lo:
        return 0.0
    if from_date == to_date and day_part != "full":
        return 0.5
    return float(sum(1 for d in each_day(lo, hi) if not is_weekend(d)))
