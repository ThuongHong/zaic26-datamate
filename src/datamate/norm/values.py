"""Pure value parsers for the raw cell formats found in the train data (scanned 2026-10-29)."""
import math
import re
from datetime import date, datetime, timedelta

import pandas as pd

MONEY = re.compile(r"^(-?)(\d[\d.,]*)(k|tr|đ|d|vnd|₫)?$")
MONEY_TR = re.compile(r"^(-?)(\d+)tr(\d+)$")
QTY = re.compile(r"^(-?\d+(?:[.,]\d+)?)\s*(.*)$")
TIME = r"(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?"
DMY = re.compile(rf"^(\d{{1,2}})[/.-](\d{{1,2}})[/.-](\d{{4}}){TIME}$")
YMD = re.compile(rf"^(\d{{4}})-(\d{{1,2}})-(\d{{1,2}}){TIME}$")
THG = re.compile(rf"^(\d{{1,2}}) th(?:g|áng) (\d{{1,2}}) (\d{{4}}){TIME}$")
DM = re.compile(r"^(\d{1,2})/(\d{1,2})$")
SERIAL_RANGE = (40000, 50000)


def _empty(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x)) or x is pd.NaT or (isinstance(x, str) and not x.strip())


def _number(core: str, decimal_only: bool = False) -> float:
    seps = [c for c in core if c in ",."]
    if not seps:
        return float(core)
    if len(set(seps)) == 2:  # last separator is the decimal point, the other groups thousands
        dec = seps[-1]
        thou = ",." .replace(dec, "")
        whole, frac = core.rsplit(dec, 1)
        if dec in whole or not re.fullmatch(rf"\d{{1,3}}(\{thou}\d{{3}})*", whole):
            raise ValueError(f"bad number {core!r}")
        return float(whole.replace(thou, "") + "." + frac)
    sep = seps[0]
    if len(seps) > 1 or (not decimal_only and re.fullmatch(rf"[1-9]\d{{0,2}}\{sep}\d{{3}}", core)):
        if not re.fullmatch(rf"\d{{1,3}}(\{sep}\d{{3}})+", core):
            raise ValueError(f"bad number {core!r}")
        return float(core.replace(sep, ""))
    return float(core.replace(sep, "."))


def parse_money(x) -> float | None:
    """VND amount. None only for empty/NaN. Separator rule (from the train data: '560,000', '25.000đ',
    '45,000.0000', '1,291,142.0000', '1.301.736.400đ', '0.0000'): with both '.' and ',' the last one is
    the decimal point; a single separator kind occurring 2+ times is thousands; a single occurrence is
    thousands iff exactly 3 digits follow and 1-3 non-zero-leading digits precede ('1.000', '25,000'),
    else decimal ('0.0000', '1,5'). Suffixes: đ/d/vnd/₫ ignored, k = x1e3, tr = x1e6 (decimal separator
    there is always decimal: '16,56tr'), 'XtrYYY' = X + 0.YYY million ('2tr900' = 2,900,000)."""
    if _empty(x):
        return None
    if isinstance(x, bool):
        raise ValueError(f"bad money {x!r}")  # noqa: TRY004
    if isinstance(x, (int, float)):
        if not math.isfinite(x):
            raise ValueError(f"bad money {x!r}")
        return float(x)
    if not isinstance(x, str):
        raise ValueError(f"bad money {x!r}")  # noqa: TRY004
    s = re.sub(r"\s+", "", x.lower())
    if m := MONEY_TR.match(s):
        v = (int(m[2]) + float("0." + m[3])) * 1e6
        return -v if m[1] else v
    m = MONEY.match(s)
    if not m:
        raise ValueError(f"bad money {x!r}")
    v = _number(m[2], decimal_only=m[3] in ("k", "tr")) * {"k": 1e3, "tr": 1e6}.get(m[3], 1)
    return -v if m[1] else v


def parse_qty(x) -> tuple[float, str | None]:
    """Quantity with optional unit text ('1 bao 25kg' -> (1.0, 'bao 25kg')). A single '.' or ',' in the
    number is a decimal point ('2,5 kg' = 2.5). Raises ValueError on empty or non-numeric input."""
    if isinstance(x, bool) or _empty(x):
        raise ValueError(f"bad qty {x!r}")
    if isinstance(x, (int, float)):
        return float(x), None
    m = QTY.match(x.strip()) if isinstance(x, str) else None
    if not m:
        raise ValueError(f"bad qty {x!r}")
    return float(m[1].replace(",", ".")), (m[2].strip() or None)


def _hms(m, k: int) -> timedelta:
    return timedelta(hours=int(m[k] or 0), minutes=int(m[k + 1] or 0), seconds=int(m[k + 2] or 0))


def _parse(x, sheet_year: int | None) -> datetime:
    if isinstance(x, datetime):
        return x.to_pydatetime() if isinstance(x, pd.Timestamp) else x
    if isinstance(x, date):
        return datetime(x.year, x.month, x.day)
    if isinstance(x, str):
        s = x.strip().lower()
        if re.fullmatch(r"\d+(\.\d+)?", s):
            x = float(s)
        elif m := DMY.match(s) or THG.match(s):
            return datetime(int(m[3]), int(m[2]), int(m[1])) + _hms(m, 4)
        elif m := YMD.match(s):
            return datetime(int(m[1]), int(m[2]), int(m[3])) + _hms(m, 4)
        elif m := DM.match(s):
            if sheet_year is None:
                raise ValueError(f"date without year and no sheet year: {x!r}")
            return datetime(sheet_year, int(m[2]), int(m[1]))
        else:
            raise ValueError(f"bad date {x!r}")
    if isinstance(x, (int, float)) and not isinstance(x, bool) and SERIAL_RANGE[0] <= x <= SERIAL_RANGE[1]:
        return datetime(1899, 12, 30) + timedelta(days=float(x))
    raise ValueError(f"bad date {x!r}")


def parse_date(x, sheet_year: int | None = None) -> date:
    """dd/mm/yyyy (also '.' '-' separators), yyyy-mm-dd[ hh:mm[:ss]], '1 thg 1 2025', datetime, Excel
    serial (40000-50000, base 1899-12-30), 'dd/mm' using sheet_year. ValueError otherwise (incl. empty)."""
    if _empty(x):
        raise ValueError(f"empty date {x!r}")
    return _parse(x, sheet_year).date()


def parse_datetime(x, sheet_year: int | None = None) -> datetime | None:
    """Like parse_date but keeps the time of day (midnight when absent); None for empty/NaN."""
    return None if _empty(x) else _parse(x, sheet_year)


def sheet_year(sheet_name: str) -> int | None:
    """Last 4-digit year 20xx in the sheet name ('T01_2025', '04.2025', 'Thang 02 2025', 'Tháng 01-2025')."""
    years = re.findall(r"(?<!\d)(20\d\d)(?!\d)", sheet_name)
    return int(years[-1]) if years else None
