"""Canonical tables for one business: roles -> kinds -> fill-down / dedupe -> parsed values -> orders, status, checks.

Everything keys on README descriptions, convention text or column names; unknown things go to `problems`.
"""
import copy
import datetime as dt
import itertools
import json
import os
import re
import unicodedata
from functools import cache

import numpy as np
import pandas as pd

from datamate.norm import open_schema as OS
from datamate.norm import roles as R
from datamate.norm.load import load_business
from datamate.norm.values import _empty, parse_datetime, parse_money, parse_qty
from datamate.score import normalize_text

LLM_ROWS_MIN = 20  # G3 guard, flat ledgers: min rows with qty, unit_price, amount
LLM_LINES_MATCH = 0.99  # G3 guard: share of orders whose line sum matches the order total
LLM_REPAIR_SAMPLE = 2000  # G3 role repair: rows scored per candidate assignment (winner is re-verified on all rows)
LLM_REPAIR_NUMERIC = 0.9  # G3 role repair: min parsed share of non-empty cells for a candidate column
LLM_REPAIR_TRIES = 5  # G3 role repair: ranked assignments rebuilt and checked on all rows
LLM_ROWS_MATCH = 0.97  # G3 guard, row check: share of rows with qty*unit_price(-discount) = amount; S7(d), DEV min 0.978
PROV = ["source_file", "source_sheet", "source_row"]
KEYS = {  # a row with all of these empty is a non-data row (footer, total, note)
    "lines": ["order_id", "item_id", "item_name"], "orders": ["order_id"], "payments": ["payment_id", "order_id"],
    "import_lines": ["import_id", "item_id", "item_name"], "imports": ["import_id"], "debt_terms": ["order_id"], "deliveries": ["order_id"],
    "staff_list": ["staff", "staff_id"], "unit_conversions": ["item_id", "item_name"], "inventory": ["item_id", "item_name"], "items": ["item_id", "item_name"],
    "customers": ["customer_id", "customer_name"], "price_history": ["item_id", "item_name"],
    "expenses": ["expense_amount"], "refunds": ["refund_amount", "order_id"], "lots": ["lot_id"], "lot_sales": ["lot_id"], "stock_ledger": ["item_id", "item_name"],
    "suppliers": ["supplier_id", "supplier_name"], "promotions": ["promo_name"], "shift_cash": ["shift_cash", "shift_net"], "branches": ["branch_id"],
}
STATUS_RULES = [  # checked in this order on the accent-stripped text
    # the train rule ("trả" = returned, "đang" = in progress); a value no rule names stays unknown and the status-filtered
    # order measures refuse it (exec)
    # "trả" naming a payment (hẹn trả sau vụ, trả góp, trả nợ, trả tiền ...) is not a returned order
    ("returned", r"(?<!kiem )(?<!hen )\btra\b(?!\s+(?:sau|gop|no|tien|truoc|ngay|du|het|dan|cham|thang|ky)\b)|hoan hang|return"), ("cancelled", r"\bhuy\b|cancel|khong giao duoc"),
    ("shipping", r"\bdang\b|cho giao|shipping|xu ly"),
    ("completed", r"hoan thanh|\bxong\b|da lay|thanh cong|\bok\b|da giao|completed"),
]
WALK_IN = {"khach le", "le", "kl"}
NON_GOODS = re.compile(r"(voucher|ma giam|(?:dung|tru|doi)\s+(?:\d+\s+)?diem|diem|phi ship|phi giao|phi van chuyen|giam gia|chiet khau)\b")  # money rows between goods lines (no quantity): a discount, points or a fee, not goods
NEG_QTY = "số lượng âm"
MIN_RATE = 0.99


