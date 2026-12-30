"""Deterministic executor of the query spec (docs/research/c_dsl.md) over `canonical(biz)` tables, rulebook §1-§10.

`execute(spec, canon, as_of, calendar=None) -> {"type", "answer"}` or raises ExecError (caller abstains).
Unanswerable (rulebook §7) is returned as {"type": "unanswerable"}.
"""
import datetime as dt
import itertools
import math
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pandas as pd

from datamate.exec import period as P
from datamate.exec.spec import RULE_MEASURES, validate
from datamate.norm import open_schema as OS
from datamate.norm.canon import _plain, staff_namer
from datamate.score import normalize_text

MONEY = {"expiring_value", "revenue", "avg_order_value", "gross_profit", "net_profit", "unit_price", "import_total", "avg_import_price",
         "debt_left", "debt_added", "debt_collected", "stock_value", "cash_in", "tradein_total", "customer_pays", "instalments_due", "instalments_left", "instalments_overdue", "voucher_total", "points_total", "ship_total", "commission"}
COUNTED = ("completed", "shipping")
MORNING, AFTERNOON = (6, 14), (14, 22)
LINE_FIELDS = {"item", "item_group", "size", "rx", "ingredient", "brand", "model_line"}
GB = re.compile(r"\s*\b\d+\s*GB\b.*$", re.IGNORECASE)  # rulebook Cửa hàng điện thoại: model line = the name before the …GB part
NAMED_FIELDS = {"item", "item_group", "customer", "customer_group", "staff", "supplier"}
ZERO_CHECKED = {"revenue", "qty", "order_count", "gross_profit", "active_days"}
MARKET = re.compile(r"\bsan\b|tmdt|thuong mai dien tu|shopee|lazada|tiktok|tiki|sendo")



def _model_line(name) -> str:
    return GB.sub("", str(name)).strip()


def _brand_of(name) -> str:
    w = str(name).split()[0]
    return "Apple" if w.lower() == "iphone" else w


def _truthy(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool) and not pd.isna(v):
        return v == 1  # sqlite/xlsx flags load as 1.0; normalize_text("1.0") is "1 0"
    return None if pd.isna(v) else normalize_text(str(v)) in {"true", "1", "x", "co", "có", "yes", "y"}


def _bool(v) -> bool:
    """Filter value as a boolean; the parser sometimes emits "False"/"true" strings (bool("False") is True)."""
    if isinstance(v, str):
        t = v.strip().lower()
        if t not in {"true", "false"}:
            raise ExecError(f"bad boolean filter value {v!r}")
        return t == "true"
    return bool(v)


def _ingr(v) -> str:
    """Ingredient key: normalize_text of each ' + '-joined part, order kept (a combination differs from its parts)."""
    return " + ".join(normalize_text(x) for x in str(v).split("+") if x.strip())

def _sizekey(v) -> str:
    """Catalogue size / number cell as a key: 'Size XL', 'size xl' and 'XL' are one size, 'Số 1' and '1' are one number."""
    return re.sub(r"^(size|so)\s+", "", _plain(str(v)))


class ExecError(Exception):
    pass


class Unanswerable(ExecError):
    pass


def round_half_up(x, nd=0):
    q = Decimal(1).scaleb(-nd)
    return Decimal(repr(round(float(x), 9))).quantize(q, rounding=ROUND_HALF_UP)


def _num(x, nd):
    r = round_half_up(x, nd)
    return int(r) if nd == 0 else float(r)


PHONE_TAIL = re.compile(r"\s*(?:[-–]\s*[\d\s.+]{6,}|\(?\+?\d[\d\s.\-]{7,}\d\)?)\s*$")


def _cn(v):
    """Customer name without a trailing phone, however written: 'An - 0901 234 567', 'An 0901234567', 'An (0901234567)' (rulebook §9 accepts either)."""
    return PHONE_TAIL.sub("", str(v)).strip()


def _shown(v):
    """Name to answer with: a spelling as written in the file. A phone written with the name is kept: the rulebook accepts it, and
    the bare name may be another customer (Xác định khách: names differing in numbers are two customers)."""
    return str(v).strip() if PHONE_TAIL.search(str(v)) else _cn(v)


def _ckey(v):
    """Shop without customer codes: names differing only in spelling are one customer, names differing in letters or numbers are two (Xác định khách)."""
    tail = PHONE_TAIL.search(str(v))
    return f"{_plain(_cn(v))} {re.sub(r'[^0-9]', '', tail[0])}" if tail else _plain(_cn(v))


def _mode(s: pd.Series):
    s = s.dropna()
    return s.value_counts().index[0] if len(s) else None


