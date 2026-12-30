"""Prompts for the multi-turn code agent: system prompt, per-question user prompt, data previews."""
import functools
import sqlite3
from pathlib import Path

import pandas as pd

CELL, README_MAX, PREVIEW_MAX = 60, 6000, 15000
SQLITE_EXT = {".db", ".sqlite", ".sqlite3"}

SYSTEM_HEAD = """You are a careful data analyst who writes Python/pandas code to answer questions about one business's data files.

Below is the rulebook with the business rules every answer must follow (it is written in Vietnamese).

=== RULEBOOK ===
"""
CONTRACT_RULES = """- The code may read files only under the pre-defined variable DATA_DIR (a pathlib.Path to the business folder) and CALENDAR_PATH (a solar-lunar calendar CSV with columns date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday).
- AS_OF is pre-defined as a datetime.date ("today" of the question).
- These three variables already exist: do not redefine them; build paths as DATA_DIR / "<file name>".
- Each file preview below shows the file's first raw lines (line 1 = first row of the file or sheet).
- pandas, numpy and the standard library are available.
"""
ANSWER_RULE = """- The code must end by assigning `answer = {"type": T, "answer": V}` where T is one of number, percent, string, date, boolean, list, table, unanswerable (omit V or use None for unanswerable). Follow section 9 of the rulebook exactly: V is a plain JSON value (int/float, str, bool, list, or {"columns": [...], "rows": [[...], ...]}).
- Strict schema rules:
  * When the question asks for percentage ("bao nhiêu %", "mấy %", "tỉ lệ", "tỷ lệ", "phần trăm"), T MUST be "percent" (0-100 float rounded to 2 decimals), NEVER "number".
  * When the question asks which single entity ("tháng nào ... nhất", "mặt hàng nào", "ai", "khách nào"), V MUST be that single entity (date string or name string), NOT a list.
  * When T is "string", V MUST strictly be an exact entity name/code from the business data tables. NEVER explanatory text, conversational sentences, or descriptions.
  * When T is "unanswerable", V must be None (or omitted), and you must specify a valid business "reason".
"""
TOOL_RULES = """
=== HOW THIS SESSION WORKS ===
- Every reply: short reasoning, then exactly one ```python fenced block.
- The harness runs the block and returns its stdout and stderr (each cut to 2,000 characters). Print what you need to inspect (columns, value counts, intermediate results) before committing to an answer.
- A block that does not set `answer` is an inspection step. When you are sure, set `answer` as described above; the session ends at the first block that sets a valid answer.
- Use type "unanswerable" when the data cannot support the question (e.g. a needed column does not exist).
"""
TOOL_RULES_V2 = """- The first block only inspects the data (print columns, distinct values, sample rows); it must not set `answer`.
- Filter values (statuses, names, product names, units) must be copied from printed distinct values, never assumed.
- Never conclude "unanswerable" before reading the relevant file(s) and checking their values.
- An answer is only accepted after the data has been inspected in an earlier block.
"""


def system_prompt(rulebook_text, version="p1-v1"):
    if version not in ("p1-v1", "p1-v2"):
        raise ValueError(f"unknown prompt version {version!r}")
    tool = TOOL_RULES + (TOOL_RULES_V2 if version == "p1-v2" else "")
    return SYSTEM_HEAD + rulebook_text + "\n=== OUTPUT CONTRACT ===\n" + CONTRACT_RULES + ANSWER_RULE + tool


def cell_str(x):
    s = str(x)
    return s if len(s) <= CELL else s[:CELL] + "…"


def _csv(f):
    with open(f, encoding="utf-8-sig") as fh:
        lines = fh.read().splitlines()
    head = "\n".join(line if len(line) <= 600 else line[:600] + "…" for line in lines[:6])
    return f"## {f.name}\n{head}\n(data rows: {len(lines) - 1})", f"## {f.name} (data rows: {len(lines) - 1})"


def _xlsx(f):
    full, brief = [f"## {f.name}"], [f"## {f.name}"]
    with pd.ExcelFile(f) as xl:  # parse the workbook once: pd.read_excel per sheet re-reads all of it
        sheets = {ws.title: ws.max_row for ws in xl.book.worksheets}
        return _xlsx_sheets(xl, sheets, full, brief)


def _xlsx_sheets(xl, sheets, full, brief):
    for name, nrows in sheets.items():
        df = xl.parse(name, header=None, nrows=6)
        if nrows is None:  # sheet without a dimension record: count rows the slow way
            nrows = len(xl.parse(name, header=None))
        # raw rows as CSV, like the .csv preview: line 1 = sheet row 1 (no pandas index/labels)
        raw = df.map(cell_str).to_csv(index=False, header=False).rstrip("\n")
        full.append(f"### sheet {name} (rows: {nrows})\n{raw}")
        brief.append(f"### sheet {name} (rows: {nrows})")
    return "\n".join(full), "\n".join(brief)


def _sqlite(f):
    con = sqlite3.connect(f"file:{f.resolve()}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in con.execute(
            "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name")]
        full, brief = [f"## {f.name} (SQLite)"], [f"## {f.name} (SQLite)"]
        for t in tables:
            q = '"' + t.replace('"', '""') + '"'
            n = con.execute(f"select count(*) from {q}").fetchone()[0]
            cur = con.execute(f"select * from {q} limit 5")
            cols = [d[0] for d in cur.description]
            types = {r[1]: r[2] for r in con.execute(f"pragma table_info({q})")}
            rows = "\n".join(",".join(cell_str(v) for v in r) for r in cur.fetchall())
            head = f"### table {t} (rows: {n})"
            full.append(f"{head}\ncolumns: " + ", ".join(f"{c} {types.get(c, '')}".strip() for c in cols)
                        + f"\n{rows}")
            brief.append(head)
    finally:
        con.close()
    return "\n".join(full), "\n".join(brief)


def preview(biz_dir, cap=PREVIEW_MAX):
    """Raw-row previews of every data file; once `cap` chars are used, files are listed with row counts only."""
    parts, used = [], 0
    for f in sorted(Path(biz_dir).iterdir()):
        suffix = f.suffix.lower()
        if f.name == "README.md":
            continue
        if suffix == ".csv":
            full, brief = _csv(f)
        elif suffix == ".xlsx":
            full, brief = _xlsx(f)
        elif suffix in SQLITE_EXT:
            full, brief = _sqlite(f)
        else:
            continue
        text = full if used + len(full) <= cap else brief
        parts.append(text)
        used += len(text)
    return "\n".join(parts)


def readme(biz_dir):
    s = (Path(biz_dir) / "README.md").read_text(encoding="utf-8")
    return s if len(s) <= README_MAX else s[:README_MAX] + "…[truncated]"


@functools.lru_cache(maxsize=64)
def _context(biz_dir):
    return f"{readme(biz_dir)}\n\n{preview(biz_dir)}"


def user_prompt(biz_dir, question, as_of):
    return f"{_context(str(biz_dir))}\n\nHôm nay (as_of_date): {as_of}\nCâu hỏi: {question}"
