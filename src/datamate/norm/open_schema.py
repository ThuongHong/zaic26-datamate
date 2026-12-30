"""Open schema: the business tables as loaded (original headers), next to the canonical role tables.

The canonical tables carry only what the role vocabulary names. A table no kind fits, or a column with no role (or only the
catch-all `note`), is an *open* column: it stays readable here under its own header, with its README description, so the
parser can aggregate it with the `raw` measure and an absence claim can see it."""
import itertools
import json
import re
import unicodedata

import pandas as pd

from datamate.norm import roles as R
from datamate.norm.values import SERIAL_RANGE, _empty, parse_datetime, parse_money
from datamate.score import normalize_text

OPEN_ROLES = {None, "note"}  # roles that say nothing about what a column holds
TYPE_SAMPLE, TYPE_SHARE = 60, 0.9
DESC_CHARS, TOP_N, TOP_CHARS = 80, 4, 24


def table_key(t) -> str:
    """'file|sheet' ('file' for a csv, 'file|table' for sqlite): the `table` argument of the raw measure."""
    part = t.get("sheet") or t.get("table")
    return f"{t['file']}|{part}" if part else t["file"]


def _num(x):
    if isinstance(x, bool):
        return None
    try:
        return parse_money(x)
    except (ValueError, TypeError):
        return None


def _date(x, year=None):
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return None  # a bare number is not a date here (Excel serials come as datetimes from the loader)
    try:
        d = parse_datetime(x, year)
    except (ValueError, TypeError, OverflowError):
        return None
    return pd.Timestamp(d) if d is not None else None


def col_type(s: pd.Series, year=None) -> str:
    """'date', 'num' or 'str' from a sample of the non-empty cells (TYPE_SHARE of them must parse)."""
    vals = [v for v in s if not _empty(v)][:TYPE_SAMPLE]
    if not vals:
        return "str"
    if sum(_date(v, year) is not None for v in vals) >= TYPE_SHARE * len(vals) and not all(isinstance(v, (int, float)) for v in vals):
        return "date"
    if sum(_num(v) is not None for v in vals) >= TYPE_SHARE * len(vals):
        return "num"
    return "str"


def typed(s: pd.Series, kind: str, year=None) -> pd.Series:
    if kind == "num":
        return s.map(lambda v: None if _empty(v) else _num(v)).astype(float)
    if kind == "date":
        d = pd.to_datetime(s.map(lambda v: None if _empty(v) else _date(v, year)), errors="coerce")
        # a bare number among written dates is an Excel serial the sheet kept as a plain number cell
        serial = s.map(lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and SERIAL_RANGE[0] <= v <= SERIAL_RANGE[1])
        written = s[~serial].map(lambda v: not _empty(v))
        if serial.any() and written.sum() and d[~serial][written].notna().mean() >= TYPE_SHARE:
            d = d.mask(serial, pd.to_datetime(s[serial].astype(float), unit="D", origin="1899-12-30"))
        return d
    return s.map(lambda v: None if _empty(v) else str(v).strip())


TONES = {"\u0300", "\u0301", "\u0303", "\u0309", "\u0323"}  # huyền, sắc, ngã, hỏi, nặng


def _tone_last(w: str) -> str:
    """A word with its tone mark moved to its end: the old and new placements ("hủy" / "huỷ", "hòa" / "hoà") are one key."""
    d = unicodedata.normalize("NFD", w)
    return unicodedata.normalize("NFC", "".join(c for c in d if c not in TONES) + "".join(c for c in d if c in TONES))


def text_key(v) -> str:
    return " ".join(_tone_last(w) for w in normalize_text(str(v)).split())


def build(tables, prep_roles, readme) -> tuple[dict, dict]:
    """tables: load_business tables; prep_roles: {table_key: {column: role} or None (no kind / dropped)}.
    -> (raw {key: {"df", "year", "file", "sheet"}}, open {key: {"cols": {column: role or None}, "open": [columns]}})."""
    raw, opened = {}, {}
    for t in tables:
        k = table_key(t)
        df = t["df"]
        raw[k] = {"df": df, "year": t.get("sheet_year"), "file": t["file"], "sheet": t.get("sheet") or t.get("table")}
        roles = prep_roles.get(k)
        cols = {str(c): (roles or {}).get(c) for c in df.columns}
        op = [c for c, r in cols.items() if roles is None or r in OPEN_ROLES]
        if op and any(not _empty(v) for c in op for v in df[c].head(TYPE_SAMPLE)):
            opened[k] = {"cols": cols, "open": op}
    for book in books(raw).values():  # a book of monthly sheets is open as a whole: a month whose open column is blank
        o = next((opened[k] for k in book if k in opened), None)  # in its first rows still holds that book's rows
        for k in book if o else []:
            opened.setdefault(k, o)
    return raw, opened