def _pm(v) -> str | None:
    """Payment method class of a raw value."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    t = _plain(str(v))
    for k, pat in (("cod", r"\bcod\b|thu ho|giao hang thu"), ("debt", r"\bno\b|debt|ghi no|cong no"), ("cash", r"tien mat|cash"),
                   ("transfer", r"chuyen khoan|transfer|ck\b|ngan hang|banking"), ("ewallet", r"\bvi\b|ewallet|momo|zalopay|vnpay")):
        if re.search(pat, t):
            return k
    return t


def _chc(v) -> str | None:
    """Sales channel class of a raw value or a question phrase: exports code it (store/phone/zalo_oa), owners say "tại quầy"."""
    t = _plain(str(v))
    for k, pat in (("market", MARKET.pattern), ("zalo", r"zalo"),
                   ("phone", r"phone|dien thoai|\bgoi\b|hotline"),
                   ("store", r"store|quay|tai tiem|tai cua hang|tai shop|truc tiep|offline|walk.?in")):
        if re.search(pat, t):
            return k
    return None

class Ctx:
    def __init__(self, canon, as_of, calendar=None):
        self.T = canon["tables"]
        self.biz = Path(canon["biz_dir"]).name if canon.get("biz_dir") else None
        self.as_of = P._date(as_of)
        self.asof_ts = pd.Timestamp(self.as_of)
        if calendar is None and canon.get("biz_dir"):
            cp = Path(canon["biz_dir"]).parents[1] / "calendar.csv"
            calendar = cp if cp.exists() else None
        self.cal = P.load_calendar(str(calendar)) if isinstance(calendar, (str, Path)) else calendar
        self.data_end = pd.Timestamp(canon["readme"]["data_end"]) if canon["readme"].get("data_end") else None
        self.unaccounted = canon.get("unaccounted") or []
        self.raw, self.open = canon.get("raw") or {}, canon.get("open") or {}
        self.problems = canon.get("problems") or []
        sl = canon["tables"].get("staff_list")
        self.staff_by_id = {normalize_text(str(i)): n for i, n in zip(sl["staff_id"], sl["staff"], strict=True) if pd.notna(i) and pd.notna(n)} \
            if sl is not None and {"staff_id", "staff"} <= set(sl) else {}
        self.namer = staff_namer(sl)  # a call name in an open table ("A.Đức") -> the staff list's full name
        # a shop whose orders cannot make the sales view still answers from its open tables (raw); every measure that reads the
        # sales view raises the reason (__getattr__)
        self.sales_error, before = None, set(self.__dict__)
        try:
            if "orders" not in self.T or "ordered_at" not in self.T["orders"]:
                raise ExecError("no orders with dates")
            self._build_sales()
            O = self.T["orders"]
            if "status_label" in O:  # a label that names no status: orders of several kinds (sale / buy-back, spa / vaccination)
                share = O["status_label"].dropna().map(lambda v: _plain(str(v))).value_counts(normalize=True)
                kinds = [k for k, v in share.items() if v >= 0.05]
                channel = re.compile(r"\b(le|si|online|offline|quay|tai cua hang|giao hang|ship|app|zalo|facebook|web|grab|shopee)\b")
                if len(kinds) >= 2 and not all(channel.search(k) for k in kinds):
                    raise ExecError(f"orders of several kinds {sorted(share.index[:4])}: a sales measure mixes them; read the table with raw")
        except ExecError as e:
            for k in set(self.__dict__) - before:
                del self.__dict__[k]
            self.sales_error = str(e)

    def __getattr__(self, name):
        err = self.__dict__.get("sales_error")
        if err and not name.startswith("__"):
            raise ExecError(err)
        raise AttributeError(name)

    def no_data(self, msg):
        """'The shop does not record X' is a claim of absence: Unanswerable only if every table, column description and file was accounted for."""
        if not self.unaccounted:
            raise Unanswerable(msg)
        raise ExecError(f"{msg}, but {len(self.unaccounted)} table(s)/column(s)/file(s) are not understood: {self.unaccounted[:3]}")

    # ---- sales view -------------------------------------------------------------------------------------------------
    def _build_sales(self):
        T = self.T
        O = T["orders"].copy()
        O["d"] = O["ordered_at"].dt.normalize()
        self.has_cust = "walk_in" in O and O["walk_in"].notna().any()
        O["walk_in"] = O["walk_in"].fillna(False).astype(bool) if "walk_in" in O else False
        if "customer_id" in O and O["customer_id"].notna().any():
            self.coded = True
            O["ckey"] = O["customer_id"].where(~O["walk_in"])
        else:
            self.coded = False
            O["ckey"] = O["customer_name"].map(lambda v: _ckey(v) if pd.notna(v) else None).where(~O["walk_in"]) if "customer_name" in O else None
            if "book_phone" in O and "customer_name" in O:  # name without a phone on the sale, phone in the debt/instalment book
                bare = O["customer_name"].map(lambda v: pd.notna(v) and not PHONE_TAIL.search(str(v))) & O["book_phone"].notna() & ~O["walk_in"]
                O.loc[bare, "ckey"] = [f"{_plain(_cn(n))} {p}" for n, p in zip(O.loc[bare, "customer_name"], O.loc[bare, "book_phone"], strict=True)]
        self.cust_name = {}
        cu = T.get("customers")
        if self.coded:
            if cu is not None and "customer_name" in cu and "customer_id" in cu:
                self.cust_name = {k: _cn(v) for k, v in cu.drop_duplicates("customer_id").set_index("customer_id")["customer_name"].items()}
            for k, g in O[O.ckey.notna()].groupby("ckey")["customer_name"] if "customer_name" in O else []:
                self.cust_name.setdefault(k, _cn(_mode(g)))
            if "customer_group" not in O and cu is not None and "customer_group" in cu and "customer_id" in cu:
                O["customer_group"] = O["customer_id"].map(cu.drop_duplicates("customer_id").set_index("customer_id")["customer_group"])
            if "customer_group" not in O and cu is not None and "customer_id" in cu:
                # no group column: the customer columns the role mapper called customer_type (lẻ / thân thiết / sỉ may sit there)
                # can still answer a filter whose value is written in one of them (_one, customer_group)
                typed = {p["column"] for p in self.problems if p.get("problem") == "llm_mapped" and p.get("role") == "customer_type"}
                cu1 = cu.drop_duplicates("customer_id").set_index("customer_id")
                for col in sorted(typed & set(cu1.columns)):
                    O["cg::" + col] = O["customer_id"].map(cu1[col])
        elif "customer_name" in O:
            for k, g in O[O.ckey.notna()].groupby("ckey")["customer_name"]:
                # prefer a spelling from the file that carries the phone when the customer's orders have one
                withp = g[g.map(lambda v: bool(PHONE_TAIL.search(str(v))))]
                self.cust_name[k] = _shown(_mode(withp)) if len(withp) else _shown(_mode(g))
        for col in [c for c in O.columns if c == "customer_group" or str(c).startswith("cg::")]:
            O[col] = O[col].where(~O["walk_in"])
        if "payment_method" in O:
            O["pmc"] = O["payment_method"].map(_pm)
        if "debt_terms" in T and "due_date" in T["debt_terms"]:
            dt_sub = T["debt_terms"][["order_id", "due_date"]].dropna(subset=["order_id"]).drop_duplicates("order_id")
            O = O.merge(dt_sub, on="order_id", how="left")
        if "deliveries" in T and "delivery_batch" in T["deliveries"] and "delivery_date" in T["deliveries"]:
            deliv = T["deliveries"]
            deliv_valid = deliv[deliv["delivery_date"].notna() & (deliv["delivery_date"].dt.normalize() <= self.asof_ts)]
            nbatches = deliv_valid.groupby("order_id")["delivery_batch"].nunique().rename("delivery_batches")
            O = O.merge(nbatches, on="order_id", how="left")
            O["delivery_batches"] = O["delivery_batches"].fillna(0).astype(int)
        if "debt_terms" in T:
            debt_ids = set(T["debt_terms"]["order_id"].dropna())
            O["has_debt"] = O["order_id"].isin(debt_ids) | (O.get("pmc") == "debt")
        elif "pmc" in O:
            O["has_debt"] = O["pmc"] == "debt"
        else:
            O["has_debt"] = False
        if O["order_id"].duplicated().any():
            raise ExecError("duplicate order ids in orders")
        L = T.get("lines")
        self.no_items = L is None
        if L is None:  # invoice-only shop: the order's goods total (tiền hàng) is its revenue (§1)
            if "order_gross" not in O and "order_total" in O and not O.columns.intersection(["order_discount", "ship_fee", "debt_left"]).size:
                O["order_gross"] = O["order_total"]  # a ticket book with one total and nothing taken off or added: the total is the sale
            if "order_gross" not in O:
                raise ExecError("no sale lines and no order goods total")
            L = O[["order_id"]].assign(amount=O["order_gross"].values, item_name=None, qty=float("nan"), qty_base=float("nan"))
        L = L.copy()
        drop = [c for c in L if c in O and c != "order_id" and c not in {"delivery_date", "delivery_batch"}]
        L = L.drop(columns=drop).merge(O.drop(columns=[c for c in O if c.startswith("source_")]), on="order_id", how="left", suffixes=("", "_o"),
                                       indicator="_o_found")
        # an order whose recorded status is blank or no rule names it keeps an empty status (canon); only status-filtered
        # measures refuse it (unknown_status)
        if L.pop("_o_found").eq("left_only").any():
            raise ExecError("sale lines whose order is missing")
        # items
        it = T.get("items")
        inv = T.get("inventory")
        cat = [t for t in (it, inv, T.get("unit_conversions")) if t is not None]
        has_id = "item_id" in L and L["item_id"].notna().any()
        self.item_coded = has_id
        names = {}
        if has_id:
            L["ik"] = L["item_id"]
            for t in cat:
                if "item_id" in t and "item_name" in t:
                    for i, n in t.dropna(subset=["item_id", "item_name"]).drop_duplicates("item_id").set_index("item_id")["item_name"].items():
                        names.setdefault(i, n)
            if "item_name" in L:
                for i, n in L.dropna(subset=["item_name"]).groupby("ik")["item_name"].agg(_mode).items():
                    names.setdefault(i, n)
        elif "item_name" in L:
            L["ik"] = L["item_name"].map(lambda v: _plain(str(v)) if pd.notna(v) else None)
            for k, g in L.dropna(subset=["item_name"]).groupby("ik")["item_name"]:
                names[k] = _mode(g)
        else:
            raise ExecError("lines have neither item code nor item name")
        if not has_id:  # catalogue names of items never sold must resolve too
            for t in cat:
                for n in t["item_name"].dropna().unique() if "item_name" in t else []:
                    names.setdefault(_plain(str(n)), n)
        elif not names and "item_name" not in L and not any("item_name" in t for t in cat):
            # no item name anywhere: the key is the name ("Gas 12kg" keys the catalogue loai_binh.csv)
            for t in [L, *cat]:
                for i in t["item_id"].dropna().unique() if "item_id" in t else []:
                    if re.search(r"[^\W\d_]", str(i)):
                        names.setdefault(i, str(i))
        self.item_name = names
        if "item_name" not in L:
            L["item_name"] = L["ik"].map(names)
        self.item_alias = {}  # normalised alias -> {ik}
        self.item_alias_plain = {}
        for ik, n in names.items():
            for a in {str(ik), n} - {x for x in (n,) if pd.isna(x)}:
                self.item_alias.setdefault(normalize_text(a), set()).add(ik)
                self.item_alias_plain.setdefault(_plain(a), set()).add(ik)
        for n in (L["item_name"].dropna().unique() if "item_name" in L else []):
            k = L.loc[L["item_name"] == n, "ik"].iloc[0]
            self.item_alias.setdefault(normalize_text(n), set()).add(k)
            self.item_alias_plain.setdefault(_plain(n), set()).add(k)
        for t in cat:  # "other names in use" column of the catalogue
            if "alias_names" in t and ("item_id" in t if has_id else "item_name" in t):
                for k, al in zip(t["item_id"] if has_id else t["item_name"].map(lambda v: _plain(str(v))), t["alias_names"], strict=True):
                    for a in str(al).split(",") if pd.notna(al) and k in names else []:
                        self.item_alias.setdefault(normalize_text(a), set()).add(k)
                        self.item_alias_plain.setdefault(_plain(a), set()).add(k)
        self.item_attr = self._item_attrs(L, cat, has_id)
        if {"qty", "qty_base", "unit"} <= set(L):  # some sheets carry no converted quantity
            miss = L["qty_base"].isna() & L["qty"].notna()
            if miss.any():
                L.loc[miss, "qty_base"] = [q * _factor(self, k, u, False) for q, k, u in zip(L.loc[miss, "qty"], L.loc[miss, "ik"], L.loc[miss, "unit"])]
        L["service"] = L["item_name"].map(lambda v: "phi phuc vu" in _plain(str(v)))
        for c in ("group", "base_unit", "rx", "ingredient", "size", "brand"):
            L["i_" + c] = L["ik"].map(self.item_attr.get(c, {}))
        if "base_unit" in L:  # a line-level unit column is often the sale unit (hộp vs cái); the catalog wins
            L["i_base_unit"] = L["i_base_unit"].fillna(L["base_unit"])
        L["i_model_line"] = None
        if "imei" in L and L["imei"].notna().any():  # phone shop: device lines carry an IMEI; model line and brand come from the name (rulebook)
            dev = L["imei"].notna() & L["item_name"].notna()
            L.loc[dev, "i_model_line"] = L.loc[dev, "item_name"].map(_model_line)
            if not self.item_attr["brand"]:
                L["i_brand"] = None
                L.loc[dev, "i_brand"] = L.loc[dev, "item_name"].map(_brand_of)
        self.O, self.L = O, L
        # orders whose recorded status is blank or no rule names it (canon leaves status empty): the train rulebook defines four
        # statuses, so counting or dropping them would guess; a measure that filters by status over such orders raises instead
        self.unknown_status = set(O.loc[O["status"].isna(), "order_id"])
        self.rev_order = L.groupby("order_id")["amount"].sum() if "amount" in L else None
        O["rev"] = O["order_id"].map(self.rev_order) if self.rev_order is not None else None
        # hour of order
        h = O["ordered_at"].dt.hour
        if (h > 0).any():
            O["hour"] = h
        else:
            for c in O.columns:  # a creation-time column that carries the time of day of the same date
                if c != "ordered_at" and pd.api.types.is_datetime64_any_dtype(O[c]) and (O[c].dt.hour > 0).mean() > 0.5 \
                        and (O[c].dt.normalize() == O["d"]).mean() > 0.95:
                    O["hour"] = O[c].dt.hour
                    break
        if "hour" in O:
            L["hour"] = L["order_id"].map(O.set_index("order_id")["hour"])
        # data span
        self.dmin = O["d"].min()
        self.dend = max(x for x in (self.data_end, O["d"].max()) if x is not None) if True else None
        self.no_dates = bool(O["d"].isna().all())  # no order date parsed: a period or "up to today" cannot be applied

    def _dated(self):
        if self.no_dates:
            raise ExecError("the orders record no date")

    def _item_attrs(self, L, cat, has_id):
        out = {"group": {}, "base_unit": {}, "cost": {}, "rx": {}, "ingredient": {}, "size": {}, "brand": {}}
        id2name = {}  # name-keyed lines: catalog rows with a code only (e.g. a drug list) join via another catalog's code -> name
        for t in cat:
            if "item_id" in t and "item_name" in t:
                for i, n in t.dropna(subset=["item_id", "item_name"])[["item_id", "item_name"]].itertuples(index=False):
                    id2name.setdefault(i, _plain(str(n)))
        for t in cat:
            if has_id and "item_id" in t:
                keys = t["item_id"]
            elif "item_name" in t or "item_id" in t:
                nm = t["item_name"] if "item_name" in t else pd.Series(None, index=t.index, dtype=object)
                ids = t["item_id"] if "item_id" in t else pd.Series(None, index=t.index, dtype=object)
                keys = [_plain(str(n)) if pd.notna(n) else id2name.get(i) for n, i in zip(nm, ids)]
            else:
                continue
            for src, dst in (("item_group", "group"), ("base_unit", "base_unit"), ("cost", "cost"), ("rx", "rx"), ("ingredient", "ingredient"), ("size", "size"), ("brand", "brand")):
                if src in t:
                    for k, v in zip(keys, t[src]):
                        if k is not None and pd.notna(v) and pd.notna(k):
                            out[dst].setdefault(k, v)
        # shops without a catalog: the base unit is the unit of lines sold without conversion
        free = L[(L["qty"] == L["qty_base"]) & L["unit"].notna()] if {"qty", "qty_base", "unit"} <= set(L) else L.iloc[:0]
        if len(free):
            for k, u in free.groupby("ik")["unit"].agg(_mode).items():
                out["base_unit"].setdefault(k, u)
        return out

    # ---- name matching ----------------------------------------------------------------------------------------------
    @staticmethod
    def _match(value, values, what):
        """Raw data values matching `value`: exact after normalize_text, else the single accent-insensitive spelling, else error."""
        u = pd.Series(list(values)).dropna().astype(str).unique()
        n = normalize_text(str(value))
        hit = [x for x in u if normalize_text(x) == n]
        if not hit:
            p = _plain(str(value))
            hit = [x for x in u if _plain(x) == p]
            if len({normalize_text(x) for x in hit}) > 1 and False:
                hit = []
        if not hit:
            raise ExecError(f"{what} {value!r} not found in data")
        return set(hit)

    @classmethod
    def _match_words(cls, value, values, what):
        """_match, else the one data value whose words all appear in a row in `value` ("khách thân thiết" -> "thân thiết")."""
        try:
            return cls._match(value, values, what)
        except ExecError:
            q = f" {' '.join(_plain(str(value)).split())} "
            hit = {x for x in pd.Series(list(values)).dropna().astype(str).unique() if _plain(x).split() and f" {' '.join(_plain(x).split())} " in q}
            if len({_plain(x) for x in hit}) != 1:
                raise
            return hit

    @classmethod
    def _channel(cls, value, values):
        """_match_words, else the data values of the channel class the value names ("tại quầy" -> store)."""
        try:
            return cls._match_words(value, values, "channel")
        except ExecError:
            k = _chc(value)
            hit = {x for x in pd.Series(list(values)).dropna().astype(str).unique() if k and _chc(x) == k}
            if not hit:
                raise
            return hit

    def _items(self, value):
        s = self.item_alias.get(normalize_text(str(value)))
        if s is None:
            s = self.item_alias_plain.get(_plain(str(value)))
        if not s:
            raise ExecError(f"item {value!r} not found in data")
        return s

    def _custs(self, value):
        raw, value = value, _cn(value)
        n, p = normalize_text(value), _plain(value)
        if not self.coded:
            if _ckey(raw) in self.cust_name:
                return {_ckey(raw)}
            digits = re.sub(r"[^0-9]", "", str(raw))
            ks = {k for k, v in self.cust_name.items() if _plain(_cn(v)) == p} if p else {k for k in self.cust_name if digits and k.endswith(" " + digits)}
            if not ks:
                raise ExecError(f"customer {raw!r} not found in data")
            if len(ks) > 1:
                raise ExecError(f"customer name {raw!r} is ambiguous ({len(ks)} phones)")
            return ks
        if str(value) in self.cust_name or normalize_text(str(value)) in {normalize_text(k) for k in self.cust_name}:
            return {k for k in self.cust_name if normalize_text(k) == n}
        ks = ({k for k, v in self.cust_name.items() if _ckey(v) == _ckey(raw)} if PHONE_TAIL.search(str(raw)) else set()) \
            or {k for k, v in self.cust_name.items() if normalize_text(_cn(v)) == n} or {k for k, v in self.cust_name.items() if _plain(_cn(v)) == p}
        if not ks:
            raise ExecError(f"customer {value!r} not found in data")
        if len(ks) > 1:
            raise ExecError(f"customer name {value!r} is ambiguous ({len(ks)} codes)")
        return ks

    # ---- filters ----------------------------------------------------------------------------------------------------
    def mask(self, df, where, line_level: bool):
        m = pd.Series(True, index=df.index)
        for w in where or []:
            f, op, v = w["field"], w.get("op", "eq"), w["value"]
            vals = v if op == "in" else [v]
            if f in LINE_FIELDS and not line_level:
                continue
            if f == "debt_age":
                raise ExecError("where debt_age only applies to debt_left / debt_age")
            m &= self._one(df, f, op, vals)
        return m

    def _col(self, df, c):
        if c not in df:
            raise ExecError(f"data has no {c}")
        return df[c]

    def _one(self, df, f, op, vals):
        if f in LINE_FIELDS and self.no_items:
            self.no_data("shop does not record order lines")
        if f in {"customer", "customer_group", "walk_in"} and not self.has_cust:
            self.no_data("shop does not record customers")
        if f == "item":
            ks = set().union(*[self._items(x) for x in vals])
            return df["ik"].isin(ks)
        if f == "customer":
            ks = set().union(*[self._custs(x) for x in vals])
            return df["ckey"].isin(ks)
        if f == "rx":  # rulebook Nhà thuốc: rx = marked kê đơn in the drug list; every other item is not rx
            if not self.item_attr["rx"]:
                raise ExecError("data has no prescription flag")
            return self._col(df, "i_rx").map(_truthy).fillna(False) == _bool(vals[0])
        if f == "ingredient":  # exact ingredient string; a combination is its own class (Nhà thuốc)
            col = self._col(df, "i_ingredient")
            ok = {_ingr(x) for x in vals}
            if not ok & set(col.dropna().map(_ingr)):
                raise ExecError(f"no item with ingredient {vals}")
            return col.map(lambda v: pd.notna(v) and _ingr(v) in ok)
        if f == "item_group":
            if not any(isinstance(t, pd.DataFrame) and "item_group" in t and t["item_group"].notna().any() for t in self.T.values()):
                # rulebook: groups come from the group column; what the files do not record is not derived from other columns
                self.no_data("shop records no item group")
            if "i_group" in df:
                try:
                    col = df["i_group"]
                    ok = set().union(*[self._match(x, col.dropna().unique(), "item group") for x in vals])
                    return col.isin(ok)
                except ExecError:
                    pass
            pats = [re.compile(r"(?<!\w)" + re.escape(_plain(x)) + r"(?!\w)", re.IGNORECASE) for x in vals]
            name_col = df["i_name"] if "i_name" in df else (df["item_name"] if "item_name" in df else None)
            if name_col is not None:
                matched = name_col.map(lambda v: pd.notna(v) and any(p.search(_plain(str(v))) for p in pats))
                if matched.any():
                    return matched
            col = self._col(df, "i_group")
            ok = set().union(*[self._match(x, col.dropna().unique(), "item group") for x in vals])
            return col.isin(ok)
        if f == "customer_group" and f not in df:
            alts = [c for c in df.columns if str(c).startswith("cg::")]
            hits = {}
            for c in alts:
                try:
                    hits[c] = set().union(*[self._match_words(x, df[c].dropna().unique(), f) for x in vals])
                except ExecError:
                    pass
            if len(hits) == 1:
                (c, ok), = hits.items()
                return df[c].isin(ok)
        if f in {"customer_group", "channel", "staff", "table", "area"}:
            col = self._col(df, f)
            if f == "staff":  # a staff code in the question resolves to the staff's name (orders carry names)
                vals = [self.staff_by_id.get(normalize_text(str(x)), x) for x in vals]
            ok = set().union(*[self._channel(x, col.dropna().unique()) if f == "channel" else self._match(x, col.dropna().unique(), f) for x in vals])
            return col.isin(ok)
        if f == "payment_method":
            col = self._col(df, "pmc")
            ok = {_pm(x) for x in vals}
            if not ok & set(col.dropna().unique()):
                ok = {_pm(r) for x in vals for r in self._match(x, df["payment_method"].dropna().unique(), "payment method")}
            return col.isin(ok)
        if f == "walk_in":
            return df["walk_in"].astype(bool) == _bool(vals[0])
        if f == "status":
            return df["status"].isin(vals)
        if f == "shift":
            h = self._col(df, "hour")
            return pd.concat([h.between(*{"morning": (6, 13), "afternoon": (14, 21)}[x]) for x in vals], axis=1).any(axis=1)
        if f == "branch":  # a branch code or name as the orders record it ("chi nhánh CN1" -> CN1)
            col = self._col(df, "branch_id")
            ok = set().union(*[self._match_words(x, col.dropna().unique(), "branch") for x in vals])
            return col.isin(ok)
        if f == "weekday":  # calendar.csv convention: 1 = Monday .. 7 = Sunday
            return (df["d"].dt.day_of_week + 1).isin([int(x) for x in vals])
        if f == "warranty":  # repair ticket: note bảo hành and no money (README Sửa xe)
            return self._col(df, "warranty").astype(bool) == _bool(vals[0])
        if f in {"model", "plate"}:
            col = self._col(df, f)
            return col.isin(set().union(*[self._match(x, col.dropna().unique(), f) for x in vals]))
        if f == "job":  # a warranty ticket is not a visit that does the job (rulebook Sửa xe)
            jb = self._jobs()
            try:
                keys = [jb.key(x) for x in vals]
            except ValueError as e:
                raise ExecError(str(e)) from e
            return ~self._col(df, "warranty").astype(bool) & self._col(df, "job").map(lambda cell: any(jb.has(cell, k) for k in keys))
        if f == "tradein":
            return (self._col(df, "tradein").fillna(0) > 0) == _bool(vals[0])
        if f == "model_line":
            col = self._col(df, "i_model_line")
            return col.isin(set().union(*[self._match(x, col.dropna().unique(), "model line") for x in vals]))
        if f == "brand":
            col = self._col(df, "i_brand")
            return col.isin(set().union(*[self._match(x, col.dropna().unique(), "brand") for x in vals]))
        if f == "size" and self.item_attr["size"]:  # catalogue column Số / Size (Mẹ và bé); a blank cell is no size, whatever the name says
            col = self._col(df, "i_size")
            ok = {_sizekey(x) for x in vals}
            if not ok & set(col.dropna().map(_sizekey)):
                raise ExecError(f"no item with size {vals}")
            return col.map(lambda v: pd.notna(v) and _sizekey(v) in ok)
        if f == "size":
            nm = self._col(df, "item_name").astype(str).str.strip().str.lower()
            return pd.concat([nm.str.endswith(f"({str(x).lower()})") for x in vals], axis=1).any(axis=1)
        if f == "weekday":  # calendar.csv convention: 1 = Monday .. 7 = Sunday
            return (df["d"].dt.day_of_week + 1).isin([int(x) for x in vals])
        if f == "order_revenue":
            rev = df["order_id"].map(self.rev_order)
            x = float(vals[0])
            return {"eq": rev == x, "gt": rev > x, "gte": rev >= x, "lt": rev < x, "lte": rev <= x}[op]
        if f == "has_debt":
            val = _bool(vals[0])
            col = df["has_debt"] if "has_debt" in df else (df["pmc"] == "debt" if "pmc" in df else pd.Series(False, index=df.index))
            return col == val
        if f == "due_date":
            if "due_date" not in df:
                raise ExecError("data has no due_date in debt terms")
            target = vals[0]
            if isinstance(target, str) and re.fullmatch(r"\d{4}-\d{2}", target):
                s = pd.Timestamp(f"{target}-01")
                e = s + pd.offsets.MonthEnd(1)
                return (df["due_date"] >= s) & (df["due_date"] <= e)
            dt_val = self.asof_ts if target == "today" else pd.Timestamp(P._date(target))
            d_col = df["due_date"]
            return {"eq": d_col == dt_val, "gt": d_col > dt_val, "gte": d_col >= dt_val, "lt": d_col < dt_val, "lte": d_col <= dt_val}[op]
        if f == "delivery_batches":
            if "delivery_batches" not in df:
                raise ExecError("data has no delivery batches")
            batches = df["delivery_batches"].fillna(0).astype(int)
            x = int(vals[0])
            return {"eq": batches == x, "gt": batches > x, "gte": batches >= x, "lt": batches < x, "lte": batches <= x}[op]
        raise ExecError(f"filter {f} unsupported")

    def _jobs(self):
        from datamate.exec.jobs import Jobs
        if "warranty" not in self.O or "job" not in self.O:
            raise ExecError("data has no repair jobs")
        if getattr(self, "_job_index", None) is None:
            self._job_index = Jobs(self.O.loc[~self.O["warranty"].astype(bool), "job"])
        return self._job_index

    # ---- keys for grouping ------------------------------------------------------------------------------------------
    def key(self, df, by):
        if by in {"item", "item_group"} and self.no_items:
            self.no_data("shop does not record order lines")
        if by == "day":
            return df["d"].dt.strftime("%Y-%m-%d")
        if by == "month":
            return df["d"].dt.strftime("%Y-%m")
        if by == "week":
            return (df["d"] - pd.to_timedelta(df["d"].dt.weekday, unit="D")).dt.strftime("%Y-%m-%d")
        if by == "item":
            return df["ik"].where(~df["service"]) if "service" in df else df["ik"]
        if by == "item_group":
            return self._col(df, "i_group").where(~df["service"]) if "service" in df else self._col(df, "i_group")
        if by in {"customer", "customer_group"} and not self.has_cust:
            self.no_data("shop does not record customers")
        if by == "customer":
            return df["ckey"]
        if by == "shift":
            h = self._col(df, "hour")
            return h.map(lambda x: "morning" if 6 <= x < 14 else ("afternoon" if 14 <= x < 22 else None))
        if by == "hour":  # zero-padded so ties break by the earlier hour (_sort compares str keys)
            return self._col(df, "hour").map(lambda x: f"{int(x):02d}" if pd.notna(x) else None)
        if by == "payment_method":
            return self._col(df, "pmc")
        if by == "branch":
            return self._col(df, "branch_id")
        if by == "order":
            return df["order_id"]
        if by in {"brand", "model_line"}:
            return self._col(df, "i_" + by)
        return self._col(df, by if by != "table" else "table")

    def label(self, by, k):
        if by == "item":
            return self.item_name.get(k, k)
        if by == "customer":
            return self.cust_name.get(k, k)
        if by == "hour":
            return int(k)
        if by == "payment_method":
            raw = self.O.loc[self.O["pmc"] == k, "payment_method"]
            return _mode(raw) if len(raw) else k
        return k

    # ---- frames -----------------------------------------------------------------------------------------------------
    def span(self, rng, kind_tbl="sales"):
        s, e = rng
        if kind_tbl == "sales":
            self._dated()
        lo, hi = (self.dmin.date(), self.dend.date()) if kind_tbl == "sales" else kind_tbl
        if (e is not None and e < lo) or (s is not None and s > hi):
            raise Unanswerable(f"period {s}..{e} outside data range {lo}..{hi}")

    def orders(self, where, rng, statuses=None, line_level=None):
        s, e = rng
        self._dated()
        d = self.O
        m = d["d"] <= self.asof_ts
        if s is not None:
            m &= d["d"] >= pd.Timestamp(s)
        if e is not None:
            m &= d["d"] <= pd.Timestamp(min(e, self.as_of))
        if statuses is not None:
            self._known_status(d.loc[m, "order_id"])
            m &= d["status"].isin(statuses)
        m &= self.mask(d, where, False)
        out = d[m]
        if any(w["field"] in LINE_FIELDS for w in where or []):
            lm = self.mask(self.L, where, True)
            out = out[out["order_id"].isin(set(self.L.loc[lm, "order_id"]))]
        return out

    def lines(self, where, rng, statuses=COUNTED):
        s, e = rng
        self._dated()
        d = self.L
        m = d["d"] <= self.asof_ts
        if s is not None:
            m &= d["d"] >= pd.Timestamp(s)
        if e is not None:
            m &= d["d"] <= pd.Timestamp(min(e, self.as_of))
        if statuses is not None:
            self._known_status(d.loc[m, "order_id"])
            m &= d["status"].isin(statuses)
        m &= self.mask(d, where, True)
        return d[m]

    def _known_status(self, ids):
        bad = self.unknown_status.intersection(ids) if self.unknown_status else ()
        if bad:
            v = self.O.loc[self.O["order_id"].isin(bad)].get("status_raw", pd.Series(dtype=object)).astype(str).unique()[:5]
            raise ExecError(f"{len(bad)} orders in the period have a status no rule names: {list(v)}")


# ---- measures -----------------------------------------------------------------------------------------------------
def _agg(df, kcol, col, how):
    if kcol is None:
        return {"sum": lambda: float(df[col].sum()), "nunique": lambda: int(df[col].nunique()), "count": lambda: len(df)}[how]()
    g = df.assign(_k=kcol).dropna(subset=["_k"]).groupby("_k")[col]
    return (g.sum() if how == "sum" else g.nunique() if how == "nunique" else g.size()).astype(float).to_dict()


def _need(df, c):
    if c not in df:
        raise ExecError(f"data has no {c}")


def _divide(a, b):
    if isinstance(a, dict):
        return {k: a[k] / b[k] for k in a if b.get(k)}
    if not b:
        raise ExecError("division by zero")
    return a / b


def m_revenue(c, a, where, rng, by):
    _need(c.L, "amount")
    c.span(rng)
    fr = c.lines(where, rng)
    return _agg(fr, c.key(fr, by) if by else None, "amount", "sum")


def _order_frame(c, where, rng, by, statuses):
    c.span(rng)
    line_by = by in {"item", "item_group", "brand", "model_line"}
    if line_by or any(w["field"] in LINE_FIELDS for w in where or []) and by:
        fr = c.lines(where, rng, statuses)
        fr = fr[~fr["service"]] if line_by else fr
        return fr, fr
    fr = c.orders(where, rng, statuses)
    return fr, fr


def _by_order_count(fr, kcol):
    if kcol is None:
        return int(fr["order_id"].nunique())
    t = fr.assign(_k=kcol).dropna(subset=["_k"]).drop_duplicates(["_k", "order_id"])
    return t.groupby("_k").size().astype(float).to_dict()


def m_order_count(c, a, where, rng, by):
    # counted orders never have status cancelled/returned: a status filter means status_count (§1)
    sts = [x for w in where for x in (w["value"] if w.get("op") == "in" else [w["value"]]) if w["field"] == "status"]
    where = [w for w in where if w["field"] != "status"]
    fr, _ = _order_frame(c, where, rng, by, tuple(sts) or COUNTED)
    return _by_order_count(fr, c.key(fr, by) if by else None)


def m_avg_order_value(c, a, where, rng, by):
    # a ticket ledger divides by paying tickets: warranty tickets are tickets but bring no money (rulebook Sửa xe)
    n = m_order_count(c, a, where + [{"field": "warranty", "value": False}] if "warranty" in c.O else where, rng, by)
    v = _divide(m_revenue(c, a, where, rng, by), n)
    if a.get("min_orders") is not None:  # 'Khách sộp nhất': only groups with >= min_orders orders
        if not by:
            raise ExecError("min_orders needs by")
        v = {k: x for k, x in v.items() if n.get(k, 0) >= a["min_orders"]}
    return v


def m_active_days(c, a, where, rng, by):
    """Distinct days with a counted order (by customer / staff: on how many days each bought / sold)."""
    fr, _ = _order_frame(c, where, rng, by, COUNTED)
    return _agg(fr, c.key(fr, by) if by else None, "d", "nunique")
def _paying(fr):
    return fr[~fr["warranty"].astype(bool)]


def _tickets(c, where, rng):
    if "warranty" not in c.O or "plate" not in c.O:
        raise ExecError("data has no repair tickets with plates")
    c.span(rng)
    return c.orders(where, rng, COUNTED)


def _warranty_rate_tickets(c, where, rng, by):
    """Warranty tickets dated in the period / paying tickets of the same period (Sửa xe, Bảo hành)."""
    fr = _tickets(c, where, rng)
    w, p = fr[fr["warranty"].astype(bool)], _paying(fr)
    num, den = _by_order_count(w, c.key(w, by) if by else None), _by_order_count(p, c.key(p, by) if by else None)
    return {k: num.get(k, 0) / v * 100 for k, v in den.items()} if isinstance(den, dict) else _divide(num * 100, den)


def m_plate_count(c, a, where, rng, by):
    """Distinct plates of the period's tickets, a warranty-only visit included (Sửa xe, Dòng xe, biển số)."""
    fr = _tickets(c, where, rng)
    return _agg(fr, c.key(fr, by) if by else None, "plate", "nunique")