@cache
def _plain(s: str) -> str:
    """normalize_text without accents (đ -> d)."""
    s = unicodedata.normalize("NFD", normalize_text(s).replace("đ", "d"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def map_status(raw) -> str | None:
    if _empty(raw):
        return None
    t = _plain(str(raw))
    return next((k for k, pat in STATUS_RULES if re.search(pat, t)), None)


def _id(v):
    if _empty(v):
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip() or None


def _blank_to_none(v):
    return None if _empty(v) else v


def classify(r: set) -> str | None:
    r = set(r) - {"empty"}  # an unused column says nothing about the table
    order, imp = "order_id" in r, "import_id" in r
    item = bool(r & {"item_id", "item_name", "name"})
    if "expense_amount" in r and not (order or imp):
        return "expenses"
    if "refund_amount" in r and not item and not r & {"qty", "qty_base", "amount", "unit_price"}:
        return "refunds"
    if "promo_name" in r:
        return "promotions"
    if r & {"shift_cash", "shift_net"} and not order:
        return "shift_cash"
    if item and "stock" in r and r & {"date", "ordered_at", "ledger_at"} and r & {"qty", "qty_base"} and not r & {"price", "cost", "amount", "unit_price"}:
        return "stock_ledger"  # transaction rows with the stock after each: stock at a time = the last row up to it
    if "lot_id" in r and order and not item:
        return "lot_sales"
    if "lot_id" in r and item and "expiry" in r and r & {"qty", "qty_base"} and not r & {"import_unit", "line_no", "unit"} and not order:
        return "lots"  # one row per lot, quantity in the base unit
    if order and item and r & {"delivery_batch", "delivery_date"} and not r & {"amount", "unit_price", "qty", "status_raw", "ordered_at", "date"}:
        return "deliveries"  # delivery book: one row per (order, item, batch), no sale amounts
    if {"price_from", "new_price"} <= r:
        return "price_history"
    if item and r & {"qty", "qty_base"} and (order or r & {"status_raw", "ordered_at", "date", "amount"} and not imp):
        return "lines"
    if imp and item and "qty" in r:
        return "import_lines"
    if "payment_id" in r or (r & {"paid_at", "date"} and "pay_amount" in r):
        return "payments"
    if not (order or imp) and r & {"ordered_at", "date"} and r & {"order_total", "order_gross"} \
            and not r & {"qty", "qty_base", "price", "stock", "pay_amount", "paid_at", "big_unit", "factor", "item_id"}:
        return "orders"  # one-row-per-ticket ledger (repair shop): a date and a ticket total, no order code, no item lines
    if r and r <= {"staff", "staff_id", "branch_id", "created_at", "name", "note", "phone", "commission_pct"} and "staff" in r and len(r) >= 2:
        return "staff_list"
    if item and r & {"big_unit", "factor"} and not (order or imp):
        return "items" if r & {"item_group", "brand", "size", "alias_names"} else "unit_conversions"  # a catalogue with a conversion column is a catalogue
    if order and not item and r & {"delivery_batch", "delivery_date"} and not r & {"status_raw", "order_total"}:
        return "deliveries"
    if imp and not item:
        return "imports"
    if r & {"supplier_id", "supplier_name"} and not (order or imp or item):
        return "suppliers"
    if "branch_id" in r and not (order or imp or item) and not r & {"customer_id", "customer_name", "customer_group"}:
        return "branches"
    if order and not item:
        head = {"status_raw", "ordered_at", "date", "order_total", "order_gross", "customer_id", "customer_name", "paid", "debt_left"}
        return "orders" if r & head or not r & {"due_date", "debt_days"} else "debt_terms"
    cust = r & {"customer_id", "phone", "address", "customer_group"}
    if r & {"customer_id", "customer_name", "name"} and cust and not r & {"item_id", "item_name"}:
        return "customers"
    if item and not (order or imp):
        return "inventory" if "stock" in r and not r & {"price", "cost", "item_group", "created_at"} else "items"
    return None


GENERIC = {  # generic role -> {kind: role}; absent kind -> left as raw extra
    "name": {"customers": "customer_name", "default": "item_name"},
    "date": {"expenses": "expense_date", "stock_ledger": "ledger_at", "orders": "ordered_at", "lines": "ordered_at", "deliveries": "ordered_at", "payments": "paid_at",
             "imports": "imported_at", "import_lines": "imported_at"},
    "discount": {"orders": "order_discount", "lines": "line_discount"},
    "amount": {"import_lines": "import_amount", "default": "amount"},
    "status": {"orders": "status_raw", "lines": "status_raw", "imports": "import_status"},
    "unit": {"items": "base_unit", "inventory": "base_unit", "unit_conversions": "big_unit", "import_lines": "import_unit",
             "default": "unit"},
}


def _desc_map(readme: dict, file: str, sheet) -> dict[str, str]:
    cols = [c for c in readme["columns"] if c["file"] == file]
    per = [c for c in cols if sheet is not None and c["sheet"] == sheet]
    return {R.norm(c["column"]): R.norm(c["description"]) for c in (per or [c for c in cols if c["sheet"] is None])}


def resolve_columns(cols, descs: dict[str, str], conv: dict[str, str]) -> tuple[dict, list]:
    """column -> role (generic roles unresolved). Order: README description, convention, column name."""
    by_name = {c: R.NAME_ROLES.get(R.norm(c)) for c in cols}
    by_desc = {c: R.desc_role(descs.get(R.norm(c))) for c in cols}
    for c in cols:  # MaLo / ma_lo / HanSuDung
        by_name[c] = by_name[c] or R.PLAIN_NAME_ROLES.get(_plain(re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|_", " ", str(c))))
    has_imp = "import_id" in {by_desc[c] or by_name[c] for c in cols}
    names = {R.norm(c) for c in cols}
    is_imp_book = len([n for n in names if R.IMPORT_MARK.match(n)]) >= 2  # "SL nhập", "Ngày nhập", "Nhà cung cấp" ...: an import ledger
    is_expense_book = "expense_amount" in {by_desc[c] or by_name[c] for c in cols}
    out, unknown = {}, []
    for c in cols:
        cv = conv.get(R.norm(c))
        if cv in R.CONV_NEEDS_IMPORT_ID and not has_imp:
            cv = None
        out[c] = by_desc[c] or cv or by_name[c]
        if not by_desc[c] and is_imp_book:
            out[c] = R.IMPORT_NAMES.get(R.norm(c)) or out[c]
        if not by_desc[c] and is_expense_book:
            out[c] = R.EXPENSE_NAMES.get(R.norm(c)) or ("date" if R.EXPENSE_DATE.match(R.norm(c)) else None) or out[c]
        if R.norm(c) in descs and not by_desc[c]:
            unknown.append((c, descs[R.norm(c)]))
    return out, unknown


def coverage(readme: dict) -> dict:
    """Share of README-described columns whose description is in DESC_ROLES (or defined by a convention)."""
    conv_desc = {R.norm(m[2]) for c in readme["conventions"] for m in R.CONV_PAIR.finditer(c["text"])}
    ds = [R.norm(c["description"]) for c in readme["columns"]]
    n_desc = sum(d in R.DESC_ROLES for d in ds)
    n_any = sum(d in R.DESC_ROLES or d in R.CONV_ROLES for d in ds)
    return {"n": len(ds), "mapped": n_any, "unmapped": sorted({d for d in ds if d not in R.DESC_ROLES and d not in R.CONV_ROLES}),
            "n_desc_only": n_desc, "conv_defs": len(conv_desc)}


def _time(v) -> pd.Timedelta:
    if isinstance(v, dt.datetime):
        v = v.time()
    if isinstance(v, dt.time):
        return pd.Timedelta(hours=v.hour, minutes=v.minute, seconds=v.second)
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1:
        return pd.Timedelta(days=float(v)).round("s")
    m = re.fullmatch(r"(?:\d{4}-\d{1,2}-\d{1,2}[ t]|\d{1,2}[/.-]\d{1,2}[/.-]\d{4} )?(\d{1,2})[:h](\d{2})(?::(\d{2}))?(?:\.\d+)?",
                     str(v).strip().lower())  # a time, or the time of a full date-time ("2025-04-01 06:00:39")
    if not m:
        raise ValueError(f"bad time {v!r}")
    return pd.Timedelta(hours=int(m[1]), minutes=int(m[2]), seconds=int(m[3] or 0))


def _dates_not_times(s: pd.Series) -> bool:
    """Most non-empty values are dates and not times of day."""
    vals = [v.item() if isinstance(v, np.generic) else v for v in s.dropna().unique()[:200] if not _empty(v)]
    if not vals:
        return False

    def date_only(v):
        try:
            _time(v)
            return False
        except ValueError:
            pass
        try:
            parse_datetime(v, None)
            return True
        except ValueError:
            return False
    return sum(map(date_only, vals)) >= 0.9 * len(vals)


def _parse_col(s: pd.Series, role: str, year):
    """-> (parsed series, unit-text series or None, n non-empty, fail examples list, n fail)."""
    cache, fails, texts = {}, [], {}
    for v in s.dropna().unique():
        if _empty(v):
            continue
        w = v.item() if isinstance(v, np.generic) else v  # numpy scalars from pandas are not int/float
        try:
            if role in R.MONEY:
                cache[v] = parse_money(w)
            elif role in R.NUMBER:
                cache[v], texts[v] = parse_qty(w)
            elif role == "order_time":
                cache[v] = _time(w)
            else:
                cache[v] = parse_datetime(w, year)
        except ValueError:
            fails.append(v)
    bad = set(fails)
    ne = s.map(lambda v: not _empty(v))
    nfail = int(s.map(lambda v: not _empty(v) and v in bad).sum())
    out = s.map(lambda v: cache.get(v) if not _empty(v) else None)
    if role in R.DATE:
        out = pd.to_datetime(out, errors="coerce")
    elif role == "order_time":
        out = pd.to_timedelta(out)
    else:
        out = pd.to_numeric(out, errors="coerce") if role in R.MONEY | R.NUMBER else out
    tx = s.map(lambda v: texts.get(v) if not _empty(v) else None) if texts and role == "qty" else None
    return out, tx, int(ne.sum()), [str(f) for f in dict.fromkeys(fails)][:3], nfail


def role_key(t, column) -> str:
    """Key of a raw column in llm_roles: file|sheet (or sqlite table)|column."""
    return f"{t['file']}|{t['sheet'] or t.get('table') or ''}|{column}"


def _unclassified(t, roles0, problems):
    problems.append({"problem": "unclassified table", "file": t["file"], "sheet": t["sheet"],
                     "roles": sorted({r for r in roles0.values() if r}), "columns": list(t["df"].columns)})


CATEGORY_ROLES = {"customer_group", "channel", "item_group", "payment_method", "expense_group", "supplier_name", "customer_name", "item_name"}


def _numeric_col(s) -> bool:
    """A column of numbers (points, totals) cannot hold a group, a channel or a name, whatever label the LLM gave it."""
    v = s.dropna().astype(str).str.strip()
    v = v[v != ""]
    return len(v) > 0 and v.str.fullmatch(r"-?\d+(?:[.,]\d+)*").mean() > 0.9


UNIT_ROLES = {"unit", "base_unit", "big_unit", "import_unit"}
FIT_SHARE = 0.5  # min share of non-empty cells an LLM-mapped money / number / date column must parse in


def _fits(role, s, year=None) -> bool:
    """Whether an LLM role suits the column's values: a group, channel, name or unit is text, a money / number / date role parses
    (share over distinct values)."""
    if role in CATEGORY_ROLES | UNIT_ROLES:
        return not _numeric_col(s)
    if role in R.MONEY | R.NUMBER | R.DATE:
        _, _, n, _, nfail = _parse_col(s.map(_blank_to_none).dropna().drop_duplicates(), role, year)
        return n == 0 or nfail <= (1 - FIT_SHARE) * n
    return True


LINK_SHARE = 0.9  # share of a column's distinct values found in another table's key column for a key link
LINK_SWAP = {"supplier_name", "customer_name", "item_name", "name"}  # LLM roles a code column linked to an id may lose


def _codes(s) -> set:
    v = s[~s.map(_empty)].astype(str).str.strip()
    return set(v), len(v)


def _wordy(vals) -> bool:
    """Codes and names (letters in nearly every value), not counts or amounts: only these make key links."""
    return bool(vals) and sum(any(ch.isalpha() for ch in v) for v in vals) >= LINK_SHARE * len(vals)


def _link_ids(tabs, readme, conv, llm_roles, problems, mask) -> dict:
    """Id roles follow the data: columns whose code values sit in another table's key column (unique, non-empty) form one group
    (union of links); the role most of the group holds (README / name rules count 10, LLM 1) goes to the LLM-mapped members
    whose role is another id or a name, or none while the column repeats (a foreign key). Ties change nothing."""
    det, cols = {}, {}
    for t in tabs:
        if t.get("alias"):
            continue
        d, _ = resolve_columns(list(t["df"].columns), _desc_map(readme, t["file"], t["sheet"]), conv)
        for c in t["df"].columns:
            k = role_key(t, c)
            det[k] = None if mask else d[c]
            vals, n = _codes(t["df"][c])
            if len(vals) >= 2 and _wordy(vals):
                cols[k] = (vals, n, t["file"], t["sheet"])
    keys = [(k, v) for k, (v, n, _, _) in cols.items() if len(v) == n]
    parent = {k: k for k in cols}

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for k, (vals, _, f, sh) in cols.items():
        for kk, kv in keys:
            if kk != k and cols[kk][2:] != (f, sh) and len(vals & kv) >= LINK_SHARE * len(vals):
                parent[root(k)] = root(kk)
    groups: dict = {}
    for k in cols:
        groups.setdefault(root(k), []).append(k)
    out = dict(llm_roles)
    for members in groups.values():
        if len(members) < 2:
            continue
        votes: dict = {}
        for k in members:
            r = det[k] or llm_roles.get(k)
            if r in R.IDS:
                votes[r] = votes.get(r, 0) + (10 if det[k] else 1)
        if not votes:
            continue
        top = sorted(votes.values(), reverse=True)
        if len(top) > 1 and top[0] == top[1]:
            continue
        win = max(votes, key=votes.get)
        for k in members:
            r = llm_roles.get(k)
            if det[k] or r == win:
                continue
            if r in R.IDS | LINK_SWAP or (r is None and len(cols[k][0]) < cols[k][1]):
                out[k] = win
                problems.append({"problem": "llm_key_link", "column": k, "role": r, "linked_role": win})
    return out


def _same_file_roles(prep, t) -> dict:
    """Column name -> role, read off the tables of t's own file that were classified. A name with two roles there is left out."""
    seen: dict = {}
    for u, kind, _, meta in prep:
        if kind and kind != "aliases" and u is not t and u["file"] == t["file"]:
            for c, r in meta["roles0"].items():
                if r and r != "empty":
                    seen.setdefault(c, set()).add(r)
    return {c: next(iter(rs)) for c, rs in seen.items() if len(rs) == 1}


def _harmonize_llm_roles(llm_roles, tabs):
    """One export, one column meaning: sheets of one file whose headers are alike (>= 80 % of columns shared) take, per
    column, the role the LLM gave most often across them (G3 maps each sheet alone, so monthly sheets drift: Ngày -> date on
    most, no role on a few with one column more or less). A strict majority of at least 3 sheets overrides, and so does a
    plurality among at least 3 sheets with identical headers (the months of one book mean one thing). Two
    sheets that disagree (Nhập / Xuất, Thu / Chi under one header) may differ on purpose, and a tie would turn both into
    one kind of table."""
    if not llm_roles:
        return llm_roles
    cols = {id(t): {str(c) for c in t["df"].columns} for t in tabs}
    out = dict(llm_roles)
    for t in tabs:
        peers = [u for u in tabs if u["file"] == t["file"] and cols[id(u)] and
                 len(cols[id(t)] & cols[id(u)]) >= 0.8 * len(cols[id(t)] | cols[id(u)])]
        if len(peers) < 3:
            continue
        for c in t["df"].columns:
            have = [u for u in peers if str(c) in cols[id(u)]]
            votes = [llm_roles[k] for u in have if (k := role_key(u, c)) in llm_roles]
            specific = {v for v in votes if v in R.DATE and v != "date"}
            if "date" in votes and len(specific) == 1:  # the generic date role and one specific date role are one meaning
                votes = [next(iter(specific)) if v == "date" else v for v in votes]
            if votes and len(have) >= 3:
                top = max(dict.fromkeys(votes), key=votes.count)
                same = [u for u in have if cols[id(u)] == cols[id(t)]]  # identical headers: the monthly sheets of one book
                second = max((votes.count(v) for v in set(votes) if v != top), default=0)
                if 2 * votes.count(top) > len(have) or (len(same) >= 3 and votes.count(top) > second):
                    out[role_key(t, c)] = top
    for t in tabs:  # a deposit (cọc, đặt cọc, trả trước) is money held, not what the order costs or what was paid for it
        for c in t["df"].columns:
            k = role_key(t, c)
            if out.get(k) in {"paid", "order_total", "amount", "order_gross", "pay_amount"} and re.search(r"\bcoc\b|tra truoc", _plain(str(c))):
                out[k] = None
    for t in tabs:  # a table carrying a commission percent is a staff list: its person-name column names staff
        keys = [role_key(t, c) for c in t["df"].columns]
        named = {R.NAME_ROLES.get(R.norm(c)) for c in t["df"].columns}
        if (any(out.get(k) == "commission_pct" for k in keys) or "commission_pct" in named) and not any(out.get(k) == "staff" for k in keys) \
                and "staff" not in named:
            for c, k in zip(t["df"].columns, keys):  # the person column: a person role, or a header that says tên (name)
                if out.get(k) in {"driver", "customer_name", "name", "creator"} or (out.get(k) is None and "ten" in _plain(str(c)).split()):
                    out[k] = "staff"
                    break
    return out


def _role_winners(df, final: dict, ref: dict | None) -> dict:
    """Role -> the one column that keeps it when several columns of a table carry the same role.
    Earlier column wins unless a later one carries more information: for an id role, more values found under the same
    role in the business's other tables (the join key); then a column that is not empty / not one value repeated
    (a store-code column on every table, an unused field). Ties keep the column order (the previous behaviour)."""
    cols: dict = {}
    for c, r in final.items():
        if r and r != "empty":
            cols.setdefault(r, []).append(c)
    out = {}
    for r, cs in cols.items():
        if len(cs) < 2:
            continue

        def score(i_c):
            i, c = i_c
            s = df[c].map(_blank_to_none).dropna()
            vals = set((s.map(_id).dropna() if r in R.IDS else s).astype(str))
            hit = len(vals & ref[r]) if ref and r in R.IDS and r in ref else 0
            return (hit, len(vals) > 1, len(s) > 0, -i)

        out[r] = max(enumerate(cs), key=score)[1]
    return out


def _id_refs(prep) -> list[dict]:
    """Per prepared table: {id role: values of that role in the other tables} (join evidence for _role_winners)."""
    own = []
    for _, kind, df, _ in prep:
        own.append({r: set(df[r].dropna().map(str)) for r in R.IDS if kind not in (None, "aliases") and df is not None and r in df}
                   if df is not None else {})
    refs = []
    for i in range(len(prep)):
        ref: dict = {}
        for j, o in enumerate(own):
            if j != i:
                for r, v in o.items():
                    ref.setdefault(r, set()).update(v)
        refs.append(ref)
    return refs


MONEY_HEADS = {"tien", "thanh tien", "tong tien", "so tien", "phi", "hoc phi", "gia", "tien phieu", "tong"}
WHO_WHAT = {"staff", "customer_name", "customer_id", "job", "table", "vehicle", "plate"}
WHO_WHAT_HEADS = ("khach", "tho", "dich vu", "phong", "xe", "hoi vien", "hoc vien", "bac si", "nhan vien")


def _money_or_zero(x):
    try:
        return parse_money(x.item() if isinstance(x, np.generic) else x) if not _empty(x) else 0.0
    except (ValueError, TypeError):
        return 0.0


def _ticket_ledger(df, roles0, year):
    """A service book of one row per ticket (spa, karaoke, gym, clinic ...): a day the ticket happened, money per ticket
    under a money header, who or what it was for, and no item lines, receipts of a payment or expense rows -> (roles of
    an orders table, df) (the ticket code is the order code, the money the ticket total; with no total column, the sum of
    its "tiền ..." parts; a deposit is never the total), else None."""
    rs = set(roles0.values())
    if rs & {"item_id", "item_name", "qty", "qty_base", "pay_amount", "import_id", "expense_amount", "expense_group", "order_id"}:
        return None
    plain = {c: _plain(str(c)) for c in df.columns}

    def share(c, f):
        v = [x for x in df[c].dropna().head(60) if not _empty(x)]
        ok = 0
        for x in v:
            try:
                f(x.item() if isinstance(x, np.generic) else x)
                ok += 1
            except (ValueError, TypeError):
                pass
        return ok / len(v) if v else 0.0

    date = next((c for c, r in roles0.items() if r in {"date", "ordered_at", "paid_at", "registered_at"}), None) or next(
        (c for c in df.columns if roles0.get(c) in {None, "delivery_date"} and plain[c].startswith("ngay")
         and share(c, lambda x: parse_datetime(x, year)) >= 0.9), None)
    total = next((c for c, r in roles0.items() if r == "order_total"), None) or next(
        (c for c in df.columns if (plain[c] in MONEY_HEADS or plain[c].startswith("tien ")) and roles0.get(c) not in {"order_total"} | R.DATE
         and not re.search(r"\bcoc\b|tra truoc", plain[c]) and share(c, parse_money) >= 0.9), None)
    who = any(r in WHO_WHAT for r in rs) or any(plain[c].startswith(WHO_WHAT_HEADS) for c in df.columns)
    if not (date and total and who):
        return None
    out = dict(roles0)
    parts = [c for c in df.columns if plain[c].startswith("tien ") and not re.search(r"\bcoc\b|tra truoc", plain[c])
             and roles0.get(c) not in {"order_total"} | R.DATE and share(c, parse_money) >= 0.9]
    if roles0.get(total) != "order_total" and len(parts) >= 2:  # no total column: the ticket total is the sum of its money parts
        df = df.assign(__ticket_total=sum(df[c].map(_money_or_zero) for c in parts))
        total = "__ticket_total"
        for c in parts:
            out[c] = None
    out[date], out[total] = "ordered_at", "order_total"
    code = next((c for c, r in roles0.items() if r in {"payment_id", "line_no"}), None) or next(
        (c for c in df.columns if roles0.get(c) is None and plain[c].startswith("ma ")), None)
    if code is not None and code not in (date, total):
        out[code] = "order_id"
    for c, r in out.items():  # roles of a receipt / member list that do not fit a ticket
        if c not in (date, total, code) and r in {"paid_at", "amount", "price", "pay_amount"}:
            out[c] = None
    return out, df


def _prep_table(t, readme, conv, problems, stats, llm_roles=None, mask=False, donor=None, ref=None, hide=frozenset()):
    """Raw table -> (kind, DataFrame with role-named columns + provenance, meta), or (None, None, None).
    meta["llm_new"]: table that became `lines` only through llm_roles (unclassified, or classified other than `lines` without them);
    needs the consistency guard.
    donor: roles of same-named columns in other tables of the same file (one export, one column meaning); used only when
    the table is otherwise unclassified, on columns that have no role or share their role with another column.
    hide: roles no column may take (new-industry proxy: the role does not exist in the pipeline's vocabulary)."""
    df = t["df"]
    if t.get("alias"):  # abbreviation sheet: columns are (abbreviation, full name[, type]) by position
        return "aliases", df.set_axis(["alias", "full_name", "item_type"][:df.shape[1]], axis=1).map(_blank_to_none), {}
    hdr = sum(df[c].astype(str).str.strip() == str(c).strip() for c in df.columns) >= min(2, len(df.columns))
    if hdr.any():  # header line repeated inside the file (exports concatenated page by page)
        stats["non_data"] += int(hdr.sum())
        df = df[~hdr]
    descs = _desc_map(readme, t["file"], t["sheet"])
    roles0, unknown = resolve_columns(list(df.columns), descs, conv)
    if mask:  # unseen business: column roles come only from llm_roles
        roles0, unknown = {c: None for c in df.columns}, []
    if hide:
        roles0, unknown = {c: None if r in hide else r for c, r in roles0.items()}, [(c, d) for c, d in unknown if roles0[c] not in hide]
        llm_roles = {k: r for k, r in (llm_roles or {}).items() if r not in hide} or None
    for c, d in unknown:
        problems.append({"problem": "unmapped README description", "file": t["file"], "sheet": t["sheet"], "column": c,
                         "description": d, "fallback_role": roles0[c]})
    kind = classify({r for r in roles0.values() if r})
    llm_new = False
    if llm_roles:
        held = {r for r in roles0.values() if r}  # a README/name rule beats the LLM: its role is not given to a second column
        mapped = {c: llm_roles[role_key(t, c)] for c, r in roles0.items() if r is None and role_key(t, c) in llm_roles
                  and llm_roles[role_key(t, c)] not in held}
        for c, r in list(mapped.items()):
            if not _fits(r, df[c], t["sheet_year"]):
                problems.append({"problem": "llm_role_misfit", "file": t["file"], "sheet": t["sheet"], "column": c, "role": r})
                del mapped[c]
        roles0 = {c: r or mapped.get(c) for c, r in roles0.items()}
        k2 = classify({r for r in roles0.values() if r})
        if k2 != "staff_list" and "staff_id" in mapped.values() and "staff" not in roles0.values():
            # a staff code on order / sale rows is the selling staff; _staff_names maps codes to names through the staff list
            roles0 = {c: "staff" if c in mapped and r == "staff_id" else r for c, r in roles0.items()}
            mapped = {c: "staff" if r == "staff_id" else r for c, r in mapped.items()}
        # provisional kinds the LLM roles may refine: "branches" from a lone branch-code column, "items" from item keys alone
        if kind == "items" and held <= {"item_id", "item_name", "name"} and k2 not in (None, "items"):
            kind = None
        if kind is None or kind == "branches":
            kind = k2
            llm_new = kind == "lines"
        elif kind != "lines" and k2 == "lines":
            kind, llm_new = "lines", True
        elif kind == "imports" and k2 == "import_lines":  # the item column of an import-line table came from the LLM
            kind = k2
        for c, r in mapped.items():
            problems.append({"problem": "llm_mapped", "file": t["file"], "sheet": t["sheet"], "column": c, "role": r})
    if kind is None and not mask:
        rs = set(roles0.values())
        if "name" in rs and rs & {"qty"} and rs & {"amount", "unit_price"} and not rs & {"item_id", "item_name"}:
            roles0 = {c: "item_name" if r == "name" else r for c, r in roles0.items()}  # a named thing with a quantity and money: the item
            rs = set(roles0.values())
            kind = classify({r for r in rs if r})
        if rs & {"item_id", "item_name"} and rs & {"order_id", "line_no"} and rs & {"amount", "order_total"} \
                and rs & {"ordered_at", "date"} and not rs & {"qty", "qty_base", "import_id"}:
            # one service / good per row and no quantity column (a clinic visit, a pet appointment): a sale line of quantity 1
            df = df.assign(__qty1=1.0)
            roles0 = {**{c: ("order_id" if r == "line_no" else "amount" if r == "order_total" else r) for c, r in roles0.items()},
                      "__qty1": "qty"}
            kind = classify({r for r in roles0.values() if r})
    dcol = next((c for c, r in roles0.items() if r == "delivery_date"), None)
    if kind in ("orders", "lines") and not mask and not set(roles0.values()) & {"ordered_at", "date"} and dcol is not None \
            and len(df) and df[dcol].map(lambda v: not _empty(v)).mean() >= 0.95:
        # a delivery book with no order date, every row delivered: the delivery day is when the sale happened (rows left
        # undelivered would drop out of the sales, so a book with blanks keeps no order date)
        roles0 = {c: "ordered_at" if r == "delivery_date" else r for c, r in roles0.items()}
    if kind in ("orders", "lines") and not mask and not set(roles0.values()) & {"ordered_at", "date"}:
        for c in df.columns:  # sale rows with no event date: an unlabelled "Ngày ..." column holding dates is the order date
            if roles0.get(c) is None and _plain(str(c)).startswith("ngay"):
                v = [x for x in df[c].dropna().head(60) if not _empty(x)]
                ok = 0
                for x in v:
                    try:
                        parse_datetime(x.item() if isinstance(x, np.generic) else x, t["sheet_year"])
                        ok += 1
                    except (ValueError, TypeError):
                        pass
                if v and ok >= 0.9 * len(v):
                    roles0 = {**roles0, c: "ordered_at"}
                    break
    if kind in (None, "payments", "customers") and not mask and (tk := _ticket_ledger(df, roles0, t["sheet_year"])):
        (roles0, df), kind = tk, "orders"
        problems.append({"problem": "ticket_ledger", "file": t["file"], "sheet": t["sheet"],
                         "roles": {c: r for c, r in roles0.items() if r}})
    if kind is None and donor:
        vals = [r for r in roles0.values() if r]
        dup = {r for r in vals if vals.count(r) > 1}
        lent = {c: donor[c] for c, r in roles0.items() if c in donor and (r is None or r in dup) and donor[c] != r}
        trial = {c: lent.get(c, r) for c, r in roles0.items()}
        k3 = classify({r for r in trial.values() if r})
        if k3 is not None:
            roles0, kind = trial, k3
            for c, r in lent.items():
                problems.append({"problem": "same_file_role", "file": t["file"], "sheet": t["sheet"], "column": c, "role": r})
    if kind is None:
        _unclassified(t, roles0, problems)
        return None, None, None
    seq_cols = [c for c, r in roles0.items() if r == "line_no" and conv.get("seq:" + R.norm(c))]
    if kind == "lines" and seq_cols and "order_id" not in roles0.values():  # convention: lines with the same STT are one order
        roles0[seq_cols[0]] = "order_id"
    if kind == "payments":  # LLM roles for a receipt book: its date / amount are the generic order date / paid
        have = set(roles0.values())
        for a, b in (("ordered_at", "paid_at"), ("paid", "pay_amount")):
            if b not in have and a in have:
                roles0 = {c: (b if r == a else r) for c, r in roles0.items()}
    if kind == "staff_list":  # code, name, job title labelled `staff` (or the name `name`): the code-like one is staff_id, the first name-like one is staff
        sc = [c for c, r in roles0.items() if r == "staff"]
        nm = [c for c, r in roles0.items() if r == "name"]
        code = [c for c in sc if df[c].dropna().astype(str).str.fullmatch(r"[A-Za-z]{0,4}[-_]?\d+").mean() > 0.9] if len(sc) + len(nm) > 1 else []
        # the column labelled `name` is the person's name; another `staff`-labelled text column (a job title) stays raw
        rest = [c for c in nm + sc if c not in code]
        sc = sc + nm[:1] if code else sc
        roles0 = {c: ("staff_id" if c in code[:1] else "staff" if c in rest[:1] else None if c in sc else r) for c, r in roles0.items()}
    final = {}
    for c, r in roles0.items():
        g = GENERIC.get(r)
        if g:
            r = g.get(kind) or g.get("default")
            if kind == "orders" and r == "item_name":
                r = None  # a ticket ledger's "Xe" etc. is no item (and no customer): stays a raw column
        final[c] = r
    for c, r in final.items():  # one stock figure repeated for every item is a limit/threshold column (min/max stock), not stock
        if r == "stock" and kind in ("items", "inventory") and len(df) >= 10:
            s = pd.to_numeric(df[c].map(_blank_to_none), errors="coerce").dropna()
            if len(s) >= 10 and s.nunique() == 1:
                problems.append({"problem": "constant stock column", "file": t["file"], "sheet": t["sheet"], "column": c, "value": float(s.iloc[0])})
                final[c] = None
    keep = _role_winners(df, final, ref)
    new, used = {}, set()
    for c, r in final.items():
        if r == "empty":
            continue
        if r in used or (r in keep and keep[r] != c):
            problems.append({"problem": "duplicate role", "file": t["file"], "sheet": t["sheet"], "column": c, "role": r})
            r = None
        if r:
            used.add(r)
        new[c] = c if r in R.KEEP_NAME else (r or c)
    taken = {v for c, v in new.items() if v != c}
    for c, v in list(new.items()):  # a raw column already named like a role another column took ("customer_id") keeps its data
        if v == c and c in taken:
            new[c] = f"{c}_raw"
    out = df[[c for c in df.columns if c in new]].rename(columns=new).copy()
    for c in out.columns:
        out[c] = out[c].map(_blank_to_none)
    for c in R.IDS & set(out.columns):
        out[c] = out[c].map(_id)
    out["source_file"], out["source_sheet"], out["source_row"] = t["file"], t["sheet"], range(len(out))
    no_order = kind in {"lines", "orders"} and "order_id" not in out  # ledger without order codes: each row is its own order
    if no_order:
        out["order_id"] = [f"{t['file']}|{t['sheet']}|{i}" for i in range(len(out))]
        if kind == "orders" and "order_gross" not in out:
            out["order_gross"] = out["order_total"]  # a ticket's total is its goods total (no discount, no delivery)
    seq = any(r == "order_id" and (descs.get(R.norm(c), "").startswith("số thứ tự") or R.norm(c) in R.SEQ_NAMES or c in seq_cols) for c, r in roles0.items())  # order no. of a book, not a code
    return kind, out, {"year": t["sheet_year"], "no_order": no_order, "llm_new": llm_new, "raw": t, "roles0": roles0, "seq_order": seq}


def _scope_seq_ids(prep):
    """Sequence numbers of orders restart per sheet in some books: when one number sits in two sheets of a file, key them by sheet."""
    seen: dict[str, list] = {}
    for t, kind, df, meta in prep:
        if kind and meta.get("seq_order"):
            seen.setdefault(t["file"], []).append(df)
    for dfs in seen.values():
        ids = pd.concat([d["order_id"].dropna().drop_duplicates() for d in dfs])
        if ids.duplicated().any():
            for d in dfs:
                d["order_id"] = d["order_id"].where(d["order_id"].isna(), d["source_sheet"].astype(str) + "|" + d["order_id"].astype(str))


def _fill_and_clean(df, kind, st, meta):
    """Fill-down, non-data rows, duplicate lines. Returns the cleaned frame."""
    keys = [k for k in KEYS[kind] if k in df]
    if kind == "lines":  # footers ("Tổng tháng", "Ghi chú: ...") may sit in the order-id column: no item and no qty
        item = df.reindex(columns=["item_id", "item_name"]).notna().any(axis=1)
        has_qty = df.reindex(columns=["qty", "qty_base"]).notna().any(axis=1)
        oid0 = df["order_id"] if "order_id" in df else pd.Series([None] * len(df), index=df.index)
        total = df["item_name"].map(lambda v: not _empty(v) and bool(re.match(r"(tong|cong|ghi chu|total)\b", _plain(str(v))))) if "item_name" in df else item & False
        nd = ~item & (oid0.isna() | ~has_qty) | (total & ~has_qty)  # "TỔNG NGÀY 17/06" subtotal rows carry an amount but no quantity
        if "item_name" in df:  # voucher / points / shipping rows: rulebook §1 revenue = goods lines only (kept in order_extras)
            ng = _non_goods(df)
            st["non_goods_rows"] = st.get("non_goods_rows", 0) + int((ng & ~nd).sum())
            nd |= ng
    else:
        nd = ~df[keys].notna().any(axis=1) if keys else pd.Series(False, index=df.index)
        if kind == "orders" and meta["no_order"]:  # footer text may sit in the date column: a ticket has a total
            nd = df.reindex(columns=["order_total", "order_gross"]).isna().all(axis=1)
        if kind == "orders":  # subtotal rows ("tổng 01/05") in the order-id column carry no date and no status
            tot = df["order_id"].map(lambda v: not _empty(v) and bool(re.match(r"(tong|cong|total)\b", _plain(str(v)))))
            nd |= tot & ~df.reindex(columns=["ordered_at", "status_raw"]).notna().any(axis=1)
    st["non_data"] += int(nd.sum())
    df = df[~nd].reset_index(drop=True)
    if kind == "lines":
        item = df.reindex(columns=["item_id", "item_name"]).notna().any(axis=1)
        oid = df["order_id"] if "order_id" in df else pd.Series([None] * len(df), index=df.index)
        filled = oid.where(item | oid.notna()).ffill()
        miss = oid.isna() & item & filled.notna()
        df = df.assign(order_id=oid.where(~miss, filled))
        st["fill_order_id"] += int(miss.sum())
        cols = [c for c in R.ORDER_LEVEL if c in df]
        m = df["order_id"].notna()
        g = df[m].groupby("order_id")[cols].transform("first")
        for c in cols:
            gap = m & df[c].isna() & g[c].reindex(df.index).notna()
            df[c] = df[c].where(~gap, g[c].reindex(df.index))
            st["fills"][c] = st["fills"].get(c, 0) + int(gap.sum())
    if kind == "lines" and not meta["no_order"]:  # tables not written per order keep identical rows
        dup = df.drop(columns=PROV).duplicated() & df["order_id"].notna()
        st["dup_dropped"] += int(dup.sum())
        df = df[~dup]
    return df.reset_index(drop=True)


FACTOR_CELL = re.compile(r"\s*1\s+(.+?)\s*=\s*(\d[\d.,]*)\s+(.+?)\s*")


NESTED_FACTOR = re.compile(r"\s*(\d[\d.,]*)\s+([^\d\s].*?)\s*")  # "15 vỉ": 15 of the unit one level down


def _nested_factors(df):
    """Factor cells "N <unit>" count N of another big unit of the same item ("hộp = 15 vỉ", "vỉ = 12 viên"): multiply out; unresolved cells stay text."""
    key = df["item_id"] if "item_id" in df and df["item_id"].notna().any() else df["item_name"]
    df = df.copy()
    unit = df["big_unit"].map(lambda v: None if _empty(v) else _plain(str(v)))
    for _ in range(5):  # chains: thùng = 10 hộp, hộp = 15 vỉ
        todo = False
        for i in df.index[df["factor"].map(lambda v: not _empty(v) and bool(NESTED_FACTOR.fullmatch(str(v))))]:
            n, u = NESTED_FACTOR.fullmatch(str(df.at[i, "factor"])).groups()
            for j in df.index[(key == key[i]) & (unit == _plain(u))]:
                try:
                    inner = parse_money(df.at[j, "factor"])
                except (ValueError, TypeError):
                    continue
                df.at[i, "factor"] = parse_money(n) * inner
                break
            else:
                todo = True
        if not todo:
            break
    return df


def _parse_table(df, kind, st, problems, year):
    texts = None
    if kind == "lines" and "price" in df and "unit_price" not in df:  # the price written on a sale line is that line's unit price
        df = df.rename(columns={"price": "unit_price"})
        problems.append({"problem": "line price read as unit price"})
    if kind == "unit_conversions" and {"factor", "big_unit"} <= set(df) and ("item_id" in df or "item_name" in df):
        df = _nested_factors(df)
    if kind == "unit_conversions" and "factor" in df:  # factor written as text "1 thùng = 4 bịch": big unit, factor, base unit in one cell
        m = df["factor"].map(lambda v: FACTOR_CELL.fullmatch(str(v)) if not _empty(v) else None)
        if m.notna().any():
            df = df.copy()
            for col, g in (("big_unit", 1), ("base_unit", 3)):
                got = m.map(lambda x, g=g: x[g] if x else None)
                df[col] = df[col].where(df[col].notna(), got) if col in df else got
            df["factor"] = df["factor"].where(m.isna(), m.map(lambda x: x[2] if x else None))
    if kind == "unit_conversions" and "factor" in df and "big_unit" not in df and "base_unit" in df:
        df = df.rename(columns={"base_unit": "big_unit"})  # a conversion table's only unit column names the unit `factor` converts (G3 labelled "Đơn vị" base_unit)
    if "order_time" in df and ("ordered_at" not in df or df["ordered_at"].map(_empty).all()) and _dates_not_times(df["order_time"]):
        # a column labelled the time of day that holds dates ("46082", "01/03/2026"): the order's date
        df = df.drop(columns=[c for c in ("ordered_at",) if c in df]).rename(columns={"order_time": "ordered_at"})
    for c in list(df.columns):
        if c in R.MONEY or c in R.NUMBER or c in R.DATE or c == "order_time":
            df[c], tx, n, ex, nf = _parse_col(df[c], c, year)
            texts = tx if tx is not None else texts
            st["parse"][f"{kind}.{c}"] = st["parse"].get(f"{kind}.{c}", [0, 0])
            st["parse"][f"{kind}.{c}"][0] += n
            st["parse"][f"{kind}.{c}"][1] += nf
            if nf:
                problems.append({"problem": "parse failure", "kind": kind, "column": c, "n": nf, "n_nonempty": n, "examples": ex})
    if texts is not None and texts.notna().any() and "unit" not in df:
        df["unit"] = texts
    if "order_time" in df and "ordered_at" in df:
        d = df["ordered_at"]
        t = df["order_time"].where(d.dt.normalize() == d)
        df["ordered_at"] = d + t.fillna(pd.Timedelta(0))  # an unread time leaves the date as it is (NaT + date was NaT)
        df = df.drop(columns="order_time")
    return df


def _status(orders: pd.DataFrame, problems, lines=None):
    if "status_raw" in orders and orders["status_raw"].notna().any() and orders["status_raw"].dropna().map(map_status).isna().all():
        # no value names any order status (a service type, a category): not a status column; the note may still say one
        problems.append({"problem": "status column names no status", "values": [str(v) for v in orders["status_raw"].dropna().unique()[:5]]})
        orders = orders.rename(columns={"status_raw": "status_label"})
    if "status_raw" not in orders:  # S8: a status word in the order's notes (README pattern), else a recorded sale is completed
        src = lines if lines is not None and "note" in lines else orders if "note" in orders else None
        st = pd.Series(None, index=orders.index, dtype=object)
        if src is not None:
            s = src.assign(_st=src["note"].map(map_status)).dropna(subset=["_st"]).drop_duplicates("order_id")
            st = orders["order_id"].map(s.set_index("order_id")["_st"])
        problems.append({"problem": "no status column", "status_from_note": int(st.notna().sum()), "assumed_completed": int(st.isna().sum())})
        orders["status"] = st.where(st.notna(), "completed")
        return orders
    st = orders["status_raw"].map(map_status)
    if st.notna().sum() >= 20 and (st == "returned").sum() > 0.5 * st.notna().sum():
        # most orders "returned" is not a shop's history: "trả" there is handing the goods back (laundry, repairs), i.e. done
        problems.append({"problem": "returned is most orders: read as completed",
                         "values": [str(v) for v in orders.loc[st == "returned", "status_raw"].dropna().unique()[:5]]})
        pending = orders["status_raw"].map(lambda v: not _empty(v) and "chua" in _plain(str(v)))
        st = st.where(st != "returned", "completed").mask((st == "returned") & pending, "shipping")  # "chưa trả": not handed back yet
    for v in orders.loc[st.isna() & orders["status_raw"].notna(), "status_raw"].unique():
        problems.append({"problem": "unknown status value", "value": str(v)})
    orders["status"] = st
    return orders


HONORIFIC = re.compile(r"(?:a|anh|c|chị|chi|e|em)(?:\.\s*|\s+)(.+)", re.IGNORECASE)


def _staff_match(staff_list):
    """value -> the staff list's full names it may stand for: a staff code, a call name ("A.Đức", "a Đức", "Đức") ending in
    a full name, or the full name itself."""
    full = list(staff_list["staff"].dropna().unique())
    by_id = {str(i): n for i, n in zip(staff_list["staff_id"], staff_list["staff"], strict=True) if not _empty(i) and not _empty(n)} if "staff_id" in staff_list else {}
    last = {}
    for n in full:
        last.setdefault(_plain(str(n).split()[-1]), set()).add(n)

    def hits(v):
        if str(v).strip() in by_id:  # the order carries the staff code
            return {by_id[str(v).strip()]}
        m = HONORIFIC.fullmatch(str(v).strip())
        k = _plain(m[1] if m else str(v))
        return last.get(k.split()[-1] if k else k, set()) | {n for n in full if _plain(n) == k}

    return hits


def staff_namer(staff_list):
    """value -> the one full name it stands for, None when it names no one or several; None without a staff list."""
    if staff_list is None or "staff" not in staff_list:
        return None
    hits = _staff_match(staff_list)

    def one(v):
        if _empty(v):
            return None
        h = hits(v)
        return next(iter(h)) if len(h) == 1 else None

    return one


def _staff_names(orders, staff_list, problems):
    """Codes map through staff_id. A ledger writes staff by their call name ("A.Đức", "a Đức", "Đức"); the staff list has full names: map to the one full name ending in it."""
    if "staff" not in staff_list:
        return orders
    hits = _staff_match(staff_list)

    def one(v):
        if _empty(v):
            return v
        hit = hits(v)
        if len(hit) == 1:
            return next(iter(hit))
        problems.append({"problem": "staff name not in staff list", "value": str(v), "n_match": len(hit)})
        return v

    orders["staff"] = orders["staff"].map(one)
    return orders


PLATE = re.compile(r"\s*(\d{2}[A-Za-zĐ]{1,2}\d?[-\s]?\d{3}\.?\d{2})\s*$")  # trailing plate of a "model plate" cell, e.g. 59B6-219.16


def _vehicles(orders: pd.DataFrame, problems):
    """Repair-ticket ledger: the vehicle cell (model + plate in one cell, README) -> `plate` and `model`; `warranty` = note says bảo hành and Tiền is 0.
    Model spellings that share a plate (case, abbreviation) are one model; its name is the most frequent spelling."""
    cell = orders["vehicle"].map(lambda v: None if _empty(v) else str(v).strip())
    plate = cell.map(lambda v: m[1].upper().replace(" ", "") if v and (m := PLATE.search(v)) else None)
    spell = cell.map(lambda v: PLATE.sub("", v).strip() if v else None)
    if (cell.notna() & plate.isna()).any():
        problems.append({"problem": "vehicle cell without plate", "n": int((cell.notna() & plate.isna()).sum())})
    parent: dict = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for sp, pl in zip(spell, plate, strict=True):
        if sp and pl:
            parent[find(_plain(sp))] = find("plate:" + pl)
    key = spell.map(lambda sp: find(_plain(sp)) if sp else None)
    top = pd.DataFrame({"k": key, "s": spell}).dropna().groupby("k")["s"].agg(lambda s: s.value_counts().index[0])
    orders["plate"], orders["model"] = plate, key.map(top)
    note = orders["note"].map(lambda v: "bao hanh" in _plain(str(v)) if not _empty(v) else False) if "note" in orders else False
    orders["warranty"] = note & (orders["order_total"].fillna(0) == 0) if "order_total" in orders else note
    return orders


def _walk_in(orders: pd.DataFrame, problems):
    has_id = "customer_id" in orders and orders["customer_id"].notna().any()
    name = orders["customer_name"].map(lambda v: _plain(str(v)) in WALK_IN if not _empty(v) else False) if "customer_name" in orders else pd.Series(False, index=orders.index)
    if not has_id and "customer_name" not in orders:
        problems.append({"problem": "no customer columns, walk_in unknown"})
        orders["walk_in"] = pd.array([pd.NA] * len(orders), dtype="boolean")
        return orders
    orders["walk_in"] = (orders["customer_id"].isna() if has_id else False) | name
    return orders


def _factors(readme, conv_df, items_df):
    """(item key, unit) -> factor; item key -> base unit set (normalized)."""
    fac, base = {}, {}
    for u in readme["unit_conversions"]:
        k = ("nm", _plain(u["item"]))
        fac[(k, _plain(u["big_unit"]))] = u["factor"]
        base[k] = _plain(u["base_unit"])
    if conv_df is not None:
        for r in conv_df.to_dict("records"):
            ks = [("id", r["item_id"])] if r.get("item_id") else []
            ks += [("nm", _plain(str(r["item_name"])))] if not _empty(r.get("item_name")) else []
            if _empty(r.get("big_unit")) or _empty(r.get("factor")):
                continue
            for k in ks:
                fac[(k, _plain(str(r["big_unit"])))] = r["factor"]
                if not _empty(r.get("base_unit")):
                    base[k] = _plain(str(r["base_unit"]))
    if items_df is not None and "base_unit" in items_df:
        for r in items_df.to_dict("records"):
            if _empty(r.get("base_unit")):
                continue
            if r.get("item_id"):
                base.setdefault(("id", r["item_id"]), _plain(str(r["base_unit"])))
            if not _empty(r.get("item_name")):
                base.setdefault(("nm", _plain(str(r["item_name"]))), _plain(str(r["base_unit"])))
    return fac, base


def _qty_base(lines, readme, conv_df, items_df, stats):
    fac, base = _factors(readme, conv_df, items_df)
    out, susp = [], 0
    ids = lines["item_id"] if "item_id" in lines else [None] * len(lines)
    nms = lines["item_name"] if "item_name" in lines else [None] * len(lines)
    units = lines["unit"] if "unit" in lines else [None] * len(lines)
    for q, i, n, u in zip(lines["qty"], ids, nms, units, strict=True):
        keys = ([("id", i)] if i else []) + ([("nm", _plain(str(n)))] if not _empty(n) else [])
        un = _plain(str(u)) if not _empty(u) else None
        f = next((fac[(k, un)] for k in keys if (k, un) in fac), None)
        if f is None:
            f = 1.0
            if un is not None and any(k in base and base[k] != un for k in keys):  # not the base unit and no factor: unknown, not 1
                f = float("nan")
                susp += 1
        out.append(q * f)
    lines["qty_base"] = out
    stats["qty_base_default_suspicious"] = susp
    return lines


TOPPING = re.compile(r"(?:(\d+)\s+)?(.+?)\s*\(\s*(\d[\d.,]*\s*(?:đ|d|vnd|₫|k)?)\s*\)", re.IGNORECASE)
TOPPING_LINE_NAN = ("unit_price", "line_discount", "cost")


def _topping_parts(name):
    """'Trà (M) + 2 Trân châu đen (14.000đ)' -> ('Trà (M)', [(2, 'Trân châu đen', 14000.0)]); None unless EVERY joined part has a '(money)' (rulebook, Cà phê)."""
    head, *rest = re.split(r"\s+\+\s+", name.strip())
    if not rest or not head:
        return None
    out = []
    for part in rest:
        m = TOPPING.fullmatch(part.strip())
        if not m:
            return None
        out.append((int(m[1]) if m[1] else 1, m[2].strip(), parse_money(m[3])))
    return head.strip(), out


def _split_toppings(lines, items, stats, problems):
    """Rulebook 'Topping ghi chung ô với món': 'Món + 2 Topping (14.000đ)' is the drink line (amount minus the toppings) plus one 'Topping X' line per topping."""
    if lines is None or "item_name" not in lines or "amount" not in lines or "qty" not in lines:
        return lines
    lines = lines.reset_index(drop=True)
    cat: dict[str, tuple] = {}
    for df in (items, lines):
        if df is not None and "item_name" in df:
            ids = df["item_id"] if "item_id" in df else [None] * len(df)
            for n, i in zip(df["item_name"], ids, strict=True):
                if not _empty(n) and " + " not in str(n):
                    cat.setdefault(_plain(str(n)), (n, None if _empty(i) else i))
    nxt = lines.groupby("order_id")["line_no"].max().to_dict() if {"order_id", "line_no"} <= set(lines) else {}
    new, n_split = [], 0
    for i, name in lines["item_name"].items():
        if _empty(name) or " + " not in str(name) or _empty(lines.at[i, "amount"]) or not (sp := _topping_parts(str(name))):
            continue
        row, drink = lines.loc[i], lines.loc[i].copy()
        lines.at[i, "item_name"], tot = sp[0], 0.0
        for k, (q, t, amt) in enumerate(sp[1], 1):
            nm, iid = cat.get(_plain("Topping " + t), ("Topping " + t, None))
            r = row.copy()
            r["item_name"], r["qty"], r["amount"], r["unit"] = nm, float(q), amt, None
            if "item_id" in r:
                r["item_id"] = iid
            if "qty_base" in r:
                r["qty_base"] = float(q)
            for c in TOPPING_LINE_NAN:
                if c in r:
                    r[c] = np.nan
            if "line_no" in r and not _empty(drink["line_no"]):
                nxt[drink["order_id"]] = r["line_no"] = nxt[drink["order_id"]] + 1
            r["_pos"] = i + k / 100
            new.append(r)
            tot += amt
        lines.at[i, "amount"] = drink["amount"] - tot
        n_split += 1
    stats["topping_split_lines"] = n_split
    if n_split:
        problems.append({"problem": "topping split", "n": n_split, "why": "rulebook: topping in the dish cell is its own item (qty and amount)"})
        lines["_pos"] = lines.index.astype(float)
        lines = pd.concat([lines, pd.DataFrame(new)], ignore_index=True).sort_values("_pos", kind="stable").drop(columns="_pos").reset_index(drop=True)
    return lines


def _share(ok, n):
    return None if n == 0 else ok / n


def _check(value, n):
    return {"value": value, "n": n, "pass": value is None or value >= MIN_RATE}


def canonical(biz_dir, llm_roles: dict | None = None, mask: bool = False, hide_roles=None) -> dict:
    """hide_roles: roles removed from the vocabulary (new-industry proxy; default env DATAMATE_HIDE_ROLES, comma-separated);
    their columns stay as open raw columns. Env DATAMATE_OPEN_SCHEMA=0 leaves the open schema out (closed baseline)."""
    if hide_roles is None:
        hide_roles = [r for r in os.environ.get("DATAMATE_HIDE_ROLES", "").split(",") if r]
    return _canonical(str(biz_dir), json.dumps(llm_roles, sort_keys=True) if llm_roles else None, mask, tuple(sorted(hide_roles)),
                      os.environ.get("DATAMATE_OPEN_SCHEMA", "1") != "0")


def _non_goods(df) -> pd.Series:
    """Voucher / points / shipping rows between goods lines: no quantity, a NON_GOODS name (README: not goods)."""
    if "item_name" not in df:
        return pd.Series(False, index=df.index)
    has_qty = df.reindex(columns=["qty", "qty_base"]).notna().any(axis=1)
    return ~has_qty & df["item_name"].map(lambda v: not _empty(v) and bool(NON_GOODS.match(_plain(str(v)))))


def _extra_kind(name) -> str:
    t = _plain(str(name))
    return "points" if re.search(r"\bdiem\b", t) else "ship" if t.startswith("phi") else "voucher"


def _extras(df, problems, year):
    """The non-goods rows of a sales table as order_extras rows (order_id, kind, amount as a positive number); the order date is resolved later."""
    ng = _non_goods(df)
    if not ng.any() or "amount" not in df or "order_id" not in df:
        return None
    item = df.reindex(columns=["item_id", "item_name"]).notna().any(axis=1)  # same fill-down as _fill_and_clean: a blank order code belongs to the order above
    ex = df.loc[ng, ["order_id", "item_name", "amount"]].assign(order_id=lambda x: x["order_id"].fillna(df["order_id"].where(item | df["order_id"].notna()).ffill()))
    ex["amount"] = _parse_col(ex["amount"], "amount", year)[0].abs()
    no_id = ex["order_id"].isna() | ex["amount"].isna()
    if no_id.any():
        problems.append({"problem": "extra row without order id or amount", "n": int(no_id.sum())})
    ex = ex[~no_id].drop_duplicates()  # identical rows of one order are an export error (§8)
    ex["kind"] = ex["item_name"].map(_extra_kind)
    return ex[["order_id", "kind", "amount"]].reset_index(drop=True)


def _keep(kind, df, meta, st, problems, parts):
    st["rows_raw"][kind] = st["rows_raw"].get(kind, 0) + len(df)
    if kind == "lines" and (ex := _extras(df, problems, meta["year"])) is not None:
        parts.setdefault("order_extras", []).append(ex)
    df = _fill_and_clean(df, kind, st, meta)
    if kind == "items" and "factor" in df:  # catalogue conversion column ("1 lốc = 4 gói; 1 thùng = 24 gói"): one unit_conversions row per part
        cv = df[df["factor"].notna()]
        if len(cv):
            cv = cv.assign(factor=cv["factor"].map(lambda v: [x.strip() for x in str(v).split(";") if x.strip()] or [v])).explode("factor")
            cv = cv[[c for c in ("item_id", "item_name", "big_unit", "factor", "base_unit", *PROV) if c in cv]]
            parts.setdefault("unit_conversions", []).append(_parse_table(cv, "unit_conversions", st, problems, meta["year"]))
        df = df.drop(columns=[c for c in ("factor", "big_unit") if c in df])
    parts.setdefault(kind, []).append(_parse_table(df, kind, st, problems, meta["year"]))


def _line_match(lines, orders) -> float | None:
    """Share of orders in both whose per-order sum of line amounts is within 1 of order_gross or order_total."""
    if "amount" not in lines or "order_id" not in lines:
        return None
    s = lines.groupby("order_id")["amount"].sum(min_count=1).dropna()
    cols = [c for c in ("order_gross", "order_total") if c in orders]
    if not cols:
        return None
    o = orders.groupby("order_id")[cols].first()  # first non-null per order: other order-keyed tables (lots, payments) lack totals
    both = s.index.intersection(o.index)
    if len(both) < 0.5 * len(s):  # a side table (debt, instalment book) covering a few orders is not the sale-order table
        return None
    ok = pd.Series(False, index=both)
    for c in ("order_gross", "order_total"):
        if c in o:
            ok |= (o.loc[both, c] - s[both]).abs() <= 1
    return float(ok.mean())


SALE_WORDS = {"ban", "ban ra", "ban hang", "xuat ban"}
RETURN_WORDS = {"doi tra", "tra hang", "tra lai", "khach tra", "hoan tra", "hang tra"}


def _signed_returns(lines, problems) -> None:
    """A line-type column holding only a sale word and a return word (bán / đổi trả): a return line takes back a sale, so its
    qty and amount count negative (net revenue, net quantity). In place."""
    for c in lines.columns:
        if c.startswith("source_") or lines[c].dtype != object:
            continue
        v = lines[c].map(lambda x: None if _empty(x) else _plain(str(x)))
        vals = set(v.dropna())
        if not vals or len(vals) > 4 or not vals <= SALE_WORDS | RETURN_WORDS or not vals & SALE_WORDS or not vals & RETURN_WORDS:
            continue
        ret = v.isin(RETURN_WORDS)
        for k in ("qty", "qty_base", "amount"):
            if k in lines:
                lines.loc[ret, k] = -pd.to_numeric(lines.loc[ret, k], errors="coerce").abs()
        problems.append({"problem": "return_lines_negated", "column": c, "n": int(ret.sum())})
        return


def _row_match(lines) -> tuple[float | None, int]:
    """(share, n) over rows with qty, unit_price, amount: qty*unit_price (minus line_discount if given, or plus one other money
    column of the row: a per-line fee such as a making charge) within 1 of amount."""
    if not {"qty", "unit_price", "amount"} <= set(lines):
        return None, 0
    extra = [c for c in lines if c in R.MONEY - {"qty", "unit_price", "amount", "line_discount", "order_total", "order_gross", "paid",
                                                 "debt_left", "ship_fee", "pay_amount", "tradein", "order_discount", "refund_amount"}]
    d = lines.reindex(columns=["qty", "unit_price", "amount", "line_discount", *extra])
    d = d.dropna(subset=["qty", "unit_price", "amount"])
    g = d.qty * d.unit_price
    ok = ((g - d.amount).abs() <= 1) | ((g - d.line_discount - d.amount).abs() <= 1)  # NaN discount -> False
    best = ok
    for c in extra:  # one fee column explains the rows on its own (columns are not mixed row by row)
        okc = ok | ((g + pd.to_numeric(d[c], errors="coerce") - d.amount).abs() <= 1)
        if okc.mean() > best.mean():
            best = okc
    ok = best
    return (float(ok.mean()) if len(d) else None), len(d)


def _repair_candidates(pooled, tp, fixed: set, sample=LLM_REPAIR_SAMPLE, raw: frozenset = frozenset()):
    """Ranked role assignments {qty, unit_price, amount[, line_discount]: column} that satisfy the row identity on a sample.
    Candidates: numeric-role columns parsed in >= LLM_REPAIR_NUMERIC of their non-empty cells. `fixed` = columns whose role came
    from README/name rules: they may only keep their own role. Rank: passes LLM_ROWS_MATCH, fewest role changes, share, column order.
    Cost: K candidates -> K(K-1)(K-2)*(K-2) numpy scorings of <= `sample` rows (K=10: 5760, K=16: ~47k)."""
    fail = {}
    for p in tp:
        if p["problem"] == "parse failure":
            fail[p["column"]] = fail.get(p["column"], 0) + p["n"]
    # `raw`: columns with no role at all (rule, README or LLM); they may only take the missing `qty` role, so a base-unit quantity
    # column is not pulled into `qty` when the line-unit quantity sits unlabelled beside it
    num = {c: pd.to_numeric(pooled[c], errors="coerce") for c in pooled if c in R.MONEY | R.NUMBER}
    for c in raw:  # unparsed raw text such as "1 cái": read as a quantity
        num[c] = pd.to_numeric(pooled[c].map(lambda v: None if _empty(v) else parse_qty(v)[0]), errors="coerce")
    cols = [c for c, v in num.items() if v.notna().any() and v.notna().sum() / (v.notna().sum() + fail.get(c, 0)) >= LLM_REPAIR_NUMERIC]
    if len(cols) < 3:
        return []
    X = np.column_stack([num[c].to_numpy(float)[:sample] for c in cols])
    out = []
    for q, u, a in itertools.permutations(range(len(cols)), 3):
        m = ~np.isnan(X[:, [q, u, a]]).any(axis=1)
        if m.sum() < LLM_ROWS_MIN or min((X[m, i] != 0).mean() for i in (q, u, a)) < 0.5:  # all-zero columns pass 0*x=0 trivially
            continue
        if cols[u] in raw or cols[a] in raw:
            continue
        base = np.abs(X[m, q] * X[m, u] - X[m, a]) <= 1
        for d in [None] + [i for i in range(len(cols)) if i not in (q, u, a) and cols[i] not in raw]:
            roles = {"qty": cols[q], "unit_price": cols[u], "amount": cols[a], **({} if d is None else {"line_discount": cols[d]})}
            if any(c in fixed and c != r or r in fixed and c != r for r, c in roles.items()):
                continue
            ok = base if d is None else base | (np.abs(X[m, q] * X[m, u] - X[m, d] - X[m, a]) <= 1)
            inv = {c: r for r, c in roles.items()}
            changes = sum(inv.get(c) != c and (c in inv or c in roles) for c in cols if c not in fixed)
            share = float(ok.mean())
            out.append((share < LLM_ROWS_MATCH, changes, -share, tuple(cols.index(c) for c in roles.values()), roles))
    # among passing assignments trust the LLM most (fewest changes), not the highest share: degenerate fits can score higher
    return [r[4] for r in sorted(out, key=lambda x: x[:4])]


def _lines_name(role) -> str:
    """Column name a role gets in a sale-line table (generic roles by kind; a line's `price` is its unit price, see _parse_table)."""
    g = GENERIC.get(role)
    role = (g.get("lines") or g.get("default") or role) if g else role
    return "unit_price" if role == "price" else role


def _lines_decision(pooled, orders):
    """G3 guard: (share, check, accepted). Orders check first; flat ledger / incomparable orders fall back to the row identity."""
    m = None if orders is None else _line_match(pooled, orders)
    if m is not None:
        return m, "orders", m >= LLM_LINES_MATCH
    m, n = _row_match(pooled)
    return m, "rows", n >= LLM_ROWS_MIN and m is not None and m >= LLM_ROWS_MATCH


def _try_repair(grp, roles, llm_roles, readme, conv, mask, st, orders, hide=frozenset()):
    """Rebuild the group with `roles` ({role: pooled column}) patched into llm_roles. The reassigned columns lose their old roles, no
    other column changes. -> (trial stats, problems, parts, share, check, from, to) if the rebuilt group passes the guard, else None."""
    inv = {c: r for r, c in roles.items()}
    patched, frm, to = dict(llm_roles), {}, {}
    for _, meta in grp:
        for c, r in meta["roles0"].items():
            k, n = role_key(meta["raw"], c), _lines_name(r)  # `roles` / `inv` speak the line-table column names
            if llm_roles.get(k) != r or n not in inv and n not in roles:
                continue
            if inv.get(n) == n:
                continue
            frm[c], to[c] = r, inv.get(n)
            if n in inv:
                patched[k] = inv[n]
            else:
                del patched[k]
        for c, r in meta["roles0"].items():  # an unlabelled column given a role (only `qty`, see _repair_candidates)
            if r is None and c in inv:
                patched[role_key(meta["raw"], c)] = inv[c]
                frm[c], to[c] = None, inv[c]
    trial, tp, parts_t, mapped = copy.deepcopy(st), [], {}, []
    for _, meta in grp:
        kind, df, m2 = _prep_table(meta["raw"], readme, conv, mapped, copy.deepcopy(st), patched, mask, hide=hide)
        if kind != "lines" or not m2["llm_new"]:
            return None
        _keep("lines", df, m2, trial, tp, parts_t)
    m, check, ok = _lines_decision(pd.concat(parts_t["lines"], ignore_index=True, sort=False), orders)
    return (trial, tp + [p for p in mapped if p["problem"] == "llm_mapped"], parts_t, m, check, frm, to) if ok else None


@cache
def _canonical(path: str, llm_json: str | None = None, mask: bool = False, hide_roles: tuple = (), open_schema: bool = True) -> dict:
    llm_roles = json.loads(llm_json) if llm_json else None
    hide = frozenset(hide_roles)
    raw = load_business(path)
    readme = raw["readme"]
    problems = list(raw["problems"])
    conv = R.conv_pairs(readme["conventions"])  # conventions are still read when mask=True
    st = {"fill_order_id": 0, "fills": {}, "non_data": 0, "dup_dropped": 0, "parse": {}, "unclassified_rows": 0,
          "blank_dropped": sum(t["n_blank_dropped"] for t in raw["tables"]),
          "rows_raw": {}, "rows_kept": {}, "coverage": coverage(readme)}
    parts: dict[str, list] = {}
    n_raw, pending, aliases = 0, [], []
    from datamate.norm import phone
    books = [(k, t["df"]) for t in raw["tables"] if (k := phone.kind(t["df"]))]  # phone-shop side books are read by phone.attach
    n_raw += sum(len(d) for _, d in books)
    tabs = [t for t in raw["tables"] if not phone.kind(t["df"])]
    llm_roles = _harmonize_llm_roles(llm_roles, tabs)
    if llm_roles:
        llm_roles = _link_ids(tabs, readme, conv, llm_roles, problems, mask)
    # dry pass (no problems / stats recorded): which values each id role takes in every table, so a table whose columns
    # compete for one id role keeps the column that joins with the rest of the business
    dry = [(t, *_prep_table(t, readme, conv, [], copy.deepcopy(st), llm_roles, mask, hide=hide)) for t in tabs]
    refs = _id_refs(dry)
    prep = [(t, *_prep_table(t, readme, conv, problems, st, llm_roles, mask, ref=ref, hide=hide)) for t, ref in zip(tabs, refs)]
    for i, (t, kind, _, _) in enumerate(prep):  # second pass: an unclassified table borrows same-file column meanings
        if kind is None and (donor := _same_file_roles(prep, t)):
            tp: list = []
            res = _prep_table(t, readme, conv, tp, st, llm_roles, mask, donor, ref=refs[i], hide=hide)
            if res[0] is not None:
                drop = next((j for j, p in enumerate(problems) if p.get("problem") == "unclassified table"
                             and p["file"] == t["file"] and p["columns"] == list(t["df"].columns)), None)
                if drop is not None:
                    problems.pop(drop)
                problems += [p for p in tp if p.get("problem") != "llm_mapped"]
                prep[i] = (t, *res)
    _scope_seq_ids(prep)
    prep_roles = {OS.table_key(t): (meta.get("roles0") if kind and kind != "aliases" else None) for t, kind, _, meta in prep}
    for t, kind, df, meta in prep:
        n_raw += t["n_data_rows"]
        if kind is None:
            st["unclassified_rows"] += t["n_data_rows"]
            continue
        if kind == "aliases":
            aliases.append(df)
            continue
        if meta["llm_new"]:
            pending.append((df, meta))
            continue
        _keep(kind, df, meta, st, problems, parts)
    groups: dict[tuple, list] = {}
    for df, meta in pending:  # sheets of one export (same column->role map) get one decision: never keep some months, drop others
        groups.setdefault(tuple(sorted(((str(c), str(r)) for c, r in meta["roles0"].items()))), []).append((df, meta))
    for grp in groups.values():
        orders = pd.concat(parts["orders"], ignore_index=True, sort=False) if "orders" in parts else None
        trial, tp, parts_t = copy.deepcopy(st), [], {}
        for df, meta in grp:
            _keep("lines", df, meta, trial, tp, parts_t)
        pooled = pd.concat(parts_t["lines"], ignore_index=True, sort=False)
        m, check, ok = _lines_decision(pooled, orders)
        if ok:
            st.update(trial)
            problems += tp
            parts.setdefault("lines", []).extend(parts_t["lines"])
            if parts_t.get("order_extras"):
                parts.setdefault("order_extras", []).extend(parts_t["order_extras"])
            continue
        llm_cols = {_lines_name(r) for c, r in grp[0][1]["roles0"].items() if llm_roles.get(role_key(grp[0][1]["raw"], c)) == r}
        rep = None
        raw = frozenset(c for _, mt in grp for c, r in mt["roles0"].items() if r is None and c in pooled) - set(PROV)
        for roles in _repair_candidates(pooled, tp, set(pooled) - llm_cols - raw, raw=raw)[:LLM_REPAIR_TRIES]:
            if rep := _try_repair(grp, roles, llm_roles, readme, conv, mask, st, orders, hide):
                break
        if rep:
            trial, tp2, parts_t, m, check, frm, to = rep
            sheets = {(mt["raw"]["file"], mt["raw"]["sheet"]) for _, mt in grp}
            problems[:] = [p for p in problems if not (p["problem"] == "llm_mapped" and (p["file"], p["sheet"]) in sheets)]
            st.update(trial)
            problems += tp2 + [{"problem": "llm_lines_repaired", "file": mt["raw"]["file"], "sheet": mt["raw"]["sheet"], "from": frm,
                                "to": to, "match_share": m, "check": check, "n_sheets": len(grp)} for _, mt in grp]
            parts.setdefault("lines", []).extend(parts_t["lines"])
            if parts_t.get("order_extras"):
                parts.setdefault("order_extras", []).extend(parts_t["order_extras"])
            continue
        for _, meta in grp:
            t = meta["raw"]
            problems.append({"problem": "llm_lines_rejected", "file": t["file"], "sheet": t["sheet"], "match_share": m,
                             "check": check, "n_sheets": len(grp)})
            _unclassified(t, meta["roles0"], problems)
            st["unclassified_rows"] += t["n_data_rows"]
            prep_roles[OS.table_key(t)] = None
    tables = {k: pd.concat(v, ignore_index=True, sort=False) for k, v in parts.items()}
    st["rows_raw_total"] = n_raw
    st["rows_kept"] = {k: len(v) for k, v in tables.items() if k != "order_extras"}  # extras are lines already counted as non-data
    lines = tables.get("lines")
    if aliases:
        al = pd.concat(aliases, ignore_index=True).dropna(subset=["alias", "full_name"])
        st["rows_kept"]["aliases"] = sum(map(len, aliases))
        if lines is not None and "item_name" in lines:
            full = dict(zip(al["alias"].map(_plain), al["full_name"], strict=True))
            st["alias_expanded"] = int(lines["item_name"].map(lambda v: not _empty(v) and _plain(str(v)) in full).sum())
            lines["item_name"] = lines["item_name"].map(lambda v: full.get(_plain(str(v)), v) if not _empty(v) else v)
        if "item_type" in al:
            cat = al.drop_duplicates("full_name").rename(columns={"full_name": "item_name", "item_type": "item_group"})[["item_name", "item_group"]]
            tables["items"] = pd.concat([cat, tables["items"]], ignore_index=True, sort=False) if "items" in tables else cat


    if lines is not None and "amount" not in lines and {"qty", "unit_price"} <= set(lines):
        # a sale book that writes quantity and unit price but no line total: the total is their product
        lines["amount"] = pd.to_numeric(lines["qty"], errors="coerce") * pd.to_numeric(lines["unit_price"], errors="coerce")
        problems.append({"problem": "line_amount_from_qty_x_price", "rows": int(lines["amount"].notna().sum())})
    if lines is not None:
        _signed_returns(lines, problems)
        lines = tables["lines"] = _split_toppings(lines, tables.get("items"), st, problems)
    if lines is not None and "orders" in tables and {"order_id", "ordered_at"} <= set(lines) and "order_id" in tables["orders"] \
            and lines["order_id"].notna().any() and not lines["order_id"].isin(tables["orders"]["order_id"]).any():
        # not one sale line belongs to an order of that table (a repayment book read as a ticket ledger): the lines are the
        # sales, each with its own order; the other book stays an open table
        problems.append({"problem": "orders_unlinked_to_lines", "rows": len(tables["orders"]),
                         "files": sorted({str(f) for f in tables["orders"].get("source_file", pd.Series(dtype=object)).dropna()})})
        del tables["orders"]
    from_lines = lines is not None and {"order_id", "ordered_at"} <= set(lines) and (
        "orders" not in tables or "ordered_at" not in tables["orders"])  # dateless orders side table: take dates from the lines
    if from_lines or "orders" not in tables and lines is not None and "order_id" in lines:
        cols = [c for c in R.ORDER_LEVEL if c in lines]
        g = lines[lines["order_id"].notna()].groupby("order_id", sort=False)
        orders = g[cols + PROV].first().reset_index()
        if "orders" in tables:
            side = tables["orders"].drop_duplicates("order_id")
            extra = [c for c in R.ORDER_LEVEL if c in side and c not in orders]
            orders = orders.merge(side[["order_id"] + extra], on="order_id", how="left")
            st["orders_from_lines"] = len(orders)
    elif "orders" in tables:
        orders = tables["orders"]
    else:
        orders = None
    if orders is not None and orders["order_id"].duplicated().any():  # e.g. a table-assignment sheet next to the order sheet
        orders = orders.groupby("order_id", sort=False).first().reset_index()
    if orders is not None:
        orders = _walk_in(_status(orders.copy(), problems, lines), problems)
        if "vehicle" in orders:
            orders = _vehicles(orders, problems)
        if "staff" in orders and "staff_list" in tables:
            orders = _staff_names(orders, tables["staff_list"], problems)
        if lines is not None and "qty" in lines and any(NEG_QTY in R.norm(c["text"]) for c in readme["conventions"]):
            neg = set(lines.loc[lines["qty"] < 0, "order_id"].dropna())
            hit = orders["order_id"].isin(neg)
            st["returned_by_negative_qty"] = int(hit.sum())
            orders.loc[hit, "status"] = "returned"
        if "order_total" not in orders and "paid" in orders and (books or "debt_left" not in orders):
            orders["order_total"] = orders["paid"]  # what the customer pays for the whole order, no debt recorded: the order's total
        if books:
            try:
                phone.attach(tables, books, orders, problems)
            except (KeyError, ValueError, TypeError) as e:  # a side book read wrong must not lose the shop's sales
                problems.append({"problem": "side books not attached", "error": f"{type(e).__name__}: {e}"})
        tables["orders"] = orders
        if "order_extras" in tables:
            ex = tables["order_extras"]
            ex["ordered_at"] = ex["order_id"].map(orders.drop_duplicates("order_id").set_index("order_id")["ordered_at"]) if "ordered_at" in orders else pd.NaT
    if lines is not None and "qty" in lines and "qty_base" not in lines:
        tables["lines"] = _qty_base(lines, readme, tables.get("unit_conversions"), tables.get("items"), st)
        if st["qty_base_default_suspicious"]:
            problems.append({"problem": "qty_base unknown", "n": st["qty_base_default_suspicious"],
                             "why": "line unit is not the item's base unit and no factor is given"})

    st["checks"] = _checks(tables, st)
    raw_tables, opened = OS.build(tabs, prep_roles, readme) if open_schema else ({}, {})
    prof = _profile(tables, readme)
    if opened:
        prof["open_tables"] = OS.profile(raw_tables, opened, readme)
    return {"tables": tables, "readme": readme, "problems": problems, "stats": st, "biz_dir": path, "mask": mask,
            "unaccounted": unaccounted(problems), "raw": raw_tables, "open": opened, "hide_roles": list(hide_roles),
            "profile": prof}


UNACCOUNTED = {"unclassified table", "unmapped README description", "header not found"}


def unaccounted(problems) -> list[str]:
    """Things in the business files the normaliser did not understand or load. The executor may say "the shop does not record X"
    only when this is empty."""
    return [f"{p['problem']}: {p.get('file')}|{p.get('sheet')}|{p.get('column', '')}" for p in problems if p["problem"] in UNACCOUNTED]


def _profile(tables, readme, max_chars=3000):
    """Compact per-table/role profile for a prompt: dtype d, non-null nn, unique u, top-5 values (strings) or range rng (numbers/dates);
    plus the data date range. Shrinks (high-cardinality tops, then ranges, then tops to 3) until it fits `max_chars`."""
    prof = {}
    for k, t in tables.items():
        if k == "order_extras":  # a derived view of non-goods lines, not in the parser's prompt
            continue
        cols = {}
        for c in t.columns:
            if c.startswith("source_") or c not in R.ROLES:
                continue
            s = t[c].dropna()
            if not len(s):
                continue
            num = pd.api.types.is_numeric_dtype(s) or pd.api.types.is_datetime64_any_dtype(s)
            e = {"d": "date" if pd.api.types.is_datetime64_any_dtype(s) else "num" if num else "str", "nn": len(s)}
            if num:
                e["rng"] = [str(s.min())[:10], str(s.max())[:10]]
            else:
                e["u"] = int(s.nunique())
                e["top"] = [str(v)[:20] for v in s.astype(str).value_counts().index[:8 if e["u"] <= 8 else 5]]
            cols[c] = e
        prof[k] = {"n": len(t), "cols": cols}
    o = tables.get("orders")
    rng = [str(o["ordered_at"].min())[:10], str(o["ordered_at"].max())[:10]] if o is not None and "ordered_at" in o and o["ordered_at"].notna().any() else None
    out = {"date_range": rng, "data_end": str(readme.get("data_end")), "tables": prof}

    def size():
        return len(json.dumps(out, ensure_ascii=False, separators=(",", ":")))

    def each():
        return [e for t in prof.values() for e in t["cols"].values()]

    for e in each():
        if e.get("u", 0) > 0 and e["u"] == e["nn"]:  # key-like column: values add nothing
            e.pop("top", None)
    def enum(e):  # a short closed list (payment methods, channels, groups, statuses): the parser needs every value or reads a missing one as absent
        return 0 < e.get("u", 0) <= 8 and "top" in e

    for step in (lambda e: e.get("u", 0) > 30 and e.pop("top", None), lambda e: e["d"] == "num" and e.pop("rng", None),
                 lambda e: e.get("top") and not enum(e) and e.__setitem__("top", e["top"][:3]), lambda e: e.get("u", 0) > 8 and e.pop("top", None),
                 lambda e: e["d"] == "date" and e.pop("rng", None)):
        if size() <= max_chars:
            break
        for e in each():
            step(e)
    # still too long: thin every column down to its name and dtype before any column disappears from the prompt
    # (a dropped column reads to the parser as "the shop does not record it"); profiles that fit already stay byte-identical
    for keys in (("nn",), ("top",), ("u", "rng")):
        if size() <= max_chars:
            break
        for e in each():
            for k in keys:
                if not (k == "top" and enum(e)):
                    e.pop(k, None)
    while size() > max_chars * 2:  # last resort: drop the last column of the widest table
        w = max(prof.values(), key=lambda t: len(t["cols"]))
        w["cols"].pop(next(reversed(w["cols"])))
    return out


def _resolved(child, parent, pairs):
    """Share of `child` rows whose key is in `parent` (pairs = [(child col, parent col)] tried in order); None if n/a."""
    for cc, pc in pairs:
        if cc in child and pc in parent:
            keys = child[cc]
            pset = set(parent[pc].dropna())
            if cc == "item_name":
                pset = {_plain(str(x)) for x in pset}
                keys = keys.map(lambda v: None if _empty(v) else _plain(str(v)))
            return _check(_share(int(keys.isin(pset).sum()), len(child)), len(child))
    return None


def _checks(tables, st):
    c = {}
    dropped = st["non_data"] + st["dup_dropped"] + st["unclassified_rows"]
    raw = st["rows_raw_total"]
    # amended check (b), c-oracle pre-reg Deviation D1: only rows in no canonical table and no logged drop
    # category (rows of unclassified tables) count against 1%; rulebook-mandated drops are reported, not counted
    lost = st["unclassified_rows"]
    c["b_dropped"] = {"value": lost / raw if raw else 0.0, "n": raw, "pass": lost <= 0.01 * raw,
                      "logged_drop_share": dropped / raw if raw else 0.0,
                      "non_data": st["non_data"], "dup": st["dup_dropped"], "unclassified": st["unclassified_rows"]}
    c["b_accounted"] = {"value": sum(st["rows_kept"].values()) + dropped, "n": raw,
                        "pass": sum(st["rows_kept"].values()) + dropped == raw}
    bad = {k: 1 - (n - nf) / n for k, (n, nf) in st["parse"].items() if n and (n - nf) / n < MIN_RATE}
    rates = [(n - nf) / n for n, nf in st["parse"].values() if n]
    c["c_parse"] = {"value": min(rates, default=None), "n": len(rates), "pass": not bad, "failing": bad}
    o, ln, it = tables.get("orders"), tables.get("lines"), tables.get("items")
    d = {}
    if o is not None and ln is not None:
        d["lines.order_id in orders"] = _resolved(ln, o, [("order_id", "order_id")])
    if o is not None and "payments" in tables:
        d["payments.order_id in orders"] = _resolved(tables["payments"], o, [("order_id", "order_id")])
    if it is not None and ln is not None:
        d["lines.item in items"] = _resolved(ln, it, [("item_id", "item_id"), ("item_name", "item_name")])
    if "imports" in tables and "import_lines" in tables:
        d["import_lines.import_id in imports"] = _resolved(tables["import_lines"], tables["imports"], [("import_id", "import_id")])
    d = {k: v for k, v in d.items() if v}
    c["d_keys"] = {"value": min((v["value"] for v in d.values() if v["value"] is not None), default=None),
                   "pass": all(v["pass"] for v in d.values()), "detail": d}
    c["a_ran"] = {"value": True, "pass": True}
    return c


CAL_MIN, CAL_MAX = pd.Timestamp("2015-01-01"), pd.Timestamp("2030-12-31")  # plausible order-date calendar
HEALTH_EXAMPLES = 5
CATALOG_DUP, CATALOG_MIN_ROWS = 2, 20  # a catalogue (items, stock, customers) holds about one row per key
GUARD_TEXT = {"rows": "row check failed: qty x unit_price (- line discount) must equal amount on each line",
              "orders": "order check failed: the sum of line amounts per order must equal the order total"}


def has_dated_orders(tables) -> bool:
    o = tables.get("orders")
    return o is not None and "ordered_at" in o and bool(o["ordered_at"].notna().any())


def _src(df) -> list[list]:
    return sorted(([f, s] for f, s in df[["source_file", "source_sheet"]].drop_duplicates().itertuples(index=False)), key=str)


def _clip(rec: dict) -> dict:
    return {str(k): str(v)[:40] for k, v in rec.items() if v is not None and not pd.isna(v)}


def health(c: dict) -> list[dict]:
    """Critical failures of one canonical() result; [] = healthy. Each: {check, value, threshold, sources [[file, sheet]] when the
    failure is tied to tables (file/sheet also set when there is exactly one), examples (<= 5 short dicts) when meaningful}."""
    t, ch, out = c["tables"], c["stats"]["checks"], []

    def add(check, value, threshold, sources=None, examples=None, **extra):
        f = {"check": check, "value": value, "threshold": threshold, **extra}
        if sources:
            f["sources"] = sources
            if len(sources) == 1:
                f["file"], f["sheet"] = sources[0]
        if examples:
            f["examples"] = examples[:HEALTH_EXAMPLES]
        out.append(f)

    if not has_dated_orders(t):
        add("no_dated_orders", 0, ">= 1 order with a date")
    else:
        o, end = t["orders"], pd.Timestamp(c["readme"]["data_end"]) if c["readme"].get("data_end") else CAL_MAX
        d = o["ordered_at"]
        bad = o[d.notna() & ((d < CAL_MIN) | (d > min(CAL_MAX, end + pd.Timedelta(days=1))))]
        if len(bad) > 0.01 * d.notna().sum():
            ex = [_clip(r) for r in bad[["order_id", "ordered_at", "source_file", "source_sheet"]].head(HEALTH_EXAMPLES).to_dict("records")]
            add("dates_out_of_range", len(bad) / d.notna().sum(), f"<= 0.01 within {CAL_MIN.date()}..{min(CAL_MAX, end).date()}",
                _src(bad), ex)
    rej = [p for p in c["problems"] if p["problem"] == "llm_lines_rejected"]
    llm_cols = {}  # (file, sheet) -> {column: role} mapped by the LLM
    for p in c["problems"]:
        if p["problem"] == "llm_mapped":
            llm_cols.setdefault((p["file"], p["sheet"]), {})[p["column"]] = p["role"]
    dups = [p for p in c["problems"] if p["problem"] == "duplicate role" and (p["file"], p["sheet"]) in llm_cols]
    if rej or dups:
        rawb = load_business(c["biz_dir"])
        raw = {(r["file"], r["sheet"]): r for r in rawb["tables"]}
        uncl = {(p["file"], p["sheet"]): p for p in c["problems"] if p["problem"] == "unclassified table"}
        for p in rej:
            k = (p["file"], p["sheet"])
            add("llm_lines_rejected", p["match_share"], f">= {LLM_ROWS_MATCH if p['check'] == 'rows' else LLM_LINES_MATCH}", [[*k]],
                [_clip(r) for r in raw[k]["df"].head(HEALTH_EXAMPLES).to_dict("records")],
                guard=GUARD_TEXT[p["check"]], roles=uncl.get(k, {}).get("roles"))
        seen = set()
        for p in dups:
            k, role = (p["file"], p["sheet"]), p["role"]
            if (k, role) in seen:
                continue
            seen.add((k, role))
            t_raw = raw[k]
            cols = [p["column"]] + [col for col, r in llm_cols[k].items() if r == role and col != p["column"]]
            if not c["mask"]:  # the deterministic column that already holds the role
                det, _ = resolve_columns(list(t_raw["df"].columns), _desc_map(rawb["readme"], k[0], k[1]), R.conv_pairs(rawb["readme"]["conventions"]))
                cols += [col for col, r in det.items() if r == role and col not in cols]
            vals = {col: [str(v)[:40] for v in t_raw["df"][col].dropna().head(HEALTH_EXAMPLES)] for col in cols if col in t_raw["df"]}
            add("duplicate_role", len(cols), "<= 1 column per role", [[*k]], role=role, columns=vals)
    if not ch["b_dropped"]["pass"]:
        un = [[p["file"], p["sheet"]] for p in c["problems"] if p["problem"] == "unclassified table"]
        add("b_dropped", ch["b_dropped"]["value"], "<= 0.01", un, unclassified_tables=un)
    if not ch["c_parse"]["pass"]:
        pe = {(p["kind"], p["column"]): p for p in c["problems"] if p["problem"] == "parse failure"}
        for col, bad_share in ch["c_parse"]["failing"].items():
            kind, name = col.split(".", 1)
            add("c_parse", 1 - bad_share, f">= {MIN_RATE}", _src(t[kind]) if kind in t else None,
                [{"column": name, "text": str(x)[:40]} for x in pe.get((kind, name), {}).get("examples", [])], column=col)
    if not ch["d_keys"]["pass"]:
        det = {k: v["value"] for k, v in ch["d_keys"]["detail"].items() if not v["pass"]}
        add("d_keys", ch["d_keys"]["value"], f">= {MIN_RATE}", failing=det)
    for kind, key in (("items", "item_id"), ("inventory", "item_id"), ("customers", "customer_id")):
        df = t.get(kind)
        if df is not None and key in df and len(df) >= CATALOG_MIN_ROWS and len(df) > CATALOG_DUP * df[key].nunique():
            add("catalog_not_unique", len(df) / max(df[key].nunique(), 1), f"<= {CATALOG_DUP} rows per {key}", _src(df), key=key)
    ln, o = t.get("lines"), t.get("orders")
    if ln is not None and o is not None and "amount" in ln and "status" in o:
        live = ln[~ln["order_id"].map(o.drop_duplicates("order_id").set_index("order_id")["status"]).eq("cancelled")]
        if live["amount"].sum() <= 0:
            add("revenue_not_positive", float(live["amount"].sum()), "> 0")
    return out
