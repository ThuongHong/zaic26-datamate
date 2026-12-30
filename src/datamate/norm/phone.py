"""Phone-shop side books (README Quy ước): sổ thu máy cũ, sổ nợ, sổ góp, sổ bảo hành.

A sheet is one of these books when it has the columns the README names in bold for it. They join the sales book by the order number (STT)
and become canonical tables: tradeins, payments + debt_terms (debt and instalment orders, so the debt measures see both), instalments +
instal_pay (the schedule), warranty_visits. Rulebook §6 Cửa hàng điện thoại, rows Thu máy cũ, Trả góp, Bảo hành.
"""
import re

import pandas as pd

from datamate.norm import roles as R
from datamate.norm.canon import _id, _parse_col

SIGN = {
    "tradein": {"giá thu", "trừ vào (stt sổ bán)"},
    "debt": {"nợ", "đã trả", "ngày trả"},
    "instal": {"trả trước", "số kỳ", "góp/tháng", "hạn góp (ngày)", "ngày góp", "đã góp"},
    "warranty": {"ngày nhận", "imei", "lỗi", "xử lý"},
}
STT = re.compile(r"\bstt\s*(\d+)", re.IGNORECASE)


def kind(df) -> str | None:
    cols = {R.norm(c) for c in df.columns}
    return next((k for k, s in SIGN.items() if {R.norm(x) for x in s} <= cols), None)


def _col(df, name):
    return next(c for c in df.columns if R.norm(c) == R.norm(name))


def _money(df, name):
    return _parse_col(df[_col(df, name)], "pay_amount", None)[0]


def _date(df, name):
    return _parse_col(df[_col(df, name)], "paid_at", None)[0]


def _num(df, name):
    return _parse_col(df[_col(df, name)], "qty", None)[0]


def _phones(head, t) -> dict:
    """order_id -> (book name, digits of the book's SĐT) for that order (rows without a phone left out)."""
    ph = head[_col(t, "SĐT")].map(lambda v: re.sub(r"\D", "", str(v)) if pd.notna(v) else "")
    nm = head[_col(t, "Khách")] if "khách" in {R.norm(c) for c in t} else pd.Series([None] * len(head), index=head.index)
    return {o: (n if pd.notna(n) and str(n).strip() else None, p) for o, n, p in zip(head["order_id"], nm, ph, strict=True)
            if o is not None and len(p) >= 8}


def _sale_payments(orders, unpaid) -> pd.DataFrame:
    """What the customer paid at the sale: the whole order total less the part left unpaid (debt or instalments)."""
    o = orders.dropna(subset=["order_total", "ordered_at"]).drop_duplicates("order_id")
    return pd.DataFrame({"order_id": o["order_id"], "paid_at": o["ordered_at"],
                         "pay_amount": o["order_total"] - o["order_id"].map(unpaid).fillna(0)})