def books(raw) -> dict:
    """{first key: [keys]} for the books kept as one sheet per period: two or more sheets of one file with the same headers
    whose names differ only in numbers (a "Nhap kg" and a "Hao hut kg" sheet with the same month columns are two tables)."""
    groups = {}
    for k, r in raw.items():  # sheet names that differ only in their numbers (Thang 1-2026, Thang 2-2026): periods of one book
        if r.get("sheet") is not None:
            groups.setdefault((r["file"], tuple(str(c) for c in r["df"].columns), re.sub(r"\d+", "#", str(r["sheet"]))), []).append(k)
    return {g[0]: g for g in groups.values() if len(g) >= 2}


def _descs(readme, file, sheet) -> dict:
    cols = [c for c in readme["columns"] if c["file"] == file]
    per = [c for c in cols if sheet is not None and c["sheet"] == sheet]
    return {R.norm(c["column"]): c["description"] for c in (per or [c for c in cols if c["sheet"] is None])}


def profile(raw, opened, readme, max_chars=2500) -> dict:
    """Prompt view of the open tables: per table its rows, the role of each role column, and for each open column its type,
    README description and a few values (strings) or the range (numbers, dates). Shrinks to fit `max_chars`."""
    out, member = {}, {}
    for first, book in books(raw).items():  # a monthly book is one entry: every month's rows, the sheets listed once
        for k in book[1:]:
            member[k] = first
    for k, o in opened.items():
        if k in member:
            continue
        r = raw[k]
        book = books(raw).get(k) if k in books(raw) else None
        if book:
            years = {raw[x].get("year") for x in book}
            r = {**r, "df": pd.concat([raw[x]["df"] for x in book], ignore_index=True), "year": years.pop() if len(years) == 1 else None}
        descs = _descs(readme, r["file"], r["sheet"])
        cols = {}
        for c, role in o["cols"].items():
            if c not in o["open"]:
                cols[c] = {"role": role} if role else {}
                continue
            s = r["df"][c]
            kind = col_type(s, r["year"])
            e = {"d": kind}
            if d := descs.get(R.norm(c)):
                e["desc"] = d[:DESC_CHARS]
            v = typed(s, kind, r["year"]).dropna()
            if kind == "str":
                e["u"] = int(v.nunique())
                e["top"] = [str(x)[:TOP_CHARS] for x in v.value_counts().index[:TOP_N]]
            elif len(v):
                e["rng"] = [str(v.min())[:10], str(v.max())[:10]]
            cols[c] = e
        out[k] = {"n": len(r["df"]), "cols": cols}
        if book:
            out[k]["sheets"] = [raw[x]["sheet"] for x in book]

    def size():
        return len(json.dumps(out, ensure_ascii=False, separators=(",", ":")))

    def each():
        return [e for t in out.values() for c, e in t["cols"].items() if "d" in e]

    for step in (lambda e: e.get("u", 0) > 30 and e.pop("top", None), lambda e: e.get("top") and e.__setitem__("top", e["top"][:2]),
                 lambda e: e.pop("rng", None), lambda e: e.get("desc") and e.__setitem__("desc", e["desc"][:40]),
                 lambda e: e.pop("top", None), lambda e: e.pop("u", None), lambda e: e.pop("desc", None)):
        if size() <= max_chars:
            break
        for e in each():
            step(e)
    while size() > max_chars and any(t["cols"] for t in out.values()):  # last resort: role columns go first, then open ones
        w = max(out.values(), key=lambda t: len(t["cols"]))
        roleful = [c for c, e in w["cols"].items() if "d" not in e]
        w["cols"].pop(roleful[-1] if roleful else next(reversed(w["cols"])))
    return out


WORD = re.compile(r"[a-z0-9]+")


def fold(text) -> str:
    """Lower case without accents (đ -> d), for word matching."""
    t = unicodedata.normalize("NFD", str(text).lower().replace("đ", "d"))
    return "".join(ch for ch in t if not unicodedata.combining(ch))


def _bigrams(text) -> set[str]:
    w = WORD.findall(fold(text))
    return {f"{a} {b}" for a, b in itertools.pairwise(w)}


def mentions(question: str, raw, opened, readme) -> list[str]:
    """Open columns whose header or README description shares a two-word phrase with the question, or whose values contain
    one: the business may record what the question asks about, outside the role vocabulary."""
    q = _bigrams(question)
    if not q:
        return []
    hits = []
    for k, o in opened.items():
        r = raw[k]
        descs = _descs(readme, r["file"], r["sheet"])
        for c in o["open"]:
            text = f"{c} {descs.get(R.norm(c), '')}"
            vals = r["df"][c].dropna().astype(str).str.slice(0, 60).unique()[:300]
            if q & _bigrams(text) or any(q & _bigrams(v) for v in vals):
                hits.append(f"{k}|{c}")
    return hits