def m_repeat_plates(c, a, where, rng, by):
    """Plates with >= 2 paying tickets in the period; by plate -> {plate: tickets} (Sửa xe, Khách quen)."""
    n = _paying(_tickets(c, where, rng)).dropna(subset=["plate"]).groupby("plate").size()
    n = n[n >= 2]
    if by == "plate":
        return n.astype(float).to_dict()
    if by:
        raise ExecError("repeat_plates groups by plate only")
    return len(n)


def m_commission(c, a, where, rng, by):
    """Commission % of a mechanic (staff list) x the money of the tickets he did in the period (README DanhSachTho)."""
    sl = c.T.get("staff_list")
    if sl is None or not {"staff", "commission_pct"} <= set(sl) or "staff" not in c.O:
        raise ExecError("data has no commission percent per mechanic")
    if by not in {None, "staff"}:
        raise ExecError("commission groups by staff only")
    tot = _tickets(c, where, rng).groupby("staff")["order_total"].sum()
    pct = sl.drop_duplicates("staff").set_index("staff")["commission_pct"]
    if (miss := set(tot.index) - set(pct.dropna().index)):
        raise ExecError(f"no commission percent for {sorted(miss)}")
    v = tot * pct.reindex(tot.index) / 100
    return v.astype(float).to_dict() if by else float(v.sum())


def _order_money(col, label):
    def m(c, a, where, rng, by):
        """Counted orders (not cancelled, not returned) dated in the period, summed; the trade-in is not taken off revenue (Cửa hàng điện thoại)."""
        if col not in c.O:
            raise ExecError(f"data has no {label}")
        c.span(rng)
        fr = c.orders(where, rng, COUNTED)
        return _agg(fr, c.key(fr, by) if by else None, col, "sum")
    return m


m_tradein_total, _customer_pays = _order_money("tradein", "trade-in record"), _order_money("order_total", "customer payable per order")


def m_customer_pays(c, a, where, rng, by):
    v = _customer_pays(c, a, where, rng, by)
    return _divide(v, m_order_count(c, a, where, rng, by)) if a.get("per_order") else v  # per_order: same counted orders, mean per order


def _phone_warranty_rate(c, where, rng, by):
    """Warranty visits received in the period / devices (lines with an IMEI) sold in it by counted orders; visits of earlier sales count (Bảo hành)."""
    v = c.T["warranty_visits"]
    if by or any(w["field"] not in {"brand", "model_line"} for w in where or []):
        raise ExecError("phone warranty_rate supports where brand / model_line only")
    c.span(rng)
    s, e = rng
    v = v[(v["received_at"].dt.normalize() <= c.asof_ts) & (v["received_at"].dt.normalize() <= pd.Timestamp(e)) & (v["received_at"].dt.normalize() >= pd.Timestamp(s))]
    sold = c.lines(where, rng, COUNTED)
    sold = sold[sold["imei"].notna()] if "imei" in sold else sold.iloc[:0]
    if not len(sold):
        raise ExecError("no devices sold in the period")
    if where:
        dev = v["device"].astype(str)
        ml, br = dev.map(_model_line), dev.map(_brand_of)
        keep = pd.Series(True, index=v.index)
        for w in where:
            vals = w["value"] if w.get("op") == "in" else [w["value"]]
            col = ml if w["field"] == "model_line" else br
            keep &= col.map(_plain).isin({_plain(str(x)) for x in vals})
        v = v[keep]
    return len(v) * 100 / float(sold["qty"].sum())


def m_warranty_rate(c, a, where, rng, by):
    if "warranty" in c.O:
        return _warranty_rate_tickets(c, where, rng, by)
    if "warranty_visits" in c.T:
        return _phone_warranty_rate(c, where, rng, by)
    raise ExecError("data has no warranty records")


def _visits(c, where, rng):
    """Phone warranty visits received in the period and up to today, optionally of one brand / model line (Bảo hành)."""
    v = c.T["warranty_visits"]
    c.span(rng)
    s, e = rng
    d = v["received_at"].dt.normalize()
    keep = d <= c.asof_ts
    if s is not None:
        keep &= d >= pd.Timestamp(s)
    if e is not None:
        keep &= d <= pd.Timestamp(e)
    v = v[keep]
    dev = v["device"].astype(str)
    for w in where or []:
        if w["field"] not in {"brand", "model_line"}:
            raise ExecError("warranty visits support where brand / model_line only")
        vals = w["value"] if w.get("op") == "in" else [w["value"]]
        col = dev.map(_model_line) if w["field"] == "model_line" else dev.map(_brand_of)
        v = v[col.map(_plain).isin({_plain(str(x)) for x in vals})]
        dev = v["device"].astype(str)
    return v.assign(model_line=dev.map(_model_line), brand=dev.map(_brand_of))


def m_warranty_count(c, a, where, rng, by):
    """# warranty visits / tickets of the period: phone shops count each visit received (a device may come several times);
    repair shops count warranty tickets ('Lượt xe, phiếu', 'Bảo hành'). by model_line / brand (phones)."""
    if "warranty_visits" in c.T:
        if by not in {None, "model_line", "brand"}:
            raise ExecError("warranty_count by model_line / brand only")
        v = _visits(c, where, rng)
        return v.groupby(by).size().astype(float).to_dict() if by else float(len(v))
    if "warranty" in c.O:
        return m_order_count(c, a, [*(where or []), {"field": "warranty", "op": "eq", "value": True}], rng, by)
    raise ExecError("data has no warranty records")


def m_warranty_devices(c, a, where, rng, by):
    """Phones: # devices (IMEI lines of counted orders) sold in the period that came in for warranty at least once up to today."""
    if "warranty_visits" not in c.T or by:
        raise ExecError("warranty_devices needs a phone warranty book and no grouping")
    sold = c.lines(where, rng, COUNTED)
    if "imei" not in sold:
        raise ExecError("sales record no IMEI")
    ids = lambda v: re.findall(r"\d{6,}", str(v))  # one cell may list several devices ("352… / 355…" for qty 2)
    seen = {i for v in _visits(c, [], (None, None))["imei"].dropna() for i in ids(v)}
    sold_ids = {i for v in sold["imei"].dropna() for i in ids(v)}
    return float(len(sold_ids & seen))


def m_instalments_due_count(c, a, where, rng, by):
    """# instalment periods due up to and including the date (a period due that very day counts), optionally of one customer."""
    if by:
        raise ExecError("instalments_due_count supports no grouping")
    d = _instal_state(c, rng[1], where)
    return float(d["n_due"].sum())