def attach(tables: dict, books: list, orders: pd.DataFrame, problems: list) -> None:
    """books: [(kind, raw DataFrame)]. Adds the canonical tables and orders["tradein"] in place."""
    by_kind: dict[str, list] = {}
    for k, df in books:
        by_kind.setdefault(k, []).append(df)
    if "tradein" in by_kind:
        t = pd.concat(by_kind["tradein"], ignore_index=True)
        ti = pd.DataFrame({"order_id": t[_col(t, "Trừ vào (STT sổ bán)")].map(_id), "amount": _money(t, "Giá thu"),
                           "device": t[_col(t, "Máy thu")] if "máy thu" in {R.norm(c) for c in t} else None, "imei": t[_col(t, "IMEI")] if "imei" in {R.norm(c) for c in t} else None})
        bad = ti["order_id"].isna() | ti["amount"].isna()
        if bad.any():
            problems.append({"problem": "trade-in row without order number or amount", "n": int(bad.sum())})
        ti = ti[~bad]
        miss = ~ti["order_id"].isin(set(orders["order_id"]))
        if miss.any():
            problems.append({"problem": "trade-in order not in the sales book", "n": int(miss.sum())})
        tables["tradeins"] = ti
        orders["tradein"] = orders["order_id"].map(ti.groupby("order_id")["amount"].sum())
    unpaid, pays, debt_orders, book_phone = {}, [], set(), {}
    if "debt" in by_kind:
        t = pd.concat(by_kind["debt"], ignore_index=True)
        t["order_id"] = t[_col(t, "Ghi chú")].astype(str).map(lambda v: (m[1] if (m := STT.search(v)) else None))
        t["amt"], t["at"], t["owe"] = _money(t, "Đã trả"), _date(t, "Ngày trả"), _money(t, "Nợ")
        if t["order_id"].isna().any():
            problems.append({"problem": "debt row without STT in the note", "n": int(t["order_id"].isna().sum())})
        t = t.dropna(subset=["order_id"])
        unpaid.update(t.dropna(subset=["owe"]).drop_duplicates("order_id").set_index("order_id")["owe"].to_dict())
        if "sđt" in {R.norm(c) for c in t}:
            book_phone.update(_phones(t.drop_duplicates("order_id"), t))
        pays.append(t.dropna(subset=["amt", "at"])[["order_id", "at", "amt"]])
        debt_orders |= set(t["order_id"])
    if "instal" in by_kind:
        t = pd.concat(by_kind["instal"], ignore_index=True)
        t["order_id"] = t[_col(t, "STT")].map(_id)
        t["amt"], t["at"] = _money(t, "Đã góp"), _date(t, "Ngày góp")
        head = t.dropna(subset=["order_id"]).drop_duplicates("order_id").copy()
        head = head[head[_col(t, "Số kỳ")].notna()]
        sched = pd.DataFrame({"order_id": head["order_id"], "customer_name": head[_col(t, "Khách")], "phone": head[_col(t, "SĐT")].astype(str),
                              "price": _money(head, "Giá"), "prepaid": _money(head, "Trả trước").fillna(0), "n": _num(head, "Số kỳ"),
                              "per": _money(head, "Góp/tháng"), "due_day": _num(head, "Hạn góp (ngày)"), "device": head[_col(t, "Máy")]})
        tables["instalments"] = sched.reset_index(drop=True)
        book_phone.update(_phones(head, t))
        ip = t.dropna(subset=["order_id", "amt", "at"])[["order_id", "at", "amt"]].rename(columns={"at": "paid_at", "amt": "pay_amount"})
        tables["instal_pay"] = ip.reset_index(drop=True)
        unpaid.update((sched["price"] - sched["prepaid"]).groupby(sched["order_id"]).sum().to_dict())
        pays.append(ip.rename(columns={"paid_at": "at", "pay_amount": "amt"}))
        pays.append(pd.DataFrame({"order_id": sched["order_id"], "at": sched["order_id"].map(orders.drop_duplicates("order_id").set_index("order_id")["ordered_at"]),
                                  "amt": sched["prepaid"]}).dropna(subset=["at"]))
        debt_orders |= set(sched["order_id"])
    if debt_orders:
        later = pd.concat(pays, ignore_index=True).rename(columns={"at": "paid_at", "amt": "pay_amount"})
        sale = _sale_payments(orders, unpaid)
        # an instalment sale pays the prepayment (in `pays`), a debt sale pays total - debt: one row per order at the sale date
        inst = set(tables["instalments"]["order_id"]) if "instalments" in tables else set()
        sale = sale[~sale["order_id"].isin(inst)]
        tables["payments"] = pd.concat([sale, later], ignore_index=True)
        tables["debt_terms"] = pd.DataFrame({"order_id": sorted(debt_orders)})
    if book_phone:  # the books join the sales book by STT, name and phone (README): the customer a book gives the order
        orders["book_phone"] = orders["order_id"].map(lambda o: book_phone[o][1] if o in book_phone else None)
        if "customer_name" in orders:  # a debt/instalment order with no customer on the sale: the book names one, so not walk-in
            blank = orders["customer_name"].map(lambda v: not (pd.notna(v) and str(v).strip()))
            named = orders["order_id"].map(lambda o: book_phone[o][0] if o in book_phone else None)
            fill = blank & named.notna()
            if fill.any():
                orders.loc[fill, "customer_name"] = named[fill]
                if "walk_in" in orders:
                    orders.loc[fill, "walk_in"] = False
                problems.append({"problem": "customer from debt/instalment book", "n": int(fill.sum())})
    if "warranty" in by_kind:
        t = pd.concat(by_kind["warranty"], ignore_index=True)
        w = pd.DataFrame({"received_at": _date(t, "Ngày nhận"), "device": t[_col(t, "Máy")], "imei": t[_col(t, "IMEI")].astype(str),
                          "customer_name": t[_col(t, "Khách")]})
        bad = w["received_at"].isna()
        if bad.any():
            problems.append({"problem": "warranty row without a receive date", "n": int(bad.sum())})
        tables["warranty_visits"] = w[~bad].reset_index(drop=True)
