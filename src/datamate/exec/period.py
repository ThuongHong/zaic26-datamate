"""Period kinds of the DSL -> inclusive (start, end) date ranges (rulebook §2). start None = from the beginning of the data."""
import calendar as _cal
import datetime as dt
import re
from functools import cache

import pandas as pd

from datamate.exec.spec import SpecError, validate_period

D = dt.date


def _date(v) -> D:
    return v if isinstance(v, D) and not isinstance(v, dt.datetime) else pd.Timestamp(v).date()


def _last_dom(y, m) -> int:
    return _cal.monthrange(y, m)[1]


def _month_range(y, m):
    return D(y, m, 1), D(y, m, _last_dom(y, m))


def _add_months(y, m, k):
    t = y * 12 + (m - 1) + k
    return t // 12, t % 12 + 1


def _shift_year(d: D, k: int) -> D:
    return D(d.year + k, d.month, min(d.day, _last_dom(d.year + k, d.month)))


@cache
def load_calendar(path: str) -> pd.DataFrame:
    return pd.read_csv(path, parse_dates=["date"])


def tet_range(year: int, cal: pd.DataFrame):
    """23 tháng Chạp (lunar year-1) -> mùng 10 tháng Giêng (lunar year), as solar dates."""
    c = cal[~cal["lunar_leap"].astype(str).str.lower().eq("true")]
    a = c[(c.lunar_year == year - 1) & (c.lunar_month == 12) & (c.lunar_day == 23)]
    b = c[(c.lunar_year == year) & (c.lunar_month == 1) & (c.lunar_day == 10)]
    if a.empty or b.empty:
        raise SpecError(f"calendar has no Tết {year}")
    return a.iloc[0]["date"].date(), b.iloc[0]["date"].date()


def _rel(v, t):
    """A date value written as a relative word means the question's as-of date, never the machine clock."""
    w = str(v).strip().lower() if isinstance(v, str) else None
    return t if w == "today" else t - dt.timedelta(1) if w == "yesterday" else v


def resolve(p: dict, as_of, cal=None):
    validate_period(p)
    t, k = _date(as_of), p["kind"]
    p = {**p, **{f: _rel(p[f], t) for f in ("date", "from", "to") if f in p}}
    if k == "all":
        return None, t
    if k == "day":
        return _date(p["date"]), _date(p["date"])
    if k == "range":
        start, end = _date(p["from"]), _date(p["to"])
        # A month-only endpoint denotes the whole month, not its first day.
        if isinstance(p["to"], str) and re.fullmatch(r"\d{4}-\d{2}", p["to"]):
            end = D(end.year, end.month, _last_dom(end.year, end.month))
        return start, end
    if k == "until":
        return None, _date(p["date"])
    if k == "today":
        return t, t
    if k == "yesterday":
        return t - dt.timedelta(1), t - dt.timedelta(1)
    if k == "this_week":
        return t - dt.timedelta(t.weekday()), t
    if k == "last_week":
        s = t - dt.timedelta(t.weekday() + 7)
        return s, s + dt.timedelta(6)
    if k == "this_month":
        return D(t.year, t.month, 1), t
    if k == "last_month":
        return _month_range(*_add_months(t.year, t.month, -1))
    if k == "last_n_days":
        return t - dt.timedelta(int(p["n"]) - 1), t
    if k == "ytd":
        return D(t.year, 1, 1), t
    if k == "year":
        return D(int(p["year"]), 1, 1), D(int(p["year"]), 12, 31)
    if k == "month":
        m = p["month"]
        if isinstance(m, str) and "-" in m:
            y, mm = map(int, m.split("-"))
        else:  # month without year: this year unless after today
            mm = int(m)
            y = t.year if D(t.year, mm, 1) <= t else t.year - 1
        return _month_range(y, mm)
    if k == "quarter":
        q = int(p["q"])
        y = int(p["year"]) if p.get("year") is not None else (t.year if D(t.year, 3 * q - 2, 1) <= t else t.year - 1)
        return D(y, 3 * q - 2, 1), _month_range(y, 3 * q)[1]
    if k == "tet":
        if cal is None:
            raise SpecError("tet needs the calendar")
        return tet_range(int(p["year"]), cal)
    raise SpecError(f"unhandled period {k}")


def previous(p: dict, as_of, cal=None):
    """Range the rulebook compares against: this_month -> same number of days of last month; tet -> same length right before it."""
    t, k = _date(as_of), p["kind"]
    s, e = resolve(p, t, cal)
    if s is None:
        raise SpecError(f"period {k} has no previous")
    n = (e - s).days + 1
    if k == "this_month":
        y, m = _add_months(t.year, t.month, -1)
        return D(y, m, 1), D(y, m, min(t.day, _last_dom(y, m)))
    if k in {"month", "last_month"}:
        return _month_range(*_add_months(s.year, s.month, -1))
    if k == "quarter":
        return D(*_add_months(s.year, s.month, -3), 1), _month_range(*_add_months(s.year, s.month, -1))[1]
    if k == "year":
        return D(s.year - 1, 1, 1), D(s.year - 1, 12, 31)
    if k == "ytd":
        return D(t.year - 1, 1, 1), _shift_year(t, -1)
    # day, range, weeks, last_n_days, tet, today, yesterday: the n days right before
    return s - dt.timedelta(n), s - dt.timedelta(1)


def last_year(p: dict, as_of, cal=None):
    if p.get("kind") == "tet" and p.get("year") is not None:  # a lunar festival's "same period last year" is last year's festival
        return resolve({"kind": "tet", "year": int(p["year"]) - 1}, as_of, cal)
    s, e = resolve(p, as_of, cal)
    if s is None:
        raise SpecError("no same period last year")
    return _shift_year(s, -1), _shift_year(e, -1)