def _instal_state(c, x, where):
    """Per instalment order at date x: required money of the periods due so far, paid so far (instalments only, prepayment excluded), customer key."""
    ins, ip = c.T.get("instalments"), c.T.get("instal_pay")
    if ins is None or ip is None:
        raise ExecError("data has no instalment book")
    x = pd.Timestamp(x)
    O = c.O.drop_duplicates("order_id").set_index("order_id")
    ins = ins[ins["order_id"].map(O["status"]).isin(COUNTED) & (ins["order_id"].map(O["d"]) <= x)]
    paid = ip[ip["paid_at"].dt.normalize() <= x].groupby("order_id")["pay_amount"].sum()
    rows = []
    for r in ins.itertuples():
        b = O.at[r.order_id, "d"]
        due = [pd.Timestamp(b.year + (b.month + k - 1) // 12, (b.month + k - 1) % 12 + 1, 1) for k in range(1, int(r.n) + 1)]
        due = [d + pd.Timedelta(days=min(int(r.due_day), d.days_in_month) - 1) for d in due]
        total = r.price - r.prepaid
        rows.append({"order_id": r.order_id, "name": _plain(str(r.customer_name)), "phone": re.sub(r"\D", "", str(r.phone)),
                     "total": total, "due_so_far": min(total, r.per * sum(d <= x for d in due)), "before": min(total, r.per * sum(d < x for d in due)),
                     "paid": float(paid.get(r.order_id, 0)), "n_due": sum(d <= x for d in due)})
    out = pd.DataFrame(rows, columns=["order_id", "name", "phone", "total", "due_so_far", "before", "paid", "n_due"])
    for w in where or []:
        if w["field"] != "customer":
            raise ExecError("instalment measures support a customer filter only")
        v = str(w["value"])
        ph, nm = re.sub(r"\D", "", v), _plain(re.sub(r"[\d()\-.\s]+$", "", v).strip())
        out = out[(out["phone"] == ph) if ph else (out["name"] == nm)]
    return out


def m_overdue_customers(c, a, where, rng, by):
    """Customers with an instalment due strictly before the date and not fully paid (due on the date itself is not overdue)."""
    if by:
        raise ExecError("overdue_customers supports no grouping")
    d = _instal_state(c, rng[1], where)
    d = d[d["paid"] < d["before"]]
    return float(d["phone"].where(d["phone"] != "", d["name"]).nunique())


def m_instalments_due(c, a, where, rng, by):
    """Instalment money due up to and including the date and not yet paid, optionally of one customer."""
    if by:
        raise ExecError("instalments_due supports no grouping")
    d = _instal_state(c, rng[1], where)
    return float((d["due_so_far"] - d["paid"]).clip(lower=0).sum())


def m_instalments_left(c, a, where, rng, by):
    """All instalment money not yet paid at the date, periods not yet due included (Trả góp: the unpaid part is debt)."""
    if by:
        raise ExecError("instalments_left supports no grouping")
    d = _instal_state(c, rng[1], where)
    return float((d["total"] - d["paid"]).clip(lower=0).sum())


def m_instalments_overdue(c, a, where, rng, by):
    """Unpaid money of instalments due strictly before the date (due on the date itself is not overdue)."""
    if by:
        raise ExecError("instalments_overdue supports no grouping")
    d = _instal_state(c, rng[1], where)
    return float((d["before"] - d["paid"]).clip(lower=0).sum())


def m_cash_in(c, a, where, rng, by):
    """'Báo cáo tiền mặt theo ca': cash payments by payment time (debt repayments included), up to as_of."""
    p = c.T.get("payments")
    if p is None or not {"paid_at", "pay_amount", "payment_method"} <= set(p):
        raise ExecError("no payments with method and time")
    if where or by not in {None, "shift", "hour", "day", "month"}:
        raise ExecError("cash_in supports no filters and by shift/hour/day/month only")
    p = p[p["paid_at"].notna() & (p["paid_at"].dt.normalize() <= c.asof_ts)]
    if by in {"shift", "hour"} and not (p["paid_at"].dt.hour > 0).any():
        raise ExecError("payments have no time of day")
    p = p[p["payment_method"].map(_pm) == "cash"].assign(d=lambda x: x["paid_at"].dt.normalize(), hour=lambda x: x["paid_at"].dt.hour)
    s, e = rng
    if s is not None:
        p = p[p["d"] >= pd.Timestamp(s)]
    if e is not None:
        p = p[p["d"] <= pd.Timestamp(e)]
    return _agg(p, c.key(p, by) if by else None, "pay_amount", "sum")


def m_status_count(c, a, where, rng, by):
    st = a.get("status")
    if isinstance(st, str):
        st_fold = _plain(st)
        if any(k in st_fold for k in ("huy", "cancel")):
            st = "cancelled"
        elif any(k in st_fold for k in ("tra", "return")):
            st = "returned"
        elif any(k in st_fold for k in ("giao", "ship")):
            st = "shipping"
        elif any(k in st_fold for k in ("hoan thanh", "xong", "complete")):
            st = "completed"
    if st not in {"cancelled", "returned", "shipping", "completed"}:
        raise ExecError("status_count needs args.status")
    fr, _ = _order_frame(c, where, rng, by, (st,))
    return _by_order_count(fr, c.key(fr, by) if by else None)


def m_cancel_rate(c, a, where, rng, by):
    fr, _ = _order_frame(c, where, rng, by, None)
    k = c.key(fr, by) if by else None
    allc = _by_order_count(fr, k)
    can = fr[fr["status"] == "cancelled"]
    n = _by_order_count(can, c.key(can, by) if by else None)
    if isinstance(allc, dict):
        return {x: n.get(x, 0) / v * 100 for x, v in allc.items()}
    return _divide(n * 100, allc)


def m_customer_count(c, a, where, rng, by):
    if not c.has_cust:
        c.no_data("shop does not record customers")
    c.span(rng)
    fr = c.orders(where, rng, COUNTED)
    fr = fr[fr["ckey"].notna()]
    return _agg(fr, c.key(fr, by) if by else None, "ckey", "nunique")


def m_qty(c, a, where, rng, by):
    if c.no_items:
        c.no_data("shop does not record order lines")
    _need(c.L, "qty_base")
    c.span(rng)
    fr = c.lines(where, rng)
    fr = fr[~fr["service"]]
    if a.get("base_unit"):
        bu = fr["i_base_unit"].map(lambda v: normalize_text(str(v)) if pd.notna(v) else None)
        matched = (bu == normalize_text(a["base_unit"]))
        if not matched.any():  # "goi" for "gói": the question's unit written without accents
            matched = fr["i_base_unit"].map(lambda v: _plain(str(v)) if pd.notna(v) else None) == _plain(a["base_unit"])
        if matched.any():
            fr = fr[matched]
    if (fr["qty_base"].isna() & fr["qty"].notna()).any():
        raise ExecError("sale lines in a unit with no conversion factor")
    return _agg(fr, c.key(fr, by) if by else None, "qty_base", "sum")


def _line_cost(c, fr):
    if "cost" in fr and fr["cost"].notna().any():
        if fr["cost"].isna().any():
            raise ExecError("some sale lines have no cost")
        return (fr["qty"] * fr["cost"])
    cc = fr["ik"].map(c.item_attr["cost"])
    if cc.notna().all() and len(c.item_attr["cost"]):
        return fr["qty_base"] * cc
    c.no_data("shop does not record cost")


def m_gross_profit(c, a, where, rng, by):
    c.span(rng)
    fr = c.lines(where, rng)
    fr = fr.assign(_p=fr["amount"] - _line_cost(c, fr)) if len(fr) else fr.assign(_p=0.0)
    return _agg(fr, c.key(fr, by) if by else None, "_p", "sum")


def m_net_profit(c, a, where, rng, by):
    """Gross profit minus every line of the expense book dated in the period (§5: all items of the month, repairs and equipment included)."""
    ex = c.T.get("expenses")
    if ex is None:
        c.no_data("shop does not record expenses")
    if not {"expense_amount", "expense_date"} <= set(ex):
        raise ExecError("expense book without amount or date")
    if where or by not in {None, "month"}:
        raise ExecError("net_profit supports no filter and by month only")
    if ex["expense_amount"].isna().any() or ex["expense_date"].isna().any():
        raise ExecError("expense lines without date or amount")
    c.span(rng, (min(c.dmin, ex["expense_date"].min()).date(), max(c.dend, ex["expense_date"].max()).date()))
    gp = m_gross_profit(c, a, [], rng, by)
    d = ex["expense_date"].dt.normalize()
    s, e = rng
    m = d <= c.asof_ts
    if s is not None:
        m &= d >= pd.Timestamp(s)
    if e is not None:
        m &= d <= pd.Timestamp(min(e, c.as_of))
    spent = ex[m].assign(_k=d[m].dt.strftime("%Y-%m")).groupby("_k")["expense_amount"].sum().to_dict() if by else float(ex.loc[m, "expense_amount"].sum())
    if by:
        return {k: gp.get(k, 0.0) - spent.get(k, 0.0) for k in gp.keys() | spent.keys()}
    return gp - spent


def m_unit_price(c, a, where, rng, by):
    c.span(rng)
    fr = c.lines(where, rng, None)
    fr = fr[fr["qty"] != 0]
    if not len(fr):
        raise Unanswerable("no sale of the item that day")
    p = (fr["unit_price"] * fr["qty"] / fr["qty_base"]).round(6)
    return float(p.mode().min())


def m_delivery_batches(c, a, where, rng, by):
    src = c.T.get("deliveries")
    if src is None or not {"delivery_batch", "delivery_date", "order_id"} <= set(src):
        c.no_data("no delivery data")
    src = src.assign(status=src["order_id"].map(c.O.set_index("order_id")["status"]), ck=src["order_id"].map(c.O.set_index("order_id")["ckey"]))
    fr = src[src["status"].notna() & (src["status"] != "cancelled")]
    fr = fr[fr["delivery_date"].notna() & (fr["delivery_date"].dt.normalize() <= c.asof_ts)]
    s, e = rng
    if s is not None:
        fr = fr[fr["delivery_date"].dt.normalize() >= pd.Timestamp(s)]
    if e is not None:
        fr = fr[fr["delivery_date"].dt.normalize() <= pd.Timestamp(e)]
    if where:
        raise ExecError("delivery_batches with filters is not supported")
    return len(fr.drop_duplicates(["order_id", "delivery_batch"]))


def m_delivered_qty(c, a, where, rng, by):
    """Materials shops: Σ delivered quantity (base units) of the orders placed in the period (order date), deliveries up to
    today, order not cancelled; a batch already carried counts even if the order was later returned ('Giao nhiều đợt')."""
    src = c.T.get("deliveries")
    if src is None or not {"order_id", "delivery_date", "qty_base"} <= set(src):
        c.no_data("no delivery quantities")
    if by or any(w["field"] != "item" for w in where or []):
        raise ExecError("delivered_qty supports where item only and no grouping")
    c.span(rng)
    O = c.O.drop_duplicates("order_id").set_index("order_id")
    fr = src[src["order_id"].isin(O.index)]
    fr = fr[fr["order_id"].map(O["status"]).ne("cancelled") & fr["delivery_date"].notna() & (fr["delivery_date"].dt.normalize() <= c.asof_ts)]
    od = fr["order_id"].map(O["d"])
    s, e = rng
    if s is not None:
        fr, od = fr[od >= pd.Timestamp(s)], od[od >= pd.Timestamp(s)]
    if e is not None:
        fr = fr[od <= pd.Timestamp(e)]
    for w in where or []:
        keys = set().union(*[c._items(v) for v in (w["value"] if w.get("op") == "in" else [w["value"]])])
        ik = fr["item_id"] if c.item_coded and "item_id" in fr else fr["item_name"].map(lambda v: _plain(str(v)) if pd.notna(v) else None)
        fr = fr[ik.isin(keys)]
    return float(fr["qty_base"].sum())


def _price_rise_date(c, where, price):
    """Rulebook (Hiệu ứng tăng giá): a rise is a price-list date whose new price is above the price right before it;
    rising to the same price several times -> the first time."""
    ph = c.T.get("price_history")
    if ph is None or "new_price" not in ph or "price_from" not in ph:
        c.no_data("shop records no price history")
    key = ph["item_id"] if c.item_coded and "item_id" in ph else ph["item_name"].map(lambda v: _plain(str(v)) if pd.notna(v) else None)
    ph = ph.assign(_k=key, _d=pd.to_datetime(ph["price_from"], errors="coerce"), _p=pd.to_numeric(ph["new_price"], errors="coerce"))
    ph = ph[_item_mask(c, pd.Index(ph["_k"]), where).values].sort_values(["_k", "_d"], kind="stable")
    before = ph.groupby("_k")["_p"].shift()
    if "old_price" in ph:
        before = before.fillna(pd.to_numeric(ph["old_price"], errors="coerce"))
    rises = ph[((ph["_p"] - float(price)).abs() < 0.5) & (ph["_p"] > before)]
    if rises.empty or rises["_k"].nunique() != 1:
        raise ExecError(f"no single item rose to the price {price}")
    return rises["_d"].min().date()


def m_price_effect(c, a, where, rng, by):
    """args.date = the rise date D; or args.price = the new price, D = the first rise to it in the price list."""
    if a.get("date") is None and a.get("price") is not None:
        a = {**a, "date": _price_rise_date(c, where, a["price"])}
    d, n = P._date(a["date"]), int(a["n"])
    after = m_qty(c, {}, where, (d, d + dt.timedelta(n - 1)), None)
    before = m_qty(c, {}, where, (d - dt.timedelta(n), d - dt.timedelta(1)), None)
    return _divide((after - before) * 100, before)


def _extra_total(kind):
    """Voucher / points / shipping money of counted invoices by invoice date, as a positive number (Mẹ và bé)."""
    def m(c, a, where, rng, by):
        ex = c.T.get("order_extras")
        if ex is None or not (ex["kind"] == kind).any():
            raise ExecError(f"data has no {kind} rows")
        if any(w["field"] in LINE_FIELDS for w in where or []):
            raise ExecError(f"{kind} total cannot be filtered by item fields")
        c.span(rng)
        fr = c.orders(where, rng, COUNTED).merge(ex.loc[ex["kind"] == kind, ["order_id", "amount"]].rename(columns={"amount": "extra"}), on="order_id")
        return _agg(fr, c.key(fr, by) if by else None, "extra", "sum")
    return m


m_voucher_total, m_points_total, m_ship_total = _extra_total("voucher"), _extra_total("points"), _extra_total("ship")


def m_new_members(c, a, where, rng, by):
    """Customers (member list rows) whose registration date falls in the period, buyers or not."""
    cu = c.T.get("customers")
    if cu is None or "registered_at" not in cu:
        raise ExecError("data has no member registration date")
    if where or by not in {None, "day", "month"}:
        raise ExecError("new_members supports no filters and by day/month only")
    c.span(rng)
    d = cu["registered_at"].dt.normalize()
    s, e = rng
    m = d.notna() & (d <= c.asof_ts)
    if s is not None:
        m &= d >= pd.Timestamp(s)
    if e is not None:
        m &= d <= pd.Timestamp(min(e, c.as_of))
    fr = cu[m].assign(d=d[m])
    return _agg(fr, c.key(fr, by) if by else None, "registered_at", "count")


# imports
def _imports(c):
    T = c.T
    il, ims = T.get("import_lines"), T.get("imports")
    if ims is not None and "imported_at" not in ims and il is not None:
        ims = None  # a receipt list without dates (e.g. a lot list) cannot place receipts in time; the dated lines carry the imports
    if il is None and ims is None:
        c.no_data("shop does not record imports")
    il = il.copy() if il is not None else None
    if il is not None:
        if "imported_at" not in il:
            if ims is None or "imported_at" not in ims:
                raise ExecError("import lines without date")
            il["imported_at"] = il["import_id"].map(ims.drop_duplicates("import_id").set_index("import_id")["imported_at"])
        if ims is not None and "supplier_id" in ims and "supplier_id" not in il:
            il["supplier_id"] = il["import_id"].map(ims.drop_duplicates("import_id").set_index("import_id")["supplier_id"])
        stcol = ims.drop_duplicates("import_id").set_index("import_id")["import_status"] if ims is not None and "import_status" in ims else None
        st = il["import_status"] if "import_status" in il else (il["import_id"].map(stcol) if stcol is not None else None)
        il["cancelled"] = st.map(lambda v: bool(re.search(r"\bhuy\b|cancel", _plain(str(v))))) if st is not None else False
        il["d"] = il["imported_at"].dt.normalize()
        if "import_amount" in il:
            il["amt"] = il["import_amount"]
        elif "import_price" in il and "qty" in il:
            il["amt"] = il["qty"] * il["import_price"]
        has_id = "item_id" in il and il["item_id"].notna().any()
        il["ik"] = il["item_id"] if has_id else il["item_name"].map(lambda v: _plain(str(v)) if pd.notna(v) else None)
        if not has_id and c.item_coded:  # name-only import lines of a shop whose items are coded: use the sale-side key
            def code(v):
                if pd.isna(v):
                    return None
                try:
                    hit = c._items(v)
                except ExecError:
                    return _plain(str(v))
                return next(iter(hit)) if len(hit) == 1 else _plain(str(v))
            il["ik"] = il["item_name"].map(code)
    sup = T.get("suppliers")  # supplier code -> name: answers and filters use the name
    names = dict(zip(sup["supplier_id"], sup["supplier_name"], strict=True)) if sup is not None and {"supplier_id", "supplier_name"} <= set(sup) else {}
    sl = None
    if ims is not None:
        sl = ims.copy()
        sl["d"] = sl["imported_at"].dt.normalize()
        sl["cancelled"] = sl["import_status"].map(lambda v: bool(re.search(r"\bhuy\b|cancel", _plain(str(v))))) if "import_status" in sl else False
    if names:
        for t in (il, sl):
            if t is not None and "supplier_id" in t and "supplier_name" not in t:
                t["supplier_name"] = t["supplier_id"].map(names).where(t["supplier_id"].isin(names), t["supplier_id"])
    return il, sl


def _imp_range(c, il, sl):
    d = (il if il is not None else sl)["d"]
    return d.min().date(), (max(c.data_end, d.max()).date() if c.data_end is not None else d.max().date())


def _supplier_mask(c, fr, values):
    col = fr["supplier_name"] if "supplier_name" in fr else fr["supplier_id"]
    try:
        return col.isin(set().union(*[c._match(x, col.dropna().unique(), "supplier") for x in values]))
    except ExecError:
        if "supplier_id" not in fr:
            raise
        return fr["supplier_id"].isin(set().union(*[c._match(x, fr["supplier_id"].dropna().unique(), "supplier") for x in values]))


def _imp_where(c, il, where):
    m = pd.Series(True, index=il.index)
    for w in where or []:
        f, v = w["field"], (w["value"] if w.get("op") == "in" else [w["value"]])
        if f == "item":
            m &= il["ik"].isin(set().union(*[c._items(x) for x in v]))
        elif f == "supplier":
            m &= _supplier_mask(c, il, v)
        else:
            raise ExecError(f"filter {f} not supported on imports")
    return m


def _imp_slice(c, fr, rng):
    s, e = rng
    m = ~fr["cancelled"] & (fr["d"] <= c.asof_ts)
    if s is not None:
        m &= fr["d"] >= pd.Timestamp(s)
    if e is not None:
        m &= fr["d"] <= pd.Timestamp(min(e, c.as_of))
    return m


def _imp_key(c, fr, by):
    if by == "supplier":
        return fr["supplier_name"] if "supplier_name" in fr else fr["supplier_id"]
    if by == "item":
        return fr["ik"]
    if by == "month":
        return fr["d"].dt.strftime("%Y-%m")
    if by == "day":
        return fr["d"].dt.strftime("%Y-%m-%d")
    raise ExecError(f"imports cannot be grouped by {by}")


def m_import_count(c, a, where, rng, by):
    """Number of non-cancelled import receipts; item filters go through the lines, one receipt counted once."""
    il, sl = _imports(c)
    c.span(rng, _imp_range(c, il, sl))
    src = il if sl is None or any(w["field"] == "item" for w in where or []) else sl
    if src is None:
        raise ExecError("item filter needs import lines")
    fr = src[_imp_slice(c, src, rng) & _imp_where(c, src, where)].drop_duplicates("import_id")
    return _agg(fr, _imp_key(c, fr, by) if by else None, "import_id", "nunique")


def m_import_total(c, a, where, rng, by):
    il, sl = _imports(c)
    c.span(rng, _imp_range(c, il, sl))
    slip_by = not by or by in {"day", "month"} or (by == "supplier" and sl is not None and ("supplier_name" in sl or "supplier_id" in sl))
    if sl is not None and "import_total" in sl and slip_by and not any(w["field"] == "item" for w in where or []):
        w = [x for x in where or [] if x["field"] == "supplier"]
        m = _imp_slice(c, sl, rng)
        if w:
            m &= _supplier_mask(c, sl, [x["value"] for x in w])
        fr = sl[m]
        return _agg(fr, _imp_key(c, fr, by) if by else None, "import_total", "sum")
    if il is None or "amt" not in il:
        raise ExecError("no import line amounts")
    fr = il[_imp_slice(c, il, rng) & _imp_where(c, il, where)]
    return _agg(fr, _imp_key(c, fr, by) if by else None, "amt", "sum")


def m_avg_import_price(c, a, where, rng, by):
    il, sl = _imports(c)
    if il is None:
        raise ExecError("no import lines")
    c.span(rng, _imp_range(c, il, sl))
    fr = il[_imp_slice(c, il, rng) & _imp_where(c, il, where)]
    k = _imp_key(c, fr, by) if by else None
    return _divide(_agg(fr, k, "amt", "sum"), _agg(fr, k, "qty", "sum"))


def _factor(c, ik, unit, strict=True):
    """Base units in one `unit` of item ik; strict=False: NaN where unknown (m_qty then refuses the rows)."""
    if unit is None or (isinstance(unit, float) and math.isnan(unit)):
        return 1.0
    base = c.item_attr["base_unit"].get(ik)
    if base is not None and normalize_text(str(base)) == normalize_text(str(unit)):
        return 1.0
    uc = c.T.get("unit_conversions")
    if uc is not None:
        keys = uc["item_id"] if "item_id" in uc and c.item_coded else uc["item_name"].map(lambda v: _plain(str(v)))
        if "big_unit" in uc:
            hit = uc[(keys == ik) & (uc["big_unit"].map(lambda v: normalize_text(str(v))) == normalize_text(str(unit)))]
        else:  # the sheet's unit column was labelled otherwise: an item's one conversion is the one non-base unit
            hit = uc[keys == ik] if (keys == ik).sum() == 1 else uc.iloc[:0]
        if len(hit):
            return float(hit["factor"].iloc[0])
    if not strict:
        return float("nan")
    if base is None:
        raise ExecError(f"unknown base unit of {ik}")
    raise ExecError(f"no conversion for unit {unit!r} of {ik}")


def m_import_qty(c, a, where, rng, by):
    il, sl = _imports(c)
    c.span(rng, _imp_range(c, il, sl))
    fr = il[_imp_slice(c, il, rng) & _imp_where(c, il, where)]
    if a.get("unit"):
        tgt = {ik: _factor(c, ik, a["unit"]) for ik in fr["ik"].unique()}
        q = fr["qty"] * [_factor(c, ik, u) / tgt[ik] for ik, u in zip(fr["ik"], fr["import_unit"] if "import_unit" in fr else [None] * len(fr))]
    else:
        q = fr["qty"]
    fr = fr.assign(_q=q)
    return _agg(fr, _imp_key(c, fr, by) if by else None, "_q", "sum")


def m_net_qty(c, a, where, rng, by):
    """Σ import qty - Σ sold qty of counted orders (rulebook "Nhập trừ bán, chênh nhập và bán"), in args.unit, else in the import unit; where item only, no by."""
    if by or not where or any(w["field"] != "item" for w in where):
        raise ExecError("net_qty needs where item only and no by")
    il, sl = _imports(c)
    c.span(rng, _imp_range(c, il, sl))
    imp = il[_imp_slice(c, il, rng) & _imp_where(c, il, where)]
    iu = imp["import_unit"] if "import_unit" in imp else [None] * len(imp)
    fs = [_factor(c, ik, u) for ik, u in zip(imp["ik"], iu)]  # base units per import unit
    got = float((imp["qty"] * fs).sum())
    if a.get("unit"):
        try:
            fs = [_factor(c, ik, a["unit"]) for ik in set().union(*[c._items(w["value"]) for w in where])]
        except Exception:
            fs = [1.0]
    if len(set(fs)) > 1:
        raise ExecError("no common unit")
    return (got - m_qty(c, {}, where, rng, None)) / (fs[0] if fs else 1.0)


# stock
def _stock_at(c, x):
    led = c.T.get("stock_ledger")
    if led is not None and {"stock", "ledger_at"} <= set(led) and ("item_id" in led or "item_name" in led):
        # transaction rows with the stock after each: stock at a time = the last row of the item up to it (README "tồn tại một thời điểm")
        t = led.assign(ik=led["item_id"] if c.item_coded and "item_id" in led else led["item_name"].map(lambda v: _plain(str(v)) if pd.notna(v) else None))
        t = t.dropna(subset=["ik", "ledger_at", "stock"])
        if x is not None:
            t = t[t["ledger_at"] < pd.Timestamp(x) + pd.Timedelta(days=1)]
        return t.sort_values(["ledger_at", "source_row"], kind="stable").groupby("ik")["stock"].last().astype(float)
    inv = c.T.get("inventory")
    if inv is None or "stock" not in inv:
        inv = c.T.get("items")  # catalogue with a closing-stock column (README "Tồn cuối": stock at the last day of data)
    if inv is None or "stock" not in inv or inv["stock"].isna().all():
        if c.T.get("lot_sales") is not None:  # no stock column, but every lot and what was sold from it: stock = what the lots
            # still hold, all movements from the start of data (rulebook "Đến hết ngày X": còn tồn)
            lt = _lots(c, x if x is not None else c.dend)
            return lt.groupby("ik")["left"].sum().astype(float)
        c.no_data("shop does not record stock")
    has_id = c.item_coded and "item_id" in inv
    ik = inv["item_id"] if has_id else inv["item_name"].map(lambda v: _plain(str(v)))
    st = pd.Series(inv["stock"].values, index=ik.values, dtype=float)
    st = st.groupby(level=0).sum()
    if x is not None and c.dend is not None and pd.Timestamp(x) < c.dend:
        xt = pd.Timestamp(x)
        L = c.L
        sold = L[(L["d"] > xt) & (L["d"] <= c.dend) & L["status"].isin(COUNTED)].groupby("ik")["qty_base"].sum()
        il, _ = _imports(c)
        got = pd.Series(dtype=float)
        if il is not None:
            il = il[~il["cancelled"] & (il["d"] > xt)]
            q = il["qty"] * [_factor(c, ik, u) for ik, u in zip(il["ik"], il["import_unit"] if "import_unit" in il else [None] * len(il))]
            got = il.assign(_q=q).groupby("ik")["_q"].sum()
        st = st.add(sold, fill_value=0).sub(got, fill_value=0)
    return st


def _item_mask(c, keys, where):
    """Boolean Series over item keys for the item / item_group filters (stock-like measures take no others)."""
    ok = pd.Series(True, index=keys)
    for w in where or []:
        v = w["value"] if w.get("op") == "in" else [w["value"]]
        if w["field"] == "item":
            ok &= keys.isin(set().union(*[c._items(y) for y in v]))
        elif w["field"] == "item_group":
            g = pd.Series(keys.map(c.item_attr["group"]), index=keys)
            ok &= g.isin(set().union(*[c._match(y, g.dropna().unique(), "item group") for y in v]))
        else:
            raise ExecError(f"filter {w['field']} not supported on stock")
    return ok


def m_stock(c, a, where, rng, by):
    x = rng[1]
    st = _stock_at(c, x)
    st = st[_item_mask(c, st.index, where).values]
    if by == "item":
        return st.to_dict()
    if by:
        raise ExecError("stock cannot be grouped like that")
    return float(st.sum())


def m_stock_big(c, a, where, rng, by):
    v = m_stock(c, a, where, rng, None)
    ik = next(iter(c._items(next(w for w in where if w["field"] == "item")["value"])))
    uc = c.T.get("unit_conversions")
    if uc is None:
        c.no_data("no big units")
    keys = uc["item_id"] if "item_id" in uc and c.item_coded else uc["item_name"].map(lambda t: _plain(str(t)))
    t = uc[keys == ik]
    if a.get("unit"):
        t = t[t["big_unit"].map(normalize_text) == normalize_text(a["unit"])]
    if not len(t):
        raise ExecError("no big unit for item")
    f = float(t["factor"].max())
    return [int(v // f), _num(v - (v // f) * f, 2)]


def m_stock_value(c, a, where, rng, by):
    st = _stock_at(c, rng[1])
    cost = c.item_attr["cost"]
    if not cost:
        c.no_data("shop does not record cost")
    st = st[st > 0]
    return float(sum(v * cost[k] for k, v in st.items() if k in cost))



# pharmacy lots (rulebook §6 Nhà thuốc)
def _lots(c, D):
    """Lots still in stock at end of day D: DataFrame lot_id, ik, expiry, left (base units), price (per base unit, NaN = not recorded)."""
    T = c.T
    il = T.get("import_lines")
    if il is not None and {"lot_id", "expiry"} <= set(il):
        il, _ = _imports(c)
        il = il[~il["cancelled"] & (il["d"] <= pd.Timestamp(D))]
        f = [_factor(c, ik, u) for ik, u in zip(il["ik"], il["import_unit"] if "import_unit" in il else [None] * len(il))]
        base = il["qty"] * f
        lt = pd.DataFrame({"lot_id": il["lot_id"], "ik": il["ik"], "expiry": il["expiry"], "got": base,
                           "price": il["amt"] / base if "amt" in il else float("nan")})
    elif T.get("lots") is not None and {"lot_id", "expiry", "qty"} <= set(T["lots"]):
        lo = T["lots"]
        if c.item_coded and "item_id" in lo:
            ik = lo["item_id"]
        else:  # lines carry names only: item code -> catalogue name -> the key the sales use
            it = T["items"].drop_duplicates("item_id").set_index("item_id")["item_name"] if "item_id" in lo and "items" in T and "item_name" in T["items"] else None
            names = lo["item_id"].map(it) if it is not None else lo.get("item_name")
            if names is None or names.isna().any():
                raise ExecError("lots whose items cannot be named")
            ik = names.map(lambda v: _plain(str(v)))
        lt = pd.DataFrame({"lot_id": lo["lot_id"], "ik": ik, "expiry": lo["expiry"], "got": lo["qty"],
                           "price": lo["import_price"] if "import_price" in lo else float("nan")})
    else:
        c.no_data("shop does not record lots")
    sold = pd.Series(0.0, index=lt["lot_id"].unique())
    ls = T.get("lot_sales")
    if ls is not None:
        q = ls["qty_base"] if "qty_base" in ls else ls["qty"]
        ls = ls.assign(_q=q - (ls["returned_qty"].fillna(0) if "returned_qty" in ls else 0))
        o = c.O[(c.O["status"] != "cancelled") & (c.O["d"] <= pd.Timestamp(D))]  # returned orders drew the stock too; their returned_qty goes back to the lot
        o = o.drop_duplicates("order_id").set_index("order_id")
        ls = ls[ls["order_id"].isin(o.index)]
        sold = ls.groupby("lot_id")["_q"].sum()
    lt = lt.groupby(["lot_id", "ik", "expiry"], as_index=False).agg(got=("got", "sum"), price=("price", "mean"))
    lt["left"] = lt["got"] - lt["lot_id"].map(sold).fillna(0)
    return lt[lt["left"] > 1e-9].reset_index(drop=True)


def _expiring(c, a, where, rng):
    D = rng[1]
    lt = _lots(c, D)
    lt = lt[_item_mask(c, pd.Index(lt["ik"]), where).values]
    return lt, pd.Timestamp(D)


def _window(lt, D, a):
    """Lots whose expiry is in D .. D + n days (args.n) or D .. the date args.to, both ends included."""
    if a.get("to") is not None:
        end = pd.Timestamp(P._date(a["to"]))
    elif a.get("n") is not None:
        end = D + pd.Timedelta(days=int(a["n"]))
    else:
        raise ExecError("expiring measures need args.n days or args.to")
    return lt[(lt["expiry"] >= D) & (lt["expiry"] < end + pd.Timedelta(days=1))]


def m_expiring_lots(c, a, where, rng, by):
    lt, D = _expiring(c, a, where, rng)
    return float(len(_window(lt, D, a)))


def m_expiring_value(c, a, where, rng, by):
    lt, D = _expiring(c, a, where, rng)
    w = _window(lt, D, a)
    if w["price"].isna().any():
        raise ExecError("lots without their own import price")
    return float((w["left"] * w["price"]).sum())


def m_expiring_items(c, a, where, rng, by):
    """Rulebook (Danh sách): items listed by expiry go by each item's earliest expiry in the window, ties by item code."""
    lt, D = _expiring(c, a, where, rng)
    first = _window(lt, D, a).groupby("ik")["expiry"].min()
    return [c.label("item", k) for k, _ in sorted(first.items(), key=lambda kv: (kv[1], str(kv[0])))]


def m_nearest_expiry(c, a, where, rng, by):
    lt, D = _expiring(c, a, where, rng)
    if not any(w["field"] == "item" for w in where or []):
        raise ExecError("nearest_expiry needs a where item")
    lt = lt[lt["expiry"] >= D]
    if not len(lt):
        raise ExecError("no unexpired lot in stock")
    return lt["expiry"].min().date().isoformat()

# debt
def _debt_orders(c):
    O = c.O
    if "order_total" not in O and "debt_left" not in O:
        c.no_data("no order totals")  # DEV: 3 shops with no order total column answer debt questions "unanswerable" correctly; an unread column makes it an abstain
    d = O[(O["status"] != "cancelled") & (O["d"] <= c.asof_ts)]
    if "pmc" in d:
        d = d[d["pmc"] != "cod"]
    if "channel" in d:
        d = d[~d["channel"].map(lambda v: bool(MARKET.search(_plain(str(v)))) if pd.notna(v) else False)]
    return d


def _paid(c):
    p = c.T.get("payments")
    if p is None:
        return None
    if not {"paid_at", "pay_amount", "order_id"} <= set(p):
        raise ExecError("payments table without order, time or amount")
    p = p.copy()
    p["pd"] = p["paid_at"].dt.normalize()
    return p


_AMT = r"(\d+tr\d+|\d[\d.,]*)\s*(k|nghin|ngan|tr|d|dong)?\b"
NOTE_PAID = re.compile(r"(?:tra|thanh toan|ck|chuyen khoan)\s+(?:du|het)\b|\bdu roi\b")
NOTE_LEFT = re.compile(r"(?:con thieu|thieu lai|con lai|ghi so|ghi no|no)\s*:?\s*" + _AMT)
NOTE_PREPAID = re.compile(r"(?:dua truoc|tra truoc|dat coc)\s*:?\s*" + _AMT)
NOTE_ALL = re.compile(r"^(?:no ca don|chua tra.*|ghi so|no|ghi no)$")


def _fold(s) -> str:
    """Lower case, accents off, punctuation kept (the amounts in notes use '.' as thousands)."""
    return unicodedata.normalize("NFD", str(s).lower().replace("đ", "d")).encode("ascii", "ignore").decode()


def _note_amount(num, unit):
    from datamate.norm.values import parse_money
    return parse_money(num + {"k": "k", "nghin": "k", "ngan": "k", "tr": "tr"}.get(unit or "", ""))


def _left_from_note(row):
    """Debt still open at the end of the data from the order's note (a debt order's note says what was paid or what is left, e.g.
    "ghi nợ 79k, đã trả đủ" = 0, "đưa trước 100k, còn thiếu 50 nghìn" = 50000); NaN if the note says nothing we can read."""
    t = _fold(row["note"]).strip(" ,.") if pd.notna(row.get("note")) else ""
    if NOTE_PAID.search(t):
        return 0.0
    if m := NOTE_LEFT.search(t):
        return _note_amount(m[1], m[2])
    if m := NOTE_PREPAID.search(t):
        return float(row["order_total"]) - _note_amount(m[1], m[2])
    if NOTE_ALL.search(t):
        return float(row["order_total"])
    return float("nan")


def _debt_at(c, x):
    d = _debt_orders(c)
    d = d[d["d"] <= pd.Timestamp(x)]
    p = _paid(c)
    if "order_total" not in d and not ("debt_left" in d and p is None):
        raise ExecError("orders without a total to take the paid money from")
    if p is None:
        if c.dend is None or pd.Timestamp(x) < c.dend:
            raise ExecError("no payments table to replay debt before the last day of data")
        if "debt_left" in d:
            return d.assign(left=d["debt_left"].fillna(0))
        if "paid" in d:  # the order carries what the customer paid: unpaid part of the order total (§4)
            if d["paid"].isna().any():
                raise ExecError("orders without a paid amount")
            return d.assign(left=d["order_total"] - d["paid"])
        if "note" in d and "pmc" in d:  # debt orders carry their state in the note; other methods are settled
            left = d.apply(lambda r: _left_from_note(r) if r["pmc"] == "debt" else 0.0, axis=1)
            if left.isna().any():
                raise ExecError(f"{int(left.isna().sum())} debt orders whose note does not say what is left")
            return d.assign(left=left)
        raise ExecError("no payments table, paid or debt column to find the debt")
    paid = p[p["pd"] <= pd.Timestamp(x)].groupby("order_id")["pay_amount"].sum()
    # float sums of payments leave residues like 1e-10 on a settled order: money is counted to the đồng, not below
    d = d.assign(left=(d["order_total"] - d["order_id"].map(paid).fillna(0)).round(6))
    return d


def _open_debt(c, d, where, x):
    """Open-debt orders (left > 0) at end of day x, filtered by `debt_age` clauses (days from the order date, rulebook §4) and the other where."""
    d = d[d["left"] > 0]
    for w in where:
        if w["field"] == "debt_age":
            age = (pd.Timestamp(x) - d["d"]).dt.days
            op, v = w.get("op", "eq"), w["value"]
            d = d[age.isin(v) if op == "in" else {"eq": age == v, "gt": age > v, "gte": age >= v, "lt": age < v, "lte": age <= v}[op]]
    return d[c.mask(d, [w for w in where if w["field"] != "debt_age"], False)]


def m_debt_left(c, a, where, rng, by):
    x = rng[1]
    c.span((None, x))
    d = _open_debt(c, _debt_at(c, x), where, x)
    return _agg(d, c.key(d, by) if by else None, "left", "sum")


def m_debt_age(c, a, where, rng, by):
    x = rng[1]
    d = _open_debt(c, _debt_at(c, x), where, x)
    d = d.assign(age=(pd.Timestamp(x) - d["d"]).dt.days)
    agg = a.get("agg", "max")
    if not len(d):
        raise ExecError("no open debt")
    if not by:
        return float(getattr(d["age"], agg)())
    g = d.assign(_k=c.key(d, by)).dropna(subset=["_k"]).groupby("_k")["age"]
    return getattr(g, agg)().astype(float).to_dict()


def _debt_orders_all(c):
    O = c.O
    if "pmc" in O:
        deb = O["pmc"] == "debt"
    elif "debt_terms" in c.T:
        deb = O["order_id"].isin(set(c.T["debt_terms"]["order_id"]))
    else:
        c.no_data("no debt records")
    return O[deb & (O["status"] != "cancelled") & (O["d"] <= c.asof_ts)]


def m_debt_added(c, a, where, rng, by):
    p = _paid(c)
    if p is None:
        raise ExecError("no payments table")
    d = _debt_orders_all(c)
    s, e = rng
    d = d[(d["d"] >= pd.Timestamp(s)) & (d["d"] <= pd.Timestamp(min(e, c.as_of)))] if s is not None else d
    d = d[c.mask(d, where, False)]
    same = p.merge(d[["order_id", "d"]], on="order_id")
    same = same[same["pd"] == same["d"]].groupby("order_id")["pay_amount"].sum()
    d = d.assign(add=d["order_total"] - d["order_id"].map(same).fillna(0))
    return _agg(d, c.key(d, by) if by else None, "add", "sum")


def m_debt_collected(c, a, where, rng, by):
    p = _paid(c)
    if p is None:
        raise ExecError("no payments table")
    d = _debt_orders_all(c)
    d = d[c.mask(d, where, False)]
    x = p.merge(d, on="order_id", suffixes=("", "_o"))
    s, e = rng
    x = x[(x["pd"] > x["d"]) & (x["pd"] <= pd.Timestamp(min(e, c.as_of)))]
    if s is not None:
        x = x[x["pd"] >= pd.Timestamp(s)]
    return _agg(x, c.key(x, by) if by else None, "pay_amount", "sum")


# ---- general shop measures (no industry): discounts, refunds, expenses, basket, customer recency ------------------------
def _add(parts):
    if not parts:
        return 0.0
    if isinstance(parts[0], dict):
        out = {}
        for p in parts:
            for k, v in p.items():
                out[k] = out.get(k, 0.0) + v
        return out
    return float(sum(parts))


def m_discount_total(c, a, where, rng, by):
    """Discount money of counted orders, positive: line discounts (line amounts are after them, §1 Doanh thu một đơn) plus
    whole-order discounts (not taken off revenue). An item filter or `by` item keeps line discounts only."""
    has_l, has_o = "line_discount" in c.L if c.L is not None else False, "order_discount" in c.O
    if not (has_l or has_o):
        c.no_data("shop does not record discounts")
    c.span(rng)
    parts, item_level = [], any(w["field"] in LINE_FIELDS for w in where) or by in {"item", "item_group", "brand", "model_line"}
    if has_l:
        fr = c.lines(where, rng)
        parts.append(_agg(fr.assign(_v=fr["line_discount"].fillna(0).abs()), c.key(fr, by) if by else None, "_v", "sum"))
    if has_o and not item_level:
        fr = c.orders(where, rng, COUNTED)
        parts.append(_agg(fr.assign(_v=fr["order_discount"].fillna(0).abs()), c.key(fr, by) if by else None, "_v", "sum"))
    if not parts:
        raise ExecError("order discounts cannot be split by item")
    return _add(parts)


def m_refund_total(c, a, where, rng, by):
    """Money handed back to customers for returned goods, by the date of the order it belongs to (§1 Đơn thuộc kỳ nào)."""
    rf = c.T.get("refunds")
    if rf is None or not {"refund_amount", "order_id"} <= set(rf):
        c.no_data("shop does not record refunds")
    if any(w["field"] in LINE_FIELDS for w in where) or by in {"item", "item_group", "brand", "model_line"}:
        raise ExecError("refunds are recorded per order, not per item")
    c.span(rng)
    back = rf.groupby("order_id")["refund_amount"].sum().abs().rename("_v").reset_index()
    fr = c.orders(where, rng).merge(back, on="order_id")
    return _agg(fr, c.key(fr, by) if by else None, "_v", "sum")


def _expense_category(ex):
    """The expense book's category column: expense_group, else its text column with the fewest values (2..50), source
    columns aside (a book whose "Mục" column the role mapping read as a note)."""
    if "expense_group" in ex:
        return "expense_group"
    cols = [(int(ex[k].nunique()), k) for k in ex.columns
            if ex[k].dtype == object and not str(k).startswith("source_") and 2 <= ex[k].nunique() <= 50]
    return min(cols)[1] if cols else None


def m_expense_total(c, a, where, rng, by):
    """Money of the expense book dated in the period (the book §5 Lãi ròng subtracts); `where` / `by` expense_group = its
    category ("tiền điện", "mặt bằng")."""
    ex = c.T.get("expenses")
    if ex is None or not {"expense_amount", "expense_date"} <= set(ex):
        c.no_data("shop does not record expenses")
    if any(w["field"] != "expense_group" for w in where) or by not in {None, "day", "week", "month", "expense_group"}:
        raise ExecError("expense_total takes where / by expense_group and by day / week / month only")
    cat = _expense_category(ex)
    if (where or by == "expense_group") and cat is None:
        c.no_data("expense book has no category column")
    d = ex["expense_date"].dt.normalize()
    if not d.notna().any():
        raise ExecError("expense lines without dates")
    c.span(rng, (d.min().date(), d.max().date()))
    s, e = rng
    m = d.notna() & (d <= c.asof_ts)
    if s is not None:
        m &= d >= pd.Timestamp(s)
    if e is not None:
        m &= d <= pd.Timestamp(min(e, c.as_of))
    fr = ex[m].assign(d=d[m])
    for w in where:
        vals = w["value"] if w.get("op") == "in" else [w["value"]]
        ok = set().union(*[c._match_words(x, fr[cat].dropna().unique(), "expense category") for x in vals])
        fr = fr[fr[cat].isin(ok)]
    kcol = None if not by else (fr[cat] if by == "expense_group" else c.key(fr, by))
    return _agg(fr, kcol, "expense_amount", "sum")


def m_items_per_order(c, a, where, rng, by):
    """Average quantity (base units, service lines out) per counted order: "trung bình mỗi đơn mua mấy món / mấy ly"."""
    return _divide(m_qty(c, {}, where, rng, by), m_order_count(c, {}, where, rng, by))


def m_distinct_items(c, a, where, rng, by):
    """Number of different items sold in counted orders of the period (service lines out)."""
    if c.no_items:
        c.no_data("shop does not record order lines")
    c.span(rng)
    fr = c.lines(where, rng)
    fr = fr[~fr["service"] & (fr["qty"].fillna(0) > 0)]
    return _agg(fr, c.key(fr, by) if by else None, "ik", "nunique")


def _customer_orders(c, where, rng):
    if not c.has_cust:
        c.no_data("shop does not record customers")
    fr = c.orders(where, rng, COUNTED)
    return fr[fr["ckey"].notna()]


def _first_order_day(c):
    o = c.O[c.O["status"].isin(COUNTED) & c.O["ckey"].notna() & (c.O["d"] <= c.asof_ts)]
    return o.groupby("ckey")["d"].min()


def m_new_customers(c, a, where, rng, by):
    """Customers whose first counted order in all the data falls in the period (walk-in orders have no customer, §3)."""
    c.span(rng)
    fr = _customer_orders(c, where, rng)
    fr = fr[fr["d"] == fr["ckey"].map(_first_order_day(c))]
    return _agg(fr, c.key(fr, by) if by else None, "ckey", "nunique")


def m_returning_customers(c, a, where, rng, by):
    """Customers with a counted order in the period who had bought before the period ("khách quay lại", "khách cũ")."""
    c.span(rng)
    if rng[0] is None:
        raise ExecError("returning_customers needs a period with a start")
    fr = _customer_orders(c, where, rng)
    fr = fr[fr["ckey"].map(_first_order_day(c)) < pd.Timestamp(rng[0])]
    return _agg(fr, c.key(fr, by) if by else None, "ckey", "nunique")


def m_inactive_customers(c, a, where, rng, by):
    """Customers who have bought but have no counted order in the last `args.n` days up to the period end (today by
    default): "khách lâu không quay lại". `by: customer` -> {customer: days since the last order}."""
    n = a.get("n")
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        raise ExecError("inactive_customers needs args.n (days)")
    if by not in {None, "customer"}:
        raise ExecError("inactive_customers takes by customer only")
    end = pd.Timestamp(min(rng[1], c.as_of)) if rng[1] is not None else c.asof_ts
    fr = _customer_orders(c, where, (None, None))
    last = fr[fr["d"] <= end].groupby("ckey")["d"].max()
    days = (end.normalize() - last.dt.normalize()).dt.days
    out = days[days >= n]
    return out.astype(float).to_dict() if by else len(out)


def _raw_table(c, name):
    if name not in c.raw:
        hit = [k for k in c.raw if k.split("|")[-1] == name or k.split("|")[0] == name]  # a bare sheet or file name, when unique
        if len(hit) > 1 and any(set(hit) == set(b) for b in OS.books(c.raw).values()):
            hit = hit[:1]  # the file name of a monthly book: the book (every sheet, below)
        if len(hit) != 1:
            raise ExecError(f"raw: no table {name!r}; tables: {sorted(c.raw)[:12]}")
        name = hit[0]
    return {**_with_siblings(c, name), "namer": c.__dict__.get("namer")}


def _with_siblings(c, name):
    """A sheet of a book kept as one sheet per month (same file, same header) stands for the whole book: the rows of every
    such sheet, so a period beyond the named month still finds its rows (the date filter keeps the period)."""
    cache = c.__dict__.setdefault("_raw_books", {})
    if name not in cache:
        t = c.raw[name]
        cols = [str(x) for x in t["df"].columns]
        sib = [v for k, v in sorted(c.raw.items()) if v["file"] == t["file"] and [str(x) for x in v["df"].columns] == cols
               and re.sub(r"\d+", "#", str(v["sheet"])) == re.sub(r"\d+", "#", str(t["sheet"]))]
        if len(sib) < 2:
            cache[name] = t
        else:
            years = {v.get("year") for v in sib}
            cache[name] = {**t, "df": pd.concat([v["df"] for v in sib], ignore_index=True), "year": t.get("year") if len(years) == 1 else None}
    return cache[name]


def _raw_name(t, name):
    cols = {str(x): x for x in t["df"].columns}
    if name not in cols:
        folded = {OS.text_key(x): x for x in cols}
        if OS.text_key(name) not in folded:
            raise ExecError(f"raw: no column {name!r} in {t['file']}|{t['sheet']}; columns: {list(cols)[:20]}")
        name = folded[OS.text_key(name)]
    return cols[name]


CLOCK = re.compile(r"(\d{1,2})\s*[:hg]\s*(\d{2})?(?::(\d{2}))?")


def _clock(v):
    """A time of day as hours after midnight: '19:15', '7h30', '21:45:00', a datetime / time, an Excel day fraction."""
    if v is None or (isinstance(v, float) and v != v):
        return None
    if isinstance(v, (dt.datetime, dt.time, pd.Timestamp)):
        return v.hour + v.minute / 60 + v.second / 3600
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v) * 24 if 0 <= v < 1 else None
    m = CLOCK.fullmatch(str(v).strip().lower())
    if not m or int(m[1]) > 24 or int(m[2] or 0) > 59:
        return None
    return int(m[1]) + int(m[2] or 0) / 60 + int(m[3] or 0) / 3600


def _raw_col(t, name, kind=None):
    s = t["df"][_raw_name(t, name)]
    kind = kind or OS.col_type(s, t["year"])
    v = OS.typed(s, kind, t["year"])
    if kind == "str" and t.get("namer") and v.notna().any():
        # a column of staff call names ("A.Đức", "a Đức", "Đức") is one person per full name of the staff list
        full = v.map(lambda x: None if x is None else t["namer"](x))
        if full[v.notna()].notna().mean() >= OS.TYPE_SHARE:
            v = full.where(full.notna(), v)
            v.attrs["namer"] = t["namer"]  # a filter value written as a call name names the same person
    return v, kind


def _join_side(c, name):
    """A join target: an open table as loaded, or a canonical table (orders, lines, payments ...) with its role columns."""
    try:
        return _raw_table(c, name)
    except ExecError:
        if name in c.T and isinstance(c.T[name], pd.DataFrame):
            return {"df": c.T[name], "file": name, "sheet": None, "year": None}
        raise


def _raw_bring(c, t, j):
    """The rows of `t` with columns of another table read off the row its key matches (the commission % of the row's
    staff, the vehicle type of the row's plate); a key naming several different values there refuses."""
    o = _join_side(c, j["table"])
    pairs = j["on"] if isinstance(j["on"][0], list) else [j["on"]]
    key = lambda tab, cols: list(zip(*[_raw_col(tab, x)[0].map(lambda v: OS.text_key(v) if isinstance(v, str) else v) for x in cols], strict=True))  # noqa: E731
    lk, ok = key(t, [p[0] for p in pairs]), key(o, [p[1] for p in pairs])
    df = t["df"].copy()
    for b in [j["bring"]] if isinstance(j["bring"], str) else j["bring"]:
        col = o["df"][_raw_name(o, b)]
        look = {}
        for k, v in zip(ok, col, strict=True):
            if any(x is None or x != x for x in k) or v is None or v != v:
                continue
            if k in look and look[k] != v:
                raise ExecError(f"raw join bring: {b!r} has several values for one key of {j['table']!r}")
            look[k] = v
        name = b if b not in df.columns else f"{j['table']}|{b}"
        df[name] = [look.get(k) for k in lk]
    return {**t, "df": df}


def _raw_join(c, t, j, rng):
    """Rows of `t` whose key is (how inner) / is not (how anti) among the rows of j.table that pass j.filters and, with
    j.date_column, the spec's period: a row defined through another book (a repayment of a credit sale, the returns of an
    order placed in the period)."""
    o = _join_side(c, j["table"])
    pairs = j["on"] if isinstance(j["on"][0], list) else [j["on"]]
    okeep = pd.Series(True, index=o["df"].index)
    for f in j.get("filters") or []:
        col, kind = _raw_col(o, f["column"])
        okeep &= _raw_cmp(col, kind, f.get("op", "eq"), f["value"])
    if j.get("date_column"):
        d, _ = _raw_col(o, j["date_column"], "date")
        s, e = rng
        okeep &= d.notna() & (d.dt.date <= c.as_of)
        if s is not None:
            okeep &= d.dt.date >= s
        if e is not None:
            okeep &= d.dt.date <= e

    def keys(side, cols):
        parts = [_raw_col(side, x, "str")[0] for x in cols]
        return pd.Series([None if any(v is None or v != v for v in xs) else tuple(OS.text_key(v) for v in xs) for xs in zip(*parts)],
                         index=side["df"].index, dtype=object)

    left, right = keys(t, [p[0] for p in pairs]), keys(o, [p[1] for p in pairs])
    members = set(right[okeep].dropna())
    if not members and j.get("how", "inner") == "inner":
        raise ExecError(f"raw join: no row of {j['table']!r} passes its filters")
    hit = left.map(lambda k: k is not None and k in members)
    return hit if j.get("how", "inner") == "inner" else left.notna() & ~hit


def _raw_cmp(col, kind, op, value):
    if op in {"eq", "ne", "in"} and kind == "str":
        want = {OS.text_key(v) for v in (value if isinstance(value, list) else [value])}
        m = col.map(lambda v: v is not None and OS.text_key(v) in want)
        return ~m if op == "ne" else m
    if op == "contains":
        w = OS.text_key(value)
        return col.map(lambda v: v is not None and w in OS.text_key(v))
    if op == "not_contains":  # blank cells hold no text: they pass
        w = OS.text_key(value)
        return col.map(lambda v: v is None or v != v or w not in OS.text_key(v))
    vals = value if isinstance(value, list) else [value]
    conv = (lambda v: OS._date(v)) if kind == "date" else (lambda v: OS._num(v)) if kind == "num" else (lambda v: v)
    vals = [conv(v) for v in vals]
    if any(v is None for v in vals):
        raise ExecError(f"raw: filter value {value!r} is not a {kind}")
    f = {"eq": lambda: col.isin(vals), "in": lambda: col.isin(vals), "ne": lambda: ~col.isin(vals), "gt": lambda: col > vals[0],
         "gte": lambda: col >= vals[0], "lt": lambda: col < vals[0], "lte": lambda: col <= vals[0]}[op]
    return f().fillna(False).astype(bool)


def _raw_word_match(col, value):
    """A category written with a word every value carries ('Gói năm', 'Gói quý'): an asked value matching no cell names the
    one category it is a whole word of; no match when it is a word of several, or the column is free text."""
    cats = {OS.text_key(v) for v in col.dropna().unique()}
    none = pd.Series(False, index=col.index)
    if len(cats) > 30:
        return none
    keep = set()
    for w in value if isinstance(value, list) else [value]:
        k = OS.text_key(w)
        hit = [x for x in cats if k and re.search(rf"(?<!\w){re.escape(k)}(?!\w)", x)]
        if len(hit) != 1:
            return none
        keep.add(hit[0])
    return col.map(lambda v: v is not None and OS.text_key(v) in keep)


def m_raw(c, a, where, rng, by):
    """Open schema: a plain aggregate of a table as loaded (original headers). No rulebook rule (status, returns, units)
    applies; filters, the period (on date_column, never after as_of) and the aggregate are exactly what the spec says."""
    t = _raw_table(c, a["table"])
    joins = [a["join"]] if isinstance(a.get("join"), dict) else a.get("join") or []
    for j in joins:
        if j.get("bring"):
            t = _raw_bring(c, t, j)
    keep = pd.Series(True, index=t["df"].index)
    for f in a.get("filters") or []:
        col, kind = _raw_col(t, f["column"])
        if f.get("value_column"):  # row by row against another column of the same row (returned after the due date)
            other, _ = _raw_col(t, f["value_column"], kind)
            op = f.get("op", "eq")
            if kind == "str" and op not in {"eq", "ne"}:
                raise ExecError(f"raw: {f['column']!r} is text: value_column takes eq / ne only")
            try:
                m = {"eq": col == other, "ne": col != other, "gt": col > other, "gte": col >= other, "lt": col < other, "lte": col <= other}[op]
            except TypeError as e:
                raise ExecError(f"raw: cannot compare {f['column']!r} with {f['value_column']!r}") from e
            keep &= m.fillna(False).astype(bool) & col.notna() & other.notna()
            continue
        val = f["value"]
        if col.attrs.get("namer") and f.get("op", "eq") in {"eq", "ne", "in"}:
            val = [col.attrs["namer"](x) or x for x in val] if isinstance(val, list) else col.attrs["namer"](val) or val
        m = _raw_cmp(col, kind, f.get("op", "eq"), val)
        if kind == "str" and f.get("op", "eq") in {"eq", "in"} and not m.any():
            m = _raw_word_match(col, f["value"])
        if kind == "str" and f.get("op", "eq") in {"eq", "in", "contains"} and not m.any():
            raise ExecError(f"raw: filter {f['column']!r} {f.get('op', 'eq')} {f['value']!r} matches no row of the table")  # a misread value, not 0
        keep &= m
    for j in joins:
        keep &= _raw_join(c, t, j, rng)
    agg = a.get("agg", "count")
    if agg == "active":  # rows whose [start, end] holds day D (end blank = still running): members, rentals, contracts on D
        st, _ = _raw_col(t, a["start_column"], "date")
        en = _raw_col(t, a["end_column"], "date")[0] if a.get("end_column") else pd.Series(pd.NaT, index=t["df"].index)
        day = pd.Timestamp(min(rng[1], c.as_of) if rng[1] is not None else c.as_of)
        # end_exclusive: the end is a return / check-out / paid day, after which the row no longer runs on that day
        keep &= st.notna() & (st <= day) & (en.isna() | ((en.dt.normalize() > day) if a.get("end_exclusive") else (en.dt.normalize() >= day)))
        vals = _raw_col(t, a["column"])[0] if a.get("column") else pd.Series(1.0, index=t["df"].index)
        vals = vals[keep]
        if by == "raw":
            g, _ = _raw_col(t, a["group_by"], "str")
            out = {k: float(v.nunique() if a.get("column") else len(v)) for k, v in vals.groupby(g[keep].reindex(vals.index), sort=False)}
            if not out:
                raise ExecError("raw: no rows match")
            return out
        return float(vals.dropna().nunique() if a.get("column") else len(vals))
    if agg == "nights":  # stays [start, end): nights (end day not counted) falling in the period, up to today; with column
        # (a price per night) the sum of price x nights: room nights, room revenue
        st, _ = _raw_col(t, a["start_column"], "date")
        en, _ = _raw_col(t, a["end_column"], "date")
        s0 = pd.Timestamp(rng[0]) if rng[0] is not None else pd.Timestamp.min
        e0 = min(pd.Timestamp(rng[1]) if rng[1] is not None else pd.Timestamp.max, pd.Timestamp(c.as_of))  # last night counted
        lo = st.dt.normalize().where(st.dt.normalize() > s0, s0)
        cap = e0 + pd.Timedelta(days=1)
        en = en.dt.normalize().fillna(cap)  # blank end: still staying, counted to the period end
        hi = en.where(en <= cap, cap)
        n = ((hi - lo).dt.days.clip(lower=0)).where(st.notna())
        if a.get("column"):
            price, pk = _raw_col(t, a["column"])
            if pk != "num":
                raise ExecError(f"raw: {a['column']!r} is not numeric")
            n = n * price
        vals = n
        vals = vals[keep].dropna()
        if by == "raw":
            g, _ = _raw_col(t, a["group_by"], "str")
            out = {k: float(v.sum()) for k, v in vals.groupby(g.reindex(vals.index), sort=False)}
            if not out:
                raise ExecError("raw: no rows match")
            return out
        return float(vals.sum())
    if a.get("date_column"):
        d, _ = _raw_col(t, a["date_column"], "date")
        if d.notna().sum() == 0:
            raise ExecError(f"raw: {a['date_column']!r} holds no dates")
        s, e = rng
        # a deadline column (expiry, due or end date) is a state the shop already knows: its future days count
        keep &= d.notna() & (True if a.get("deadline") else d.dt.date <= c.as_of)
        if s is not None:
            keep &= d.dt.date >= s
        if e is not None:
            keep &= d.dt.date <= e
    elif rng[0] is not None and not any(j.get("date_column") for j in joins):
        raise ExecError("raw: a period needs args.date_column (or a join's date_column)")
    else:  # rows after as_of never count: cut on the table's date column when it has exactly one
        dates = [c for c in t["df"].columns if OS.col_type(t["df"][c], t["year"]) == "date"]
        if len(dates) == 1:
            d = OS.typed(t["df"][dates[0]], "date", t["year"])
            keep &= ~(d.dt.date > c.as_of).fillna(False)
    if agg == "count":
        vals, kind = pd.Series(1.0, index=t["df"].index), "num"
    elif agg == "hours":  # a session from a start to an end time of day (in / out, start / finish): its length in hours;
        # an end before the start ran past midnight
        h0 = t["df"][_raw_name(t, a["start_column"])].map(_clock)
        h1 = t["df"][_raw_name(t, a["end_column"])].map(_clock)
        if h0.notna().mean() < OS.TYPE_SHARE or h1[h0.notna()].notna().sum() == 0:
            raise ExecError(f"raw: {a['start_column']!r} / {a['end_column']!r} hold no times of day")
        vals, kind = ((h1 - h0) % 24).astype(float), "num"
        agg = "sum"
    elif isinstance(a["column"], list):  # nunique over a key of several columns: distinct combinations
        parts = [_raw_col(t, x)[0] for x in a["column"]]
        vals = pd.Series([None if any(v is None or v != v for v in xs) else tuple(OS.text_key(v) for v in xs)
                          for xs in zip(*parts)], index=t["df"].index, dtype=object)
        kind = "key"
    else:
        vals, kind = _raw_col(t, a["column"])
        if a.get("minus_column"):  # row by row column - minus_column (fee - paid = debt; sessions bought - attended = left;
            # two dates: the days between them, returned - due = days late)
            other, k2 = _raw_col(t, a["minus_column"], kind if kind == "date" else None)
            if kind == "date" and k2 == "date":
                vals, kind = (vals.dt.normalize() - other.dt.normalize()).dt.days.astype(float), "num"
            elif kind != "num" or k2 != "num":
                raise ExecError("raw: minus_column needs two numeric (or two date) columns")
            else:
                vals = vals - other.fillna(0)
            if a.get("nonneg"):
                vals = vals.clip(lower=0)
        if a.get("times_column"):  # row by row column x times_column (amount x commission %, qty x unit price)
            other, k2 = _raw_col(t, a["times_column"])
            if kind != "num" or k2 != "num":
                raise ExecError("raw: times_column needs two numeric columns")
            vals = vals * other / (100 if a.get("percent") else 1)
        if a.get("times") is not None:  # a rate the rulebook gives (50.000 đ per day late)
            if kind != "num":
                raise ExecError(f"raw: {a['column']!r} is not numeric")
            vals = vals * float(a["times"])
        if agg in {"sum", "mean"} and kind != "num":
            raise ExecError(f"raw: {a['column']!r} is not numeric")
    vals = vals[keep]
    if agg != "count":
        vals = vals.dropna()

    def one(v):
        if agg == "count":
            return float(len(v))
        if agg == "nunique":
            return float(v.map(lambda x: x if kind != "str" else OS.text_key(x)).nunique())
        if not len(v):
            raise ExecError("raw: no rows match")
        x = getattr(v, agg)()
        return x.date().isoformat() if kind == "date" else float(x)

    if by != "raw":
        return one(vals)
    g, gk = _raw_col(t, a["group_by"])
    if gk == "date":  # one day written several ways ("04/06/2026", "4 thg 6 2026", an Excel serial) is one group
        g = g.dt.date.map(lambda d: None if pd.isna(d) else d.isoformat())
    elif gk != "str":
        g, _ = _raw_col(t, a["group_by"], "str")
    g = g[keep].reindex(vals.index)
    out = {k: one(v) for k, v in vals.groupby(g, sort=False)}
    if not out:
        raise ExecError("raw: no rows match")
    return _raw_labels(c, t, out)


def _raw_labels(c, t, out):
    """Groups keyed by a code of another table (a child's id, a route code, a menu code) answer with that table's name for
    the code: the one other table whose unique key column holds every group key, and its name column (a text column, one
    name per key, longer than the codes, headed "tên ..." when several qualify). Groups already named stay as they are."""
    keys = {OS.text_key(k): k for k in out}
    if not keys or any(" " in k for k in keys):  # names, not codes
        return out
    found = []
    for name, o in c.raw.items():
        if o is t or o["file"] == t["file"]:
            continue
        df = o["df"]
        for kc in df.columns:
            kv = df[kc].map(lambda v: None if _empty_cell(v) else OS.text_key(v))
            if kv.dropna().duplicated().any() or not set(keys) <= set(kv.dropna()):
                continue
            for nc in df.columns:
                if nc == kc:
                    continue
                nv = df[nc].map(lambda v: None if _empty_cell(v) else str(v).strip())
                if nv[kv.notna()].isna().any() or not all(isinstance(v, str) and re.search(r"[^\W\d_]", v) for v in nv.dropna()):
                    continue
                if nv.dropna().str.len().mean() <= kv.dropna().str.len().mean() or nv.dropna().duplicated().any():
                    continue
                found.append((not _plain(str(nc)).startswith("ten"), name, dict(zip(kv, nv, strict=True))))
    if len({f[1] for f in found}) != 1:  # no catalogue, or several tables claim the codes
        return out
    look = min(found, key=lambda f: f[0])[2]
    return {look[OS.text_key(k)]: v for k, v in out.items()}


def _empty_cell(v):
    return v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and not v.strip())


MEASURE_FN = {k[2:]: v for k, v in globals().items() if k.startswith("m_")}
ORDER_ONLY_STOCK = {"stock", "stock_big", "stock_value", "debt_left", "debt_age", "expiring_value", "expiring_lots", "expiring_items", "nearest_expiry"}


def _value(c, spec, rng, where=None, extra_universe=None):
    m = spec["measure"]
    where = spec.get("where") if where is None else where
    v = MEASURE_FN[m](c, spec.get("args") or {}, where or [], rng, spec.get("by"))
    if v == 0 and not spec.get("by") and m in ZERO_CHECKED and any(w["field"] in NAMED_FIELDS for w in where or []) \
            and MEASURE_FN[m](c, spec.get("args") or {}, where or [], (None, None), None) == 0:
        raise ExecError("filter matches no sales in any period")  # a named filter that never sells is a misread, not a 0
    if (spec.get("args") or {}).get("per_day"):  # average per calendar day of the period (days without orders included), weekday X days only when filtered
        if spec.get("by"):
            raise ExecError("per_day with by is not supported")
        s, e = rng
        days = pd.date_range(s if s is not None else c.dmin, min(e, c.as_of) if e is not None else c.as_of)
        for w in where or []:
            if w["field"] == "weekday":
                days = days[(days.day_of_week + 1).isin([int(x) for x in (w["value"] if w.get("op") == "in" else [w["value"]])])]
        v = _divide(v, len(days))
    return v


def _rng(c, spec, period=None):
    p = period or spec.get("period")
    if p is None:
        if spec["measure"] in ORDER_ONLY_STOCK or spec["measure"] == "raw":
            p = {"kind": "until", "date": c.as_of.isoformat()}
        else:
            raise ExecError("period required")
    return P.resolve(p, c.as_of, c.cal)


def _sort(items, order="desc"):
    """items: {key: value}; rank by value, ties by key ascending (rulebook §9)."""
    sgn = -1 if order == "desc" else 1
    return sorted(items.items(), key=lambda kv: (sgn * kv[1], str(kv[0])))


def _having(vals, h):
    op = {"eq": lambda a, b: a == b, "gt": lambda a, b: a > b, "gte": lambda a, b: a >= b, "lt": lambda a, b: a < b,
          "lte": lambda a, b: a <= b}[h.get("op", "eq")]
    return {k: v for k, v in vals.items() if op(v, h["value"])}


def _fmt_value(spec, v):
    t, m = spec["type"], spec["measure"]
    if spec.get("_pct"):
        return _num(v, 2)
    if t == "boolean":
        return bool(v)
    if t == "percent":
        return _num(v, 2)
    if isinstance(v, (list, str)) or m == "nearest_expiry":
        return v
    if m == "raw":
        return _num(v, 0) if abs(v) >= 1000 and (spec.get("args") or {}).get("agg") in {"sum", "mean"} else (int(v) if float(v).is_integer() else _num(v, 2))
    if m in MONEY or (spec.get("compare") or {}).get("kind") == "diff" and m in MONEY:
        return _num(v, 0)
    if m in {"order_count", "status_count", "customer_count", "delivery_batches", "active_days", "import_count", "plate_count", "repeat_plates", "new_members", "overdue_customers", "expiring_lots"} and not (spec.get("args") or {}).get("per_day"):
        return round(v)
    if m in {"cancel_rate", "price_effect", "warranty_rate"}:
        return _num(v, 2)
    return int(v) if float(v).is_integer() else _num(v, 2)


def _leaf(c, spec):
    validate(spec)
    if spec["measure"] in RULE_MEASURES:
        return _rule_leaf(c, spec)
    cmp = spec.get("compare")
    rng = None if (cmp and cmp["kind"] == "trend") or spec["measure"] == "price_effect" else _rng(c, spec)
    by = spec.get("by")
    if cmp:
        return _compare(c, spec, cmp, rng)
    v = _value(c, spec, rng)
    if not by:
        return _fmt_value(spec, v)
    h = spec.get("having")
    share = (spec.get("pick") or {}).get("output") == "share"
    if (h and not share) or (spec.get("args") or {}).get("sold_before"):  # share: only groups with a row, no catalog zero-fill
        v = _universe(c, spec, v, rng)
    if share:  # percent of the groups with a row in the period that meet `having`
        if not v:
            raise ExecError("share of no groups")
        return _num(len(_having(v, h)) * 100 / len(v), 2)
    if h:
        v = _having(v, h)
    return _group_out(c, spec, v)


def _rule_leaf(c, spec):
    """A measure compiled from this split's rulebook (datamate.rulec): runs in the sandbox for the period; abstains (ExecError)
    where it was not verified, on 0, and on an out-of-range value."""
    from datamate import rulec
    s, e = _rng(c, spec)
    try:
        _, v = rulec.value(spec["measure"], c.biz, s, min(e, c.as_of) if e is not None else c.as_of)
    except rulec.RuleError as x:
        raise ExecError(str(x)) from x
    return v


def _universe(c, spec, v, rng):
    """Zero-fill by=item values over the items sold before the period (args.sold_before) or the whole catalog."""
    if spec["by"] != "item":
        return v
    if (spec.get("args") or {}).get("sold_before"):
        prior = c.lines([], (None, rng[0] - dt.timedelta(1)))
        keys = set(prior.loc[~prior["service"], "ik"])
    else:
        keys = set(c.item_name)
    return {k: v.get(k, 0.0) for k in keys}


def _group_out(c, spec, v):
    by, pick, t = spec["by"], spec.get("pick") or {}, spec["type"]
    if pick.get("output") == "count":
        return len(v)
    ranked = _sort(v, pick.get("order", "desc"))
    k = pick.get("k", 1 if t in {"string", "date", "number", "percent"} else len(ranked))
    ranked = ranked[:k]
    if not ranked:
        raise ExecError("empty group result")
    out = pick.get("output")
    if out is None:
        out = {"table": "table", "list": "key", "number": "value", "percent": "value"}.get(t, "key")
    if out == "key":
        keys = [c.label(by, x) for x, _ in ranked]
        return keys if t == "list" or k > 1 else keys[0]
    if out == "value":
        vals = [_fmt_value({**spec, "type": "number" if t != "percent" else t}, x) for _, x in ranked]
        return vals if t == "list" or k > 1 else vals[0]
    ft = {**spec, "type": "number"}
    return {"columns": [by, spec["measure"]], "rows": [[c.label(by, x), _fmt_value(ft, y)] for x, y in ranked]}


def _compare(c, spec, cmp, rng):
    kind = cmp["kind"]
    if spec.get("by") and kind != "trend":
        return _compare_by(c, spec, cmp, rng)
    if kind == "trend":
        s0 = {**spec, "by": None}  # by only names the unit of the periods
        if "periods" in cmp:
            rngs = [P.resolve(p, c.as_of, c.cal) for p in cmp["periods"]]
        else:
            lo, hi = P.resolve(spec["period"], c.as_of, c.cal)
            if lo is None:
                raise ExecError("trend over an open period")
            step = {"day": pd.offsets.Day(), "week": pd.offsets.Week(weekday=0), "month": pd.offsets.MonthBegin()}[spec["by"]]
            starts = [lo]
            while (nx := (pd.Timestamp(starts[-1]) + step).date()) <= hi:
                starts.append(nx)
            rngs = [(b, e - dt.timedelta(1)) for b, e in itertools.pairwise(starts + [hi + dt.timedelta(1)])]
            if len(rngs) < 2:
                raise ExecError("trend needs at least two periods")
        vals = [_value(c, s0, r) for r in rngs]
        pairs = list(itertools.pairwise(vals))
        return all(b > a for a, b in pairs) if cmp["direction"] == "increasing" else all(b < a for a, b in pairs)
    cur = _value(c, spec, rng)
    if kind in {"pct_change", "diff"}:
        vs = cmp.get("vs", "previous")
        prng = P.previous(spec["period"], c.as_of, c.cal) if vs == "previous" else (
            P.last_year(spec["period"], c.as_of, c.cal) if vs == "same_period_last_year" else P.resolve(vs, c.as_of, c.cal))
        base = _value(c, spec, prng)
        if kind == "diff":
            return _fmt_value(spec, cur - base)
        return _num(_divide((cur - base) * 100, base), 2)
    if kind == "share":
        def key(ws):
            ws = [ws] if isinstance(ws, dict) else (ws or [])
            return sorted(repr(sorted(w.items())) if isinstance(w, dict) else repr(w) for w in ws)
        if key(spec.get("where")) == key(cmp.get("denom_where")):
            raise ExecError("share with the same filter above and below is 100 by construction")  # a lost filter, not an answer
        den = _value(c, spec, rng, cmp.get("denom_where") or [])
        return _num(_divide(cur * 100, den), 2)
    if kind == "pct_vs":
        fs = {w["field"] for w in cmp["where"]}
        bw = [w for w in spec.get("where") or [] if w["field"] not in fs] + cmp["where"]
        base = _value(c, spec, rng, bw)
        return _num(_divide((cur - base) * 100, base), 2)
    if kind == "gt":
        o = cmp["other"]
        return cur > _value(c, o, _rng(c, o))
    raise ExecError(f"compare {kind}")


def _compare_by(c, spec, cmp, rng):
    """Compare per group: the compared value (change, difference, share, ...) of every group, then having / pick on that value.
    A group missing in the base period counts 0 there, and a zero base gives no value (no percent of nothing). trend / gt have no by-form."""
    kind = cmp["kind"]
    if kind not in {"pct_change", "diff", "share", "pct_vs"}:
        raise ExecError(f"compare {kind} with by is not supported")
    if kind == "share" and not cmp.get("denom_where") and spec["measure"] != "raw":
        raise ExecError("share per group needs denom_where")  # without it every group's share of itself is 100
    if (spec.get("pick") or {}).get("output") in {"count", "share"}:
        raise ExecError("pick count/share of a compared value is ambiguous")  # DEV: share + pick count read as a plain count gave a wrong 223
    if kind == "share" and spec["measure"] == "raw":
        # raw takes no where: the whole is the same aggregate without the group split and without a filter on the grouped
        # column, plus denom_where's column filters, which the part keeps too (a part of the whole)
        a = spec.get("args") or {}
        dw = [w for w in cmp.get("denom_where") or [] if isinstance(w, dict) and "column" in w]
        part = {**a, "filters": (a.get("filters") or []) + dw}
        g = OS.text_key(a.get("group_by", ""))
        if spec["type"] not in {"table", "list"} and not spec.get("pick") and not any(OS.text_key(f["column"]) == g for f in a.get("filters") or []):
            raise ExecError("raw share per group names no group: filter the grouped column or pick")  # else the top group answers
        whole = {k: v for k, v in part.items() if k != "group_by"}
        whole["filters"] = [f for f in part["filters"] if OS.text_key(f["column"]) != g]
        cur = m_raw(c, part, [], rng, "raw")
        den = m_raw(c, whole, [], rng, None)
        v = {k: x * 100 / den for k, x in cur.items()} if den else {}
        if not v:
            raise ExecError("compare by: no group has a base value")
        if h := spec.get("having"):
            v = _having(v, h)
        return _group_out(c, {**spec, "_pct": True}, v)
    cur = _value(c, spec, rng)
    if kind in {"pct_change", "diff"}:
        vs = cmp.get("vs", "previous")
        prng = P.previous(spec["period"], c.as_of, c.cal) if vs == "previous" else (
            P.last_year(spec["period"], c.as_of, c.cal) if vs == "same_period_last_year" else P.resolve(vs, c.as_of, c.cal))
        base = _value(c, spec, prng)
    elif kind == "share":
        base = _value(c, spec, rng, cmp.get("denom_where") or [])
    else:
        fs = {w["field"] for w in cmp["where"]}
        base = _value(c, spec, rng, [w for w in spec.get("where") or [] if w["field"] not in fs] + cmp["where"])
    if kind == "diff":
        v = {k: cur.get(k, 0.0) - base.get(k, 0.0) for k in cur.keys() | base.keys()}
    elif kind == "share":
        v = {k: x * 100 / base[k] for k, x in cur.items() if base.get(k)}
    else:
        v = {k: (cur.get(k, 0.0) - b) * 100 / b for k, b in base.items() if b}
    if not v:
        raise ExecError("compare by: no group has a base value")
    if h := spec.get("having"):
        v = _having(v, h)
    return _group_out(c, {**spec, "_pct": kind != "diff"}, v)


def execute(spec: dict, canon: dict, as_of, calendar=None) -> dict:
    try:
        validate(spec)
        if spec["type"] == "unanswerable":
            return {"type": "unanswerable", "answer": spec.get("reason", "")}
        c = canon.get("_ctx") if isinstance(canon, dict) and canon.get("_ctx_asof") == str(as_of) else None
        if c is None:
            c = Ctx(canon, as_of, calendar)
            if isinstance(canon, dict) and calendar is None:  # canonical() is cached: reuse the Ctx across specs
                canon["_ctx"], canon["_ctx_asof"] = c, str(as_of)
        return _top(c, spec)
    except Unanswerable as e:
        return {"type": "unanswerable", "answer": str(e)}


def _top(c, spec):
    if "items" in spec:
        return {"type": "list", "answer": [_top(c, s)["answer"] for s in spec["items"]]}
    if "expr" in spec:
        e = spec["expr"]
        a, b = (_top(c, e[k])["answer"] for k in ("a", "b"))
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (a, b)):
            raise ExecError("expr parts must be numbers")
        if b == 0 and e["op"] in {"div", "pct_change"}:
            raise ExecError("expr: division by zero")
        v = {"div": lambda: a / b * (100 if spec["type"] == "percent" else 1), "sub": lambda: a - b, "add": lambda: a + b,
             "pct_change": lambda: 100 * (a - b) / b}[e["op"]]()
        dp = spec.get("dp", 2 if spec["type"] == "percent" else 0)
        return {"type": spec["type"], "answer": _num(v, dp)}
    ans = _leaf(c, spec)
    t = spec["type"]
    if t == "number" and isinstance(ans, list) and ans and all(isinstance(x, str) for x in ans) and not spec.get("pick"):
        ans = len(ans)  # "có mấy mặt hàng sắp hết hạn": a number asked of a list of names is how many there are
    if t == "table" and not isinstance(ans, dict):  # e.g. type table + pick: a bare list would crash the sample comparison and the whole run
        raise ExecError("a table answer needs by and no pick")
    if t == "string" and spec.get("by") in {"day", "week", "month"} and (spec.get("pick") or {}).get("output", "key") == "key" \
            and not spec.get("compare"):
        t = "date"  # a picked day/week/month is a date answer (score: exact string)
    if t == "date" and spec.get("by") and spec.get("by") not in {"day", "week", "month"} and (spec.get("pick") or {}).get("output", "key") == "key":
        t = "string"  # a picked entity is a string, not a date
    if spec.get("by") == "raw" and t in {"string", "date"} and isinstance(ans, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", ans):
        t = "date"  # a raw group keyed by a date column picks a day
    return {"type": t, "answer": ans}
