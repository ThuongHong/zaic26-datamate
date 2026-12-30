"""Load every data file of a business into raw tables (header located via the README column names)."""
import math
import re
import sqlite3
import unicodedata
from pathlib import Path

import pandas as pd

from datamate.norm.readme import parse_readme
from datamate.norm.values import sheet_year
from datamate.score import normalize_text

HEADER_SCAN = 20
SQLITE_EXT = {".db", ".sqlite", ".sqlite3"}
DATA_EXT = {".csv", ".xlsx"} | SQLITE_EXT


def _cell_text(v) -> str | None:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = str(v).strip()
    return s or None


def _expected(readme: dict, file: str, sheet: str | None) -> list[str]:
    cols = [c for c in readme["columns"] if c["file"] == file]
    per_sheet = [c["column"] for c in cols if sheet is not None and c["sheet"] == sheet]
    return per_sheet or [c["column"] for c in cols if c["sheet"] is None]


def find_header(raw: pd.DataFrame, expected: list[str]) -> int | None:
    """0-based raw row with most README column matches (first on ties); None if below max(2, n/2)."""
    want = {normalize_text(c) for c in expected}
    best, best_n = None, 0
    for i in range(min(HEADER_SCAN, len(raw))):
        n = len({normalize_text(t) for t in map(_cell_text, raw.iloc[i]) if t} & want)
        if n > best_n:
            best, best_n = i, n
    return best if best_n >= max(2, len(want) / 2) else None


def guess_header(raw: pd.DataFrame) -> int | None:
    """No README columns: first of the first rows with the max count of non-empty cells, all text."""
    rows = [[t for t in map(_cell_text, raw.iloc[i]) if t] for i in range(min(HEADER_SCAN, len(raw)))]
    top = max(map(len, rows), default=0)
    for i, r in enumerate(rows):
        if top >= 2 and len(r) == top and len(set(r)) == top and not any(re.fullmatch(r"[-\d.,]+", t) for t in r):
            return i
    return None


def alias_sheets(readme: dict) -> set[str]:
    """Sheets a convention says give the full name (and type) of abbreviations: "sheet `Ghi tắt` cho tên đầy đủ ..."."""
    return {m for c in readme["conventions"] if "tên đầy đủ" in normalize_text(c["text"]) for m in re.findall(r"sheet `([^`]+)`", c["text"])}


def _make_table(raw: pd.DataFrame, file: str, sheet: str | None, expected: list[str], problems: list[dict], alias: bool = False):
    if alias:  # the README does not describe this sheet's columns
        expected = []
    if expected:
        h = find_header(raw, expected)
    else:
        h = guess_header(raw)
        problems.append({"file": file, "sheet": sheet, "problem": "no README columns, header guessed"})
    if h is None:
        problems.append({"file": file, "sheet": sheet, "problem": "header not found"})
        return None
    names = [_cell_text(v) for v in raw.iloc[h]]
    keep = [j for j, n in enumerate(names) if n]
    cols = [names[j] for j in keep]
    dup = {c for c in cols if cols.count(c) > 1}
    if dup:
        problems.append({"file": file, "sheet": sheet, "problem": "duplicate header", "column": sorted(dup)})
    body = raw.iloc[h + 1:, keep]
    body.columns = cols
    body = body.astype(object).where(body.notna(), None)
    blank = body.isna().all(axis=1) | body.apply(lambda r: all(_cell_text(v) is None for v in r), axis=1)
    df = body[~blank].reset_index(drop=True)
    have = {normalize_text(c) for c in cols}
    for c in expected:
        if normalize_text(c) not in have:
            problems.append({"file": file, "sheet": sheet, "column": c, "problem": "README column missing"})
    docd = {normalize_text(c) for c in expected}
    for c in cols if expected else []:
        if normalize_text(c) not in docd:
            problems.append({"file": file, "sheet": sheet, "column": c, "problem": "undocumented column"})
    return {"file": file, "sheet": sheet, "sheet_year": sheet_year(sheet) if sheet else None, "header_row": h,
            "df": df, "n_raw_rows": len(raw), "n_data_rows": len(df), "n_blank_dropped": int(blank.sum()),
            "alias": alias and len(cols) in (2, 3)}


def _csv_raw(path: Path) -> pd.DataFrame:
    raw = pd.read_csv(path, header=None, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    return raw.replace("", None).astype(object)


def _sqlite_tables(path: Path, file: str) -> list[dict]:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        names = [r[0] for r in con.execute("select name from sqlite_master where type='table' order by name")]
        out = []
        for n in names:
            df = pd.read_sql_query(f'select * from "{n}"', con).astype(object)
            df = df.where(df.notna(), None)
            out.append({"file": file, "sheet": None, "table": n, "sheet_year": None, "header_row": None, "df": df,
                        "n_raw_rows": len(df), "n_data_rows": len(df), "n_blank_dropped": 0})
        return out
    finally:
        con.close()


def expand_patterns(readme: dict, names) -> dict:
    """README file patterns (`BanHang_T<tháng>_<năm>.xlsx`): each matching data file gets the pattern's listing and columns."""
    pats = [(p, re.compile("^" + ".+?".join(map(re.escape, re.split(r"<[^<>]+>", p))) + "$", re.IGNORECASE)) for p in readme["files"] if "<" in p]
    for f in names:
        if f in readme["files"]:
            continue
        p = next((p for p, rx in pats if rx.match(f)), None)
        if p:
            readme["files"].append(f)
            readme["columns"] += [{**c, "file": f} for c in readme["columns"] if c["file"] == p]
    return readme


def _unmangle(name: str) -> str:
    """A UTF-8 file name unpacked from a zip as cp437 ('Danh s├ích h├áng h├│a.xlsx') -> the real name; others unchanged."""
    try:
        fixed = name.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name
    return unicodedata.normalize("NFC", fixed)


def _readme_name(name: str, listed) -> str:
    """The README's name for a file on disk: the name itself, or its un-mangled form when only that one is listed."""
    if name in listed:
        return name
    fixed = _unmangle(name)
    return fixed if fixed in listed else name


def load_business(biz_dir) -> dict:
    biz = Path(biz_dir)
    readme = parse_readme((biz / "README.md").read_text(encoding="utf-8"))
    listed = set(readme["files"])
    readme = expand_patterns(readme, sorted(_readme_name(p.name, listed) for p in biz.iterdir()))
    tables, problems = [], []
    alias = alias_sheets(readme)
    for path in sorted(biz.iterdir()):
        if path.suffix.lower() not in DATA_EXT or path.name.startswith(("~$", ".")):
            continue
        f, ext = _readme_name(path.name, set(readme["files"])), path.suffix.lower()
        if f != path.name:
            problems.append({"file": f, "sheet": None, "problem": "file name mangled on disk, matched to README", "on_disk": path.name})
        if f not in readme["files"]:
            problems.append({"file": f, "sheet": None, "problem": "file not listed in README"})
        if ext in SQLITE_EXT:
            tables += _sqlite_tables(path, f)
        elif ext == ".csv":
            t = _make_table(_csv_raw(path), f, None, _expected(readme, f, None), problems)
            tables += [t] if t else []
        else:
            with pd.ExcelFile(path) as xl:
                for sheet in xl.sheet_names:
                    raw = pd.read_excel(xl, sheet_name=sheet, header=None, dtype=object)
                    t = _make_table(raw, f, sheet, _expected(readme, f, sheet), problems, sheet in alias)
                    tables += [t] if t else []
    return {"readme": readme, "tables": tables, "problems": problems}
