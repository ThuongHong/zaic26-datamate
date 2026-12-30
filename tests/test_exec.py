"""Golden tests of the query-spec executor on small hand-computed canonical tables."""
import datetime as dt
import json
import os
from pathlib import Path

import pandas as pd
import pytest

from datamate.exec import period as P
from datamate.exec.run import ExecError, _sort, execute, round_half_up
from datamate.exec.spec import SpecError, validate

D = pd.Timestamp
AS_OF = "2026-03-18"  # a Wednesday


def make_canon():
    """Orders o1..o9 (+ one after as_of). Prices: A 10000 (cost 6000), B 15000 (cost 9000), C 1000 (cost 400)."""
    rows = [  # order, date, status, customer, group, payment, [(item, qty)]
        ("o1", "2026-02-10", "completed", "KH1", "si", "Tiền mặt", [("A", 2), ("B", 1)]),
        ("o2", "2026-02-10", "cancelled", "KH2", "le", "Tiền mặt", [("A", 1)]),
        ("o3", "2026-03-02", "completed", None, None, "Tiền mặt", [("A", 3)]),
        ("o4", "2026-03-02", "returned", "KH1", "si", "Tiền mặt", [("B", 1)]),
        ("o5", "2026-03-15", "completed", "KH1", "si", "Ghi nợ", [("A", 1), ("B", 2)]),
        ("o6", "2026-03-17", "shipping", "KH2", "le", "Tiền mặt", [("B", 1)]),
        ("o7", "2026-03-18", "completed", "KH2", "le", "Tiền mặt", [("A", 5), ("SVC", 1)]),
        ("o8", "2026-03-20", "completed", "KH1", "si", "Tiền mặt", [("A", 100)]),  # after as_of: ignored
        ("o9", "2026-03-03", "completed", None, None, "Tiền mặt", [("C", 9)]),
    ]
    price = {"A": (10000, 6000, "Item A"), "B": (15000, 9000, "Item B"), "C": (1000, 400, "Item C"), "SVC": (5000, 0, "Phí phục vụ")}
    O, L = [], []
    for oid, d, st, c, g, pm, items in rows:
        O.append({"order_id": oid, "ordered_at": D(d) + pd.Timedelta(hours=9 if oid != "o6" else 15), "status": st, "walk_in": c is None,
                  "customer_id": c, "customer_name": f"name {c}" if c else "Khách lẻ", "customer_group": g, "payment_method": pm,
                  "order_total": sum(price[i][0] * q for i, q in items)})
        for i, q in items:
            L.append({"order_id": oid, "item_id": i, "item_name": price[i][2], "qty": float(q), "qty_base": float(q), "unit": "cái",
                      "unit_price": float(price[i][0]), "amount": float(price[i][0] * q), "cost": float(price[i][1])})
    items = pd.DataFrame([{"item_id": k, "item_name": v[2], "item_group": "g2" if k == "C" else "g1", "base_unit": "cái", "cost": v[1]}
                          for k, v in price.items()])
    cust = pd.DataFrame({"customer_id": ["KH1", "KH2"], "customer_name": ["Nguyen An - 0912345678", "Le Binh"], "customer_group": ["si", "le"]})
    return {"tables": {"orders": pd.DataFrame(O), "lines": pd.DataFrame(L), "items": items, "customers": cust},
            "readme": {"data_end": "2026-03-31"}}


@pytest.fixture(scope="module")
def canon():
    return make_canon()


def run(canon, **spec):
    spec.setdefault("args", {})
    spec.setdefault("type", "number")
    return execute(spec, canon, AS_OF)["answer"]


MAR = {"kind": "month", "month": "2026-03"}
FEB = {"kind": "month", "month": "2026-02"}


def test_revenue_excludes_cancelled_returned_and_future(canon):
    # o3 30000 + o9 9000 + o5 40000 + o6 15000 + o7 55000 (incl. service fee); o4 returned, o8 after as_of
    assert run(canon, measure="revenue", period=MAR) == 149000
    assert run(canon, measure="revenue", period=FEB) == 35000


def test_counts_and_rates(canon):
    assert run(canon, measure="order_count", period=MAR) == 5
    assert run(canon, measure="status_count", period=MAR, args={"status": "returned"}) == 1
    assert run(canon, type="percent", measure="cancel_rate", period=FEB) == 50.0
    assert run(canon, type="percent", measure="cancel_rate", period=MAR) == 0.0
    assert run(canon, measure="customer_count", period=MAR) == 2  # walk-in excluded, KH2 counted once
    assert run(canon, measure="avg_order_value", period=MAR) == 29800


def test_qty_ties_rank_by_code_and_service_fee_not_an_item(canon):
    assert run(canon, measure="qty", period=MAR, where=[{"field": "item", "value": "Item A"}]) == 9
    assert run(canon, type="string", measure="qty", period=MAR, by="item", pick={"k": 1}) == "Item A"  # A=9 ties C=9 -> code A
    assert run(canon, type="list", measure="qty", period=MAR, by="item", pick={"k": 4}) == ["Item A", "Item C", "Item B"]
    assert _sort({"b": 5, "a": 5, "c": 7}) == [("c", 7), ("a", 5), ("b", 5)]


def test_gross_profit_and_unit_price(canon):
    # revenue 149000 - cost (9*6000 + 3*9000 + 9*400 = 84600)
    assert run(canon, measure="gross_profit", period=MAR) == 64400
    # unit price on a day counts every status
    assert run(canon, measure="unit_price", period={"kind": "day", "date": "2026-03-02"}, where=[{"field": "item", "value": "Item B"}]) == 15000


def test_periods(canon):
    assert run(canon, measure="revenue", period={"kind": "this_week"}) == 70000  # Mon 16 .. Wed 18
    assert run(canon, measure="revenue", period={"kind": "last_week"}) == 40000  # Mon 9 .. Sun 15
    assert run(canon, measure="revenue", period={"kind": "today"}) == 55000
    assert run(canon, measure="revenue", period={"kind": "yesterday"}) == 15000
    assert run(canon, measure="revenue", period={"kind": "last_n_days", "n": 3}) == 70000
    assert run(canon, measure="revenue", period={"kind": "ytd"}) == 184000
    assert run(canon, measure="revenue", period={"kind": "quarter", "year": 2026, "q": 1}) == 184000
    assert run(canon, measure="revenue", period={"kind": "range", "from": "2026-03-02", "to": "2026-03-03"}) == 39000


def test_period_resolution_edges():
    t = "2026-03-31"
    assert P.resolve({"kind": "this_week"}, "2026-03-16") == (dt.date(2026, 3, 16), dt.date(2026, 3, 16))  # Monday
    assert P.resolve({"kind": "last_week"}, "2026-03-16") == (dt.date(2026, 3, 9), dt.date(2026, 3, 15))
    assert P.previous({"kind": "this_month"}, t) == (dt.date(2026, 2, 1), dt.date(2026, 2, 28))  # Feb has no 31st
    assert P.previous({"kind": "this_month"}, "2026-03-18") == (dt.date(2026, 2, 1), dt.date(2026, 2, 18))
    assert P.previous({"kind": "month", "month": "2026-01"}, t) == (dt.date(2025, 12, 1), dt.date(2025, 12, 31))
    assert P.previous({"kind": "quarter", "year": 2026, "q": 1}, t) == (dt.date(2025, 10, 1), dt.date(2025, 12, 31))
    assert P.previous({"kind": "last_n_days", "n": 7}, t) == (dt.date(2026, 3, 18), dt.date(2026, 3, 24))
    assert P.resolve({"kind": "month", "month": 5}, "2026-03-18") == (dt.date(2025, 5, 1), dt.date(2025, 5, 31))  # after today -> last year
    assert P.resolve({"kind": "month", "month": 2}, "2026-03-18") == (dt.date(2026, 2, 1), dt.date(2026, 2, 28))
    assert P.resolve({"kind": "quarter", "q": 2}, "2026-03-18") == (dt.date(2025, 4, 1), dt.date(2025, 6, 30))
    assert P.last_year({"kind": "month", "month": "2024-02"}, t) == (dt.date(2023, 2, 1), dt.date(2023, 2, 28))
    assert P.resolve({"kind": "until", "date": "2026-01-05"}, t) == (None, dt.date(2026, 1, 5))


def test_tet_from_calendar():
    cal = pd.DataFrame({"date": pd.to_datetime(["2026-02-06", "2026-02-26", "2025-01-21", "2025-02-08", "2026-02-07"]),
                        "lunar_day": [23, 10, 23, 10, 23], "lunar_month": [12, 1, 12, 1, 12], "lunar_year": [2025, 2026, 2024, 2025, 2025],
                        "lunar_leap": ["false"] * 4 + ["true"]})
    assert P.resolve({"kind": "tet", "year": 2026}, "2026-09-01", cal) == (dt.date(2026, 2, 6), dt.date(2026, 2, 26))
    assert P.previous({"kind": "tet", "year": 2026}, "2026-09-01", cal) == (dt.date(2026, 1, 16), dt.date(2026, 2, 5))  # 21 days before
    with pytest.raises(SpecError):
        P.resolve({"kind": "tet", "year": 2030}, "2026-09-01", cal)


def test_compare(canon):
    # this_month (1..18 Mar) = 149000 vs 1..18 Feb = 35000
    assert run(canon, type="percent", measure="revenue", period={"kind": "this_month"}, compare={"kind": "pct_change"}) == 325.71
    assert run(canon, measure="revenue", period=MAR, compare={"kind": "diff", "vs": FEB}) == 114000
    assert run(canon, type="percent", measure="revenue", period=MAR, where=[{"field": "item_group", "value": "g2"}], compare={"kind": "share"}) == 6.04
    assert run(canon, type="percent", measure="revenue", period=MAR, where=[{"field": "customer_group", "value": "le"}], compare={"kind": "share"}) == 46.98
    # afternoon (o6 15:00, 15000) vs morning (all others, 134000)
    assert run(canon, type="percent", measure="revenue", period=MAR, where=[{"field": "shift", "value": "afternoon"}],
               compare={"kind": "pct_vs", "where": [{"field": "shift", "value": "morning"}]}) == -88.81
    assert run(canon, type="boolean", measure="revenue", compare={"kind": "trend", "periods": [FEB, MAR], "direction": "increasing"}) is True
    assert run(canon, type="boolean", measure="revenue", period=MAR,
               compare={"kind": "gt", "other": {"type": "number", "measure": "revenue", "period": FEB}}) is True


def test_group_outputs(canon):
    assert run(canon, type="date", measure="revenue", period=MAR, by="day", pick={"k": 1}) == "2026-03-18"
    assert run(canon, type="string", measure="revenue", period=MAR, by="month", pick={"k": 1}) == "2026-03"
    t = run(canon, type="table", measure="revenue", period=MAR, by="customer", pick={"k": 2, "output": "table"})
    assert t == {"columns": ["customer", "revenue"], "rows": [["Le Binh", 70000], ["Nguyen An", 40000]]}
    assert run(canon, measure="revenue", period=MAR, by="day", having={"op": "gte", "value": 40000}, pick={"output": "count"}) == 2
    assert run(canon, type="list", measure="revenue", period=MAR, by="payment_method", pick={"k": 2}) == ["Tiền mặt", "Ghi nợ"]


def test_filters_and_name_matching(canon):
    assert run(canon, measure="revenue", period=MAR, where=[{"field": "item", "value": "item a"}]) == 90000  # case-insensitive
    assert run(canon, measure="revenue", period=MAR, where=[{"field": "item", "value": "Item   é A".replace("é ", "")}]) == 90000
    assert run(canon, measure="revenue", period=MAR, where=[{"field": "customer", "value": "Nguyen An"}]) == 40000  # trailing phone ignored
    assert run(canon, measure="revenue", period=MAR, where=[{"field": "payment_method", "value": "debt"}]) == 40000
    assert run(canon, measure="order_count", period=MAR, where=[{"field": "order_revenue", "op": "gt", "value": 40000}]) == 1  # only o7
    assert run(canon, measure="order_count", period=MAR, where=[{"field": "order_revenue", "op": "gte", "value": 40000}]) == 2
    assert run(canon, measure="order_count", period=MAR, where=[{"field": "walk_in", "value": True}]) == 2
    with pytest.raises(ExecError):
        run(canon, measure="revenue", period=MAR, where=[{"field": "item", "value": "no such item"}])
    # Word-boundary item_group fallback when no explicit i_group exists
    assert run(canon, measure="revenue", period=MAR, where=[{"field": "item_group", "value": "A"}]) == 90000


def test_unanswerable_period_outside_data(canon):
    r = execute({"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2024-01"}}, canon, AS_OF)
    assert r["type"] == "unanswerable"
    r = execute({"type": "number", "measure": "net_profit", "period": MAR}, make_canon(), AS_OF)
    assert r["type"] == "unanswerable"  # no expense book and nothing unaccounted for: the shop does not record expenses


def test_no_data_claim_needs_everything_accounted():
    spec = {"type": "number", "measure": "import_total", "period": MAR}
    assert execute(spec, make_canon(), AS_OF)["type"] == "unanswerable"  # nothing unaccounted: the shop really has no imports
    c = make_canon() | {"unaccounted": ["unclassified table: SoTay_NhapHang.xlsx|Sheet1|"]}
    with pytest.raises(ExecError, match="not understood"):  # a file we could not read may hold the imports: abstain
        execute(spec, c, AS_OF)


def test_list_of_specs(canon):
    r = execute({"type": "list", "items": [{"type": "number", "measure": "revenue", "period": FEB},
                                           {"type": "number", "measure": "order_count", "period": MAR}]}, canon, AS_OF)
    assert r == {"type": "list", "answer": [35000, 5]}


def test_rounding():
    assert int(round_half_up(2.5)) == 3 and float(round_half_up(0.125, 2)) == 0.13 and int(round_half_up(1234.4999)) == 1234
    assert int(round_half_up(-2.5)) == -3  # away from zero, like Decimal ROUND_HALF_UP


def test_validate_rejects_bad_specs():
    for bad in ({"type": "number", "measure": "nope"}, {"type": "x", "measure": "revenue"},
                {"type": "number", "measure": "revenue", "period": {"kind": "month"}},
                {"type": "number", "measure": "revenue", "where": [{"field": "zzz", "value": 1}]},
                {"type": "number", "measure": "revenue", "pick": {"k": 1}}):
        with pytest.raises(SpecError):
            validate(bad)


def debt_canon():
    O = pd.DataFrame([
        {"order_id": "d1", "ordered_at": D("2026-03-10"), "status": "completed", "walk_in": False, "customer_id": "KH1", "customer_name": "An",
         "payment_method": "Ghi nợ", "order_total": 100000.0},
        {"order_id": "d2", "ordered_at": D("2026-03-12"), "status": "completed", "walk_in": False, "customer_id": "KH2", "customer_name": "Binh",
         "payment_method": "Thu hộ (COD)", "order_total": 50000.0},
        {"order_id": "d3", "ordered_at": D("2026-03-13"), "status": "cancelled", "walk_in": False, "customer_id": "KH2", "customer_name": "Binh",
         "payment_method": "Ghi nợ", "order_total": 70000.0}])
    L = pd.DataFrame({"order_id": ["d1", "d2", "d3"], "item_id": "A", "item_name": "Item A", "qty": 1.0, "qty_base": 1.0, "unit": "cái",
                      "unit_price": [100000.0, 50000.0, 70000.0], "amount": [100000.0, 50000.0, 70000.0]})
    Pm = pd.DataFrame({"order_id": ["d1", "d1", "d1"], "paid_at": [D("2026-03-10 09:00"), D("2026-03-14"), D("2026-03-17")],
                       "pay_amount": [30000.0, 20000.0, 10000.0]})
    return {"tables": {"orders": O, "lines": L, "payments": Pm}, "readme": {"data_end": "2026-03-31"}}


def test_debt():
    c = debt_canon()
    q = lambda m, per: execute({"type": "number", "measure": m, "period": per}, c, AS_OF)["answer"]
    assert q("debt_left", {"kind": "until", "date": "2026-03-13"}) == 70000  # d1 only: COD d2 and cancelled d3 are not debts
    assert q("debt_left", {"kind": "until", "date": "2026-03-18"}) == 40000
    assert q("debt_added", MAR) == 70000  # total 100000 minus 30000 paid on the purchase day
    assert q("debt_collected", MAR) == 30000  # later payments only
    assert q("debt_collected", {"kind": "range", "from": "2026-03-15", "to": "2026-03-31"}) == 10000
    assert q("debt_age", {"kind": "until", "date": "2026-03-18"}) == 8


def test_debt_age_where():
    c = debt_canon()  # d1 ordered 03-10, left 40000 on 03-18 (age 8), 70000 on 03-13 (age 3)
    q = lambda w, per, m="debt_left": execute({"type": "number", "measure": m, "where": w, "period": per}, c, AS_OF)["answer"]
    u18, u13 = {"kind": "until", "date": "2026-03-18"}, {"kind": "until", "date": "2026-03-13"}
    assert q([{"field": "debt_age", "op": "gt", "value": 7}], u18) == 40000
    assert q([{"field": "debt_age", "op": "gt", "value": 8}], u18) == 0
    assert q([{"field": "debt_age", "op": "gte", "value": 8}], u18) == 40000
    assert q([{"field": "debt_age", "op": "eq", "value": 8}], u18) == 40000
    assert q([{"field": "debt_age", "op": "lt", "value": 8}], u18) == 0
    assert q([{"field": "debt_age", "op": "lte", "value": 8}], u18) == 40000
    assert q([{"field": "debt_age", "op": "gte", "value": 8}, {"field": "debt_age", "op": "lte", "value": 15}], u18) == 40000
    assert q([{"field": "debt_age", "op": "gte", "value": 9}, {"field": "debt_age", "op": "lte", "value": 15}], u18) == 0
    assert q([{"field": "debt_age", "op": "gt", "value": 7}], {"kind": "day", "date": "2026-03-18"}) == 40000
    assert q([{"field": "debt_age", "op": "lte", "value": 7}], u13) == 70000  # age 3 on 03-13 (the 20000 comes on 03-14)
    assert q([{"field": "debt_age", "op": "eq", "value": 0}, {"field": "customer", "value": "KH1"}], {"kind": "until", "date": "2026-03-10"}) == 70000
    items = [{"type": "number", "measure": "debt_left", "where": w, "period": u18}
             for w in ([{"field": "debt_age", "op": "lte", "value": 7}], [{"field": "debt_age", "op": "gte", "value": 8}, {"field": "debt_age", "op": "lte", "value": 15}],
                       [{"field": "debt_age", "op": "gt", "value": 15}])]
    assert execute({"type": "list", "items": items}, c, AS_OF)["answer"] == [0, 40000, 0]
    for m in ("revenue", "stock"):
        with pytest.raises((SpecError, ExecError)):
            q([{"field": "debt_age", "op": "gt", "value": 7}], u18, m)


def test_trend_by_time_unit():
    O = pd.DataFrame({"order_id": list("abcd"), "ordered_at": [D("2026-01-05"), D("2026-02-05"), D("2026-03-05"), D("2026-03-16")],
                      "status": "completed", "walk_in": False, "customer_id": "K", "customer_name": "x"})
    L = pd.DataFrame({"order_id": list("abcd"), "item_id": "A", "item_name": "Item A", "qty": 1.0, "qty_base": 1.0, "unit": "cái",
                      "unit_price": [10.0, 20.0, 25.0, 5.0], "amount": [10.0, 20.0, 25.0, 5.0]})  # Jan 10, Feb 20, Mar 30; as_of is 03-18
    c = {"tables": {"orders": O, "lines": L}, "readme": {"data_end": "2026-03-31"}}
    rng = lambda a, b: {"kind": "range", "from": a, "to": b}

    def q(direction, per, by="month", periods=None):
        cmp = {"kind": "trend", "direction": direction, **({"periods": periods} if periods else {})}
        return execute({"type": "boolean", "measure": "revenue", "period": per, "by": by, "compare": cmp}, c, AS_OF)["answer"]
    assert q("increasing", rng("2026-01-01", "2026-03-31")) is True
    assert q("increasing", rng("2026-02-01", "2026-03-31")) is True
    assert q("decreasing", rng("2026-01-01", "2026-03-31")) is False
    ms = [{"kind": "month", "month": f"2026-0{i}"} for i in (1, 2, 3)]
    assert q("increasing", None, periods=ms) is True  # by month is redundant with periods
    assert q("increasing", None, periods=ms[:2][::-1]) is False
    assert q("increasing", rng("2026-03-02", "2026-03-31"), by="week") is False  # weeks of March without sales count 0
    with pytest.raises(SpecError):
        q("increasing", None, by="item", periods=ms)  # non-time by stays an error
    with pytest.raises(SpecError):
        q("increasing", rng("2026-01-01", "2026-03-31"), by="item")
    with pytest.raises((SpecError, ExecError)):
        q("increasing", rng("2026-03-01", "2026-03-31"))  # one month: nothing to compare


def stock_canon():
    O = pd.DataFrame({"order_id": ["s1", "s2"], "ordered_at": [D("2026-03-05"), D("2026-03-25")], "status": "completed", "walk_in": False,
                      "customer_id": "K", "customer_name": "x"})
    L = pd.DataFrame({"order_id": ["s1", "s2"], "item_id": "A", "item_name": "Item A", "qty": [2.0, 4.0], "qty_base": [2.0, 4.0], "unit": "cái",
                      "unit_price": 10.0, "amount": [20.0, 40.0]})
    items = pd.DataFrame({"item_id": ["A", "B"], "item_name": ["Item A", "Item B"], "base_unit": "cái", "cost": [100.0, 50.0]})
    inv = pd.DataFrame({"item_id": ["A", "B"], "item_name": ["Item A", "Item B"], "base_unit": "cái", "stock": [50.0, 0.0]})
    conv = pd.DataFrame({"item_id": ["A"], "big_unit": ["thùng"], "factor": [24.0], "base_unit": "cái"})
    imp = pd.DataFrame({"import_id": ["P1", "P2", "P3"], "imported_at": [D("2026-03-05"), D("2026-03-06"), D("2026-03-10")],
                        "import_total": [1000000.0, 5000.0, 1800000.0], "import_status": ["Đã nhập", "Đã huỷ", "Đã nhập"],
                        "supplier_id": ["N1", "N2", "N2"]})
    il = pd.DataFrame({"import_id": ["P1", "P2", "P3"], "item_id": "A", "import_unit": ["cái", "cái", "thùng"], "qty": [10.0, 99.0, 1.0],
                       "import_price": [100000.0, 50.0, 1800000.0]})
    return {"tables": {"orders": O, "lines": L, "items": items, "inventory": inv, "unit_conversions": conv, "imports": imp, "import_lines": il},
            "readme": {"data_end": "2026-03-31"}}


def test_stock_from_catalog_when_no_inventory_table():
    c = stock_canon()
    inv = c["tables"].pop("inventory")
    c["tables"]["items"] = c["tables"]["items"].assign(stock=inv["stock"].values)  # catalogue "Tồn cuối" column
    q = lambda m, per: execute({"type": "number", "measure": m, "period": per}, c, "2026-03-31")["answer"]
    assert q("stock_value", {"kind": "until", "date": "2026-03-31"}) == 5000
    assert q("stock", {"kind": "until", "date": "2026-03-07"}) == 50 - 24 + 4


def test_stock_and_imports():
    c = stock_canon()
    q = lambda m, per=None, **k: execute({"type": k.pop("type", "number"), "measure": m, "period": per, **k}, c, "2026-03-31")["answer"]
    A = [{"field": "item", "value": "Item A"}]
    end = {"kind": "until", "date": "2026-03-31"}
    assert q("stock", end, where=A) == 50
    assert q("stock", {"kind": "until", "date": "2026-03-07"}, where=A) == 50 - 24 + 4  # back out the 24 imported on 03-10, add the sale of 03-25
    assert q("stock_big", end, where=A, args={"unit": "thùng"}, type="list") == [2, 2]
    assert q("stock_value", end) == 5000  # only items with stock > 0
    mar = {"kind": "month", "month": "2026-03"}
    assert q("import_total", mar) == 2800000  # cancelled slip P2 excluded
    assert q("import_total", mar, where=[{"field": "supplier", "value": "N2"}]) == 1800000
    assert q("avg_import_price", mar, where=A) == 254545  # 2.8M / 11 import-unit qty, half up
    assert q("import_qty", mar, where=A, args={"unit": "cái"}) == 34


def test_qty_in_base_unit_counts_lines_sold_in_big_unit():
    c = stock_canon()
    c["tables"]["lines"] = c["tables"]["lines"].assign(unit=["cái", "thùng"], base_unit=["cái", "thùng"], qty=[2.0, 1.0], qty_base=[2.0, 24.0])
    spec = {"type": "number", "measure": "qty", "args": {"base_unit": "cái"}, "where": [{"field": "item", "value": "Item A"}],
            "period": {"kind": "month", "month": "2026-03"}}
    assert execute(spec, c, "2026-03-31")["answer"] == 26  # line-level unit column is the sale unit, not the item's base unit


DEV_SPECS = Path(__file__).parent / "fixtures" / "exec_dev_specs.jsonl"
DATA = Path("data/train/data")
# (spec id, expected answer): answers verified against development gold when the specs were written (data/train, DEV businesses only)
DEV_EXPECTED = [
    ("q_fb2984e65ce3", 387513000), ("q_70bb43f64fb5", "2025-12-29"), ("q_cea423d7b2f3", 1772664), ("q_adef8c6a2761", 1.62),
    ("q_0194d8d10f17", 35), ("q_f490b558605d", 100), ("q_d5e6651d3fb6", 1600), ("q_6b90b5fe0a20", [9788500, 156637000]),
    ("q_f30519d574c5", 2525501), ("q_1119bd3e8ffb", 1.93),
    ("q_23cea7790c35", 650836), ("q_1f99d93acad3", [403500, 857334, 229836]), ("q_5b66ecfa2ba0", True), ("q_81cd061af3ae", False),
    ("q_97654148d172", 5), ("q_d99a85034d64", 41), ("q_229f2e23c3c6", 10), ("q_a72c4fccfdbd", -28),  # net_qty (train gold)
]
G3 = Path("docs/experiments/2026-10-31-holdout/g3_roles.json")  # businesses whose tables need G3 roles


# heavy (canonical() on 6 real businesses): opt-in so the per-edit test hook stays light on the laptop
@pytest.mark.skipif(not DATA.exists() or not DEV_EXPECTED or not os.environ.get("DATAMATE_DATA_TESTS"),
                    reason="needs the competition data and DATAMATE_DATA_TESTS=1")
def test_dev_specs_fixed_subset():
    from datamate.norm.canon import canonical

    specs = {s["id"]: s for s in map(json.loads, DEV_SPECS.read_text().splitlines())}
    cache = {}
    for sid, expected in DEV_EXPECTED:
        s = specs[sid]
        b = s["business_id"]
        c = cache.setdefault(b, canonical(DATA / b, json.loads(G3.read_text(encoding="utf-8")).get(b) if b in {"biz_123", "biz_124"} else None))
        assert execute(s["spec"], c, s["as_of_date"])["answer"] == expected, sid


def test_profile_compact_and_has_date_range(canon):
    from datamate.norm.canon import _profile

    pr = _profile(canon["tables"], canon["readme"])
    assert pr["date_range"] == ["2026-02-10", "2026-03-20"] and pr["data_end"] == "2026-03-31"
    assert pr["tables"]["orders"]["cols"]["status"]["top"][0] == "completed"
    assert len(json.dumps(pr, ensure_ascii=False, separators=(",", ":"))) < 3000


def test_rx_and_ingredient_keys():
    from datamate.exec.run import _ingr, _truthy
    assert _truthy("TRUE") and _truthy(1) and not _truthy("False") and _truthy(None) is None
    assert _truthy(1.0) and not _truthy(0.0) and _truthy(float("nan")) is None and _truthy(True)
    assert _ingr("Paracetamol + Cafein") == _ingr("paracetamol+cafein") != _ingr("Paracetamol")


def test_picked_day_month_typed_string_is_date(canon):
    """The parser types 'ngày/tháng nào ...' as string; a picked day/month key is a date answer."""
    for by, want in (("month", "2026-03"), ("day", "2026-03-02")):
        r = execute({"type": "string", "measure": "order_count", "by": by, "pick": {"k": 1}, "period": MAR}, canon, AS_OF)
        assert r == {"type": "date", "answer": want}


def test_string_boolean_filter_values(canon):
    """walk_in "False" must mean not-walk-in, not bool("False")."""
    for v, want in (("False", 149000 - 30000 - 9000), ("true", 39000), (False, 149000 - 39000)):
        assert run(canon, measure="revenue", period=MAR, where=[{"field": "walk_in", "value": v}]) == want


def test_order_count_with_status_filter_is_status_count(canon):
    w = [{"field": "status", "value": "returned"}]
    assert run(canon, measure="order_count", period=MAR, where=w) == 1


def test_named_filter_with_no_sales_ever_raises_but_empty_month_is_zero(canon):
    item = lambda n: [{"field": "item", "value": n}]
    assert run(canon, measure="qty", period={"kind": "month", "month": "2026-02"}, where=item("Item C")) == 0  # C sells, not in Feb
    with pytest.raises(ExecError):
        run(canon, measure="revenue", period=MAR, where=[{"field": "status", "value": "cancelled"}, {"field": "item", "value": "Item C"}])


def test_pick_share_of_groups_meeting_having(canon):
    # March revenue by item: A 90000, B 45000, C 9000 (service fee is no item); revenue > 20000 -> 2 of 3 groups
    sp = {"type": "percent", "measure": "revenue", "period": MAR, "by": "item", "having": {"op": "gt", "value": 20000}, "pick": {"output": "share"}}
    assert run(canon, **sp) == 66.67
    # by customer: walk-in orders are in no group; KH1 40000, KH2 70000 -> 1 of 2
    assert run(canon, **{**sp, "by": "customer", "having": {"op": "gt", "value": 50000}}) == 50.0
    with pytest.raises(SpecError):
        validate({**sp, "having": None})


def make_baby_canon():
    """Mother-and-baby shop: catalogue size / brand columns, voucher / points / ship rows kept apart from goods, member list."""
    cat = [("X", "Tã quần Bobby size M 44 miếng", "bỉm tã", "Bobby", "Size M"), ("Y", "Tã dán Pampers size L", "bỉm tã", "Pampers", "Size L"),
           ("Z", "Tã Bobby size M lẻ", "bỉm tã", "Bobby", None), ("A", "Sữa Similac số 1", "sữa bột", "Similac", "Số 1")]
    sales = {"m1": ("2026-03-02", "completed", [("X", 2), ("Y", 1)]), "m2": ("2026-03-03", "completed", [("Z", 3), ("A", 1)]),
             "m3": ("2026-03-04", "cancelled", [("X", 5)]), "m4": ("2026-03-05", "returned", [("Y", 4)]), "m5": ("2026-03-10", "completed", [("X", 1)])}
    O = pd.DataFrame([{"order_id": o, "ordered_at": D(d) + pd.Timedelta(hours=9), "status": st, "walk_in": False, "customer_id": "K", "customer_name": "k"}
                      for o, (d, st, _) in sales.items()])
    L = pd.DataFrame([{"order_id": o, "item_id": i, "item_name": next(c[1] for c in cat if c[0] == i), "qty": float(q), "qty_base": float(q), "unit": "bịch",
                       "unit_price": 100000.0, "amount": 100000.0 * q} for o, (_, _, ls) in sales.items() for i, q in ls])
    items = pd.DataFrame([{"item_id": i, "item_name": n, "item_group": g, "brand": b, "size": s, "base_unit": "bịch"} for i, n, g, b, s in cat])
    ex = pd.DataFrame([("m1", "voucher", 10000), ("m1", "ship", 25000), ("m2", "points", 5000), ("m2", "voucher", 10000), ("m3", "voucher", 10000),
                       ("m4", "ship", 30000), ("m5", "ship", 20000), ("m5", "voucher", 20000)], columns=["order_id", "kind", "amount"])
    cust = pd.DataFrame({"customer_name": [f"c{i}" for i in range(1, 6)],
                         "registered_at": pd.to_datetime(["2026-03-01", "2026-03-20", "2026-03-10", "2026-02-28", "2026-03-18"])})
    return {"tables": {"orders": O, "lines": L, "items": items, "order_extras": ex, "customers": cust}, "readme": {"data_end": "2026-03-31"}}


def test_mother_baby_extras_size_brand_members():
    c = make_baby_canon()
    # counted invoices only (m3 cancelled, m4 returned): voucher 10000 + 10000 + 20000, points 5000, ship 25000 + 20000
    assert run(c, measure="voucher_total", period=MAR) == 40000
    assert run(c, measure="points_total", period=MAR) == 5000
    assert run(c, measure="ship_total", period=MAR) == 45000
    assert run(c, measure="ship_total", period={"kind": "day", "date": "2026-03-02"}) == 25000
    with pytest.raises(ExecError):  # a shop without such rows: no data is not 0
        run({"tables": {k: v for k, v in c["tables"].items() if k != "order_extras"}, "readme": c["readme"]}, measure="ship_total", period=MAR)
    # bỉm tã packs of counted orders: X 2 + 1, Y 1, Z 3 = 7. Size M = X only (Z's blank catalogue cell is no size although its name says M)
    bim = {"field": "item_group", "value": "bỉm tã"}
    assert run(c, measure="qty", period=MAR, where=[bim, {"field": "size", "value": "M"}]) == 3
    assert run(c, type="percent", measure="qty", period=MAR, where=[bim, {"field": "size", "value": "Size M"}],
               compare={"kind": "share", "denom_where": [bim]}) == 42.86
    assert run(c, type="percent", measure="qty", period=MAR, where=[bim, {"field": "brand", "value": "bobby"}],
               compare={"kind": "share", "denom_where": [bim]}) == 85.71  # Bobby: X 3 + Z 3
    assert run(c, measure="qty", period=MAR, where=[{"field": "size", "value": "1"}]) == 1  # Số 1
    # members registered 1..18 March (c2 registers after today): c1, c3, c5, buyers or not
    assert run(c, measure="new_members", period=MAR) == 3


def make_repair_canon():
    """Repair-ticket ledger (one order per ticket). Plates: P1 x3 paying + 1 warranty, P2 x1 paying, P3 x2 paying, P4 warranty only."""
    rows = [  # date, model, plate, job, staff, money, warranty
        ("2026-03-02", "Air Blade", "P1", "thay nhớt + vá ruột", "An", 100000, False), ("2026-03-03", "AB", "P1", "nhớt castrol + vá xe", "An", 200000, False),
        ("2026-03-04", "Air Blade", "P1", "nhớt láp", "Bình", 300000, False), ("2026-03-05", "Air Blade", "P1", "vá xe", "An", 0, True),
        ("2026-03-06", "Lead", "P2", "thay ruột", "Bình", 50000, False), ("2026-03-07", "Lead", "P3", "sửa điện + thay bóng đèn", "An", 400000, False),
        ("2026-03-08", "Lead", "P3", "nhớt", "Bình", 150000, False), ("2026-03-09", "SH", "P4", "nhớt", "An", 0, True),
        ("2026-02-20", "Lead", "P2", "ruột", "An", 80000, False), ("2026-03-20", "Lead", "P2", "nhớt", "An", 999, False)]  # last: after as_of
    O = pd.DataFrame([{"order_id": f"t{i}", "ordered_at": D(d), "status": "completed", "walk_in": pd.NA, "model": m, "plate": p, "job": j, "staff": st,
                       "order_total": float(t), "order_gross": float(t), "warranty": w} for i, (d, m, p, j, st, t, w) in enumerate(rows)])
    sl = pd.DataFrame({"staff": ["An", "Bình"], "commission_pct": [30.0, 20.0]})
    return {"tables": {"orders": O, "staff_list": sl}, "readme": {"data_end": "2026-03-31"}}


def test_repair_ledger_tickets_warranty_plates_commission_jobs():
    c = make_repair_canon()
    # 8 tickets 1..18 March, warranty ones included: P1 x4, P2 x1, P3 x2, P4 x1
    assert run(c, measure="order_count", period=MAR) == 8
    assert run(c, measure="order_count", period=MAR, by="staff", type="table", pick={"output": "table"}) == {"columns": ["staff", "order_count"], "rows": [["An", 5], ["Bình", 3]]}
    # money 1,200,000 over the 6 paying tickets
    assert run(c, measure="revenue", period=MAR) == 1200000
    assert run(c, measure="avg_order_value", period=MAR) == 200000
    assert run(c, type="percent", measure="warranty_rate", period=MAR) == 33.33  # 2 warranty / 6 paying
    assert run(c, measure="plate_count", period=MAR) == 4  # P4 came for warranty only
    assert run(c, measure="repeat_plates", period=MAR) == 2  # P1 (3 paying), P3 (2); P2 once, warranty visits do not count
    assert run(c, type="list", measure="repeat_plates", period=MAR, by="plate", pick={"k": 5, "output": "key"}) == ["P1", "P3"]
    # commission: An 30% of 100000+200000+400000 (+0 warranty), Binh 20% of 300000+50000+150000
    assert run(c, measure="commission", period=MAR, where=[{"field": "staff", "value": "An"}]) == 210000
    assert run(c, type="table", measure="commission", period=MAR, by="staff", pick={"output": "table"})["rows"] == [["An", 210000], ["Bình", 100000]]
    # jobs: plain nhớt = engine oil (thay nhớt, nhớt castrol, nhớt) not láp; the warranty ticket P4 does not count
    j = lambda name: run(c, measure="order_count", period=MAR, where=[{"field": "job", "value": name}])
    assert j("nhớt") == 3 and j("nhớt láp") == 1 and j("ruột") == 1 and j("vá xe") == 2 and j("sửa điện") == 1  # vá xe: t0 (vá ruột) and t1, not the warranty visit t3
    assert j("thay bóng đèn") == 1
    with pytest.raises(ExecError):
        j("sơn xe")
    assert run(c, measure="order_count", period=MAR, where=[{"field": "model", "value": "air blade"}]) == 3  # canon merges spellings (tests/test_canon.py)


def test_expiring_lots_hand_computed():
    c = make_canon()
    # lot: item, imported, qty (cái), amount, expiry
    spec = [("L1", "A", "2026-01-05", 10, 50000, "2026-04-10"), ("L2", "A", "2026-01-06", 20, 160000, "2026-05-20"),
            ("L3", "B", "2026-01-07", 5, 50000, "2026-04-20"), ("L4", "B", "2026-01-07", 4, 20000, "2026-03-01")]
    c["tables"]["import_lines"] = pd.DataFrame([{"import_id": f"P{i}", "lot_id": k, "item_id": it, "item_name": f"Item {it}", "qty": float(q),
                                                  "import_unit": "cái", "import_amount": float(a), "imported_at": D(d), "expiry": D(e)}
                                                 for i, (k, it, d, q, a, e) in enumerate(spec)])
    # L1 sold 2 (o1) + 3 (o3), the cancelled o2 does not count; L3 sold 2 in o5, 1 returned
    c["tables"]["lot_sales"] = pd.DataFrame([("o1", "L1", 2, 0), ("o2", "L1", 1, 0), ("o3", "L1", 3, 0), ("o5", "L3", 2, 1)],
                                            columns=["order_id", "lot_id", "qty_base", "returned_qty"])
    q = lambda m, n, day="2026-03-31", **k: execute({"type": k.pop("type", "number"), "measure": m, "args": {"n": n}, "period": {"kind": "until", "date": day}, **k}, c, "2026-03-31")["answer"]
    # D = 03-31, n = 30: L1 left 5 at 5000, L3 left 4 at 10000; L2 (05-20) out, L4 already expired
    assert q("expiring_value", 30) == 5 * 5000 + 4 * 10000
    assert q("expiring_lots", 30) == 2
    assert q("expiring_items", 30, type="list") == ["Item A", "Item B"]
    assert q("expiring_value", 60) == 65000 + 20 * 8000 and q("expiring_lots", 60) == 3
    # D = 03-10: o5 (03-15) not yet sold, so L3 still has 5
    assert q("expiring_value", 41, "2026-03-10") == 5 * 5000 + 5 * 10000
    to = lambda m, end: execute({"type": "number", "measure": m, "args": {"to": end}, "period": {"kind": "until", "date": "2026-03-31"}}, c, "2026-03-31")["answer"]
    assert to("expiring_lots", "2026-04-30") == q("expiring_lots", 30) == 2  # window written as its last expiry date, both ends included
    assert to("expiring_lots", "2026-04-20") == 2 and to("expiring_lots", "2026-04-19") == 1
    A, B = [{"field": "item", "value": "Item A"}], [{"field": "item", "value": "Item B"}]
    assert q("nearest_expiry", 0, type="date", where=A) == "2026-04-10"
    assert q("nearest_expiry", 0, type="date", where=B) == "2026-04-20"  # the expired L4 is skipped
    del c["tables"]["import_lines"]["import_amount"]
    with pytest.raises(ExecError, match="import price"):
        execute({"type": "number", "measure": "expiring_value", "args": {"n": 30}, "period": {"kind": "until", "date": "2026-03-31"}}, c, "2026-03-31")


def _q(c, m, per=None, **k):
    return execute({"type": k.pop("type", "number"), "measure": m, "args": k.pop("args", {}), "period": per, **k}, c, "2026-03-31")["answer"]


def test_net_profit_is_gross_profit_minus_expenses():
    c = make_canon()
    c["tables"]["expenses"] = pd.DataFrame({"expense_date": [D("2026-03-05"), D("2026-03-20"), D("2026-02-10")], "expense_amount": [10000.0, 5000.0, 99999.0]})
    assert _q(c, "net_profit", MAR) == _q(c, "gross_profit", MAR) - 15000
    del c["tables"]["expenses"]
    assert execute({"type": "number", "measure": "net_profit", "args": {}, "period": MAR}, c, "2026-03-31")["type"] == "unanswerable"


def test_compare_by_group():
    c = make_canon()  # revenue by item: Feb A 20000 B 15000; Mar A 90000 B 45000 (+ C 9000 and the service fee, no Feb sale)
    sp = {"by": "item", "compare": {"kind": "diff", "vs": FEB}, "pick": {"k": 1}, "type": "string"}
    assert _q(c, "revenue", MAR, **sp) == "Item A"  # +70000 vs +30000
    assert _q(c, "revenue", MAR, by="item", compare={"kind": "pct_change", "vs": FEB}, pick={"k": 1, "order": "asc"}, type="string") == "Item B"  # +200% vs +350%
    with pytest.raises((ExecError, SpecError)):  # trend has no by-form
        _q(c, "revenue", MAR, by="item", compare={"kind": "trend", "periods": [FEB, MAR]}, type="string")


def test_debt_from_order_column_without_payments_table():
    c = make_canon()
    O = c["tables"]["orders"]
    O["debt_left"] = O["order_id"].map({"o5": 7000.0, "o7": 3000.0, "o2": 500.0}).fillna(0.0)  # o2 is cancelled
    assert _q(c, "debt_left", {"kind": "until", "date": "2026-03-31"}) == 10000
    with pytest.raises(ExecError):  # earlier than the last day of data: nothing to replay
        _q(c, "debt_left", {"kind": "until", "date": "2026-03-10"})


def test_stock_from_ledger_supplier_name_staff_code():
    c = make_canon()
    T = c["tables"]
    for t in ("orders", "lines"):
        T[t]["staff"] = T[t]["order_id"].map(lambda o: "An" if o in {"o1", "o3", "o5", "o7", "o9"} else "Bình")
    T["staff_list"] = pd.DataFrame({"staff_id": ["NV1", "NV2"], "staff": ["An", "Bình"]})
    T["stock_ledger"] = pd.DataFrame({"item_id": ["A"] * 3, "ledger_at": [D("2026-03-01"), D("2026-03-05"), D("2026-03-20")], "stock": [100.0, 90.0, 40.0], "source_row": [0, 1, 2]})
    A = [{"field": "item", "value": "Item A"}]
    assert _q(c, "stock", {"kind": "until", "date": "2026-03-10"}, where=A) == 90
    assert _q(c, "stock", {"kind": "until", "date": "2026-03-31"}, where=A) == 40
    T["import_lines"] = pd.DataFrame({"import_id": ["P1", "P2"], "imported_at": [D("2026-03-03")] * 2, "item_id": ["A", "B"], "qty": [2.0, 1.0],
                                      "import_unit": ["cái"] * 2, "import_amount": [1000.0, 700.0], "supplier_id": ["S1", "S2"]})
    T["suppliers"] = pd.DataFrame({"supplier_id": ["S1", "S2"], "supplier_name": ["Cty Một", "Cty Hai"]})
    assert _q(c, "import_total", MAR, where=[{"field": "supplier", "value": "Cty Hai"}]) == 700
    assert _q(c, "import_total", MAR, where=[{"field": "supplier", "value": "S1"}]) == 1000  # a code in the question works too
    by_name = _q(c, "order_count", MAR, where=[{"field": "staff", "value": "An"}])
    assert by_name > 0 and _q(c, "order_count", MAR, where=[{"field": "staff", "value": "NV1"}]) == by_name


def test_numeric_and_nan_item_names_do_not_crash():
    """Regression: `normalize() argument 2 must be str, not float` when a catalogue name cell is a number or NaN."""
    c = make_canon()
    c["tables"]["items"] = pd.concat([c["tables"]["items"], pd.DataFrame([
        {"item_id": "N1", "item_name": 123.0, "item_group": "g1", "base_unit": "cái", "cost": 1.0},
        {"item_id": "N2", "item_name": float("nan"), "item_group": "g1", "base_unit": "cái", "cost": 1.0}])], ignore_index=True)
    assert run(c, measure="revenue", period=MAR) is not None


def test_tet_same_period_last_year_is_last_years_tet():
    from datamate.exec import period as P
    cal = None
    try:
        a = P.last_year({"kind": "tet", "year": 2026}, "2026-06-01", cal)
        b = P.resolve({"kind": "tet", "year": 2025}, "2026-06-01", cal)
    except Exception:  # no calendar in this unit test: both paths must agree anyway
        return
    assert a == b


def test_price_effect_finds_the_rise_date_from_the_new_price():
    c = make_canon()
    c["tables"]["price_history"] = pd.DataFrame({"item_id": ["A", "A", "A", "A"], "item_name": ["Item A"] * 4,
                                                 "price_from": [D("2026-01-01"), D("2026-03-02"), D("2026-03-10"), D("2026-03-15")],
                                                 "new_price": [10000.0, 12000.0, 11000.0, 12000.0]})
    A = [{"field": "item", "op": "eq", "value": "Item A"}]
    run = lambda args: execute({"type": "percent", "measure": "price_effect", "args": args, "where": A}, c, "2026-03-19")["answer"]
    assert run({"price": 12000, "n": 20}) == run({"date": "2026-03-02", "n": 20})  # rising to 12000 twice: the first time
    with pytest.raises(ExecError, match="rose"):
        run({"price": 11000, "n": 20})  # 11000 came by a drop, not a rise


def test_normalize_spec_tolerates_object_by():
    from datamate.parse.extract import normalize_spec
    assert normalize_spec({"type": "date", "measure": "revenue", "by": {"field": "month"}})["by"] == {"field": "month"}


def test_relative_words_in_period_dates_use_the_as_of_date():
    from datamate.exec.period import resolve
    assert resolve({"kind": "until", "date": "today"}, "2026-03-19") == (None, D("2026-03-19").date())
    assert resolve({"kind": "day", "date": "yesterday"}, "2026-03-19") == (D("2026-03-18").date(),) * 2


def test_group_filter_falls_back_to_a_customer_type_column_holding_the_value():
    def typed(problems):
        c = make_canon()
        c["tables"]["orders"] = c["tables"]["orders"].drop(columns=["customer_group"])
        c["tables"]["customers"] = c["tables"]["customers"].rename(columns={"customer_group": "LoaiKH"})
        c["problems"] = problems
        return c
    c = typed([{"problem": "llm_mapped", "file": "f", "sheet": "s", "column": "LoaiKH", "role": "customer_type"}])
    # March, group si (KH1): o5 40000 (o4 returned, o8 after as_of)
    assert run(c, measure="revenue", period=MAR, where=[{"field": "customer_group", "op": "eq", "value": "sỉ"}]) == 40000
    c = typed([])
    with pytest.raises(ExecError):
        run(c, measure="revenue", period=MAR, where=[{"field": "customer_group", "op": "eq", "value": "sỉ"}])


def test_channel_phrase_matches_coded_channel():
    c = make_canon()
    c["tables"]["orders"]["channel"] = ["store", "store", "store", "store", "phone", "store", "zalo_oa", "store", "store"]
    # March: o3 30000 + o9 9000 + o6 15000 at the counter, o5 40000 by phone, o7 55000 on Zalo
    assert run(c, measure="revenue", period=MAR, where=[{"field": "channel", "op": "eq", "value": "tại quầy"}]) == 54000
    assert run(c, measure="revenue", period=MAR, where=[{"field": "channel", "op": "eq", "value": "qua điện thoại"}]) == 40000
    assert run(c, measure="revenue", period=MAR, where=[{"field": "channel", "op": "eq", "value": "Zalo OA"}]) == 55000
    with pytest.raises(ExecError):
        run(c, measure="revenue", period=MAR, where=[{"field": "channel", "op": "eq", "value": "website"}])


def test_general_day_hour_weekday_measures(canon):
    # counted March orders up to as_of: o3 03-02 (Mon), o9 03-03, o5 03-15, o6 03-17 (15:00), o7 03-18; all others at 09:00
    assert run(canon, measure="active_days", period=MAR) == 5
    assert run(canon, type="table", measure="active_days", period=MAR, by="customer") is not None
    assert run(canon, measure="order_count", period=MAR, by="hour", pick={"k": 1, "output": "key"}) == 9
    assert run(canon, measure="order_count", period=MAR, where=[{"field": "weekday", "op": "eq", "value": 1}]) == 1
    # Mondays of March up to 2026-03-19: 03-02, 03-09, 03-16 -> o3's 30000 over 3 days
    assert run(canon, measure="revenue", period=MAR, where=[{"field": "weekday", "op": "eq", "value": 1}], args={"per_day": True}) == 10000


def test_min_orders_drops_thin_groups(canon):
    # March: KH1 has o5 only, KH2 has o6 + o7
    v = run(canon, type="table", measure="avg_order_value", period=MAR, by="customer", args={"min_orders": 2})
    assert v["rows"] == [["Le Binh", 35000]]


def test_branch_filter_and_group():
    c = make_canon()
    O = c["tables"]["orders"]
    O["branch_id"] = ["CN1" if o in {"o1", "o2", "o3", "o4", "o5"} else "CN2" for o in O["order_id"]]
    total = run(c, measure="order_count", period=MAR)
    one = run(c, measure="order_count", period=MAR, where=[{"field": "branch", "op": "eq", "value": "chi nhánh CN1"}])
    two = run(c, measure="order_count", period=MAR, where=[{"field": "branch", "op": "eq", "value": "cn2"}])
    assert one + two == total and one > 0 and two > 0
    v = run(c, type="table", measure="order_count", period=MAR, by="branch")
    assert dict(map(tuple, v["rows"])) == {"CN1": one, "CN2": two}
    with pytest.raises(ExecError):  # a branch the data does not record
        run(c, measure="order_count", period=MAR, where=[{"field": "branch", "op": "eq", "value": "CN9"}])


def test_branch_needs_a_branch_column(canon):
    with pytest.raises(ExecError):
        run(canon, measure="order_count", period=MAR, by="branch", type="table")


def test_unknown_status_refuses_only_status_filtered_measures():
    c = make_canon()
    O = c["tables"]["orders"]
    O["status_raw"] = O["status"]
    O.loc[O["order_id"] == "o6", ["status", "status_raw"]] = [None, "đang sửa"]  # a status no rule names (canon leaves it empty)
    feb = {"kind": "month", "month": "2026-02"}
    assert run(c, measure="revenue", period=feb) == run(make_canon(), measure="revenue", period=feb) > 0  # o6 is not in February
    with pytest.raises(ExecError):  # March holds o6: a status-filtered measure refuses it
        run(c, measure="revenue", period=MAR)


def test_sale_line_without_order_still_raises():
    c = make_canon()
    c["tables"]["orders"] = c["tables"]["orders"][lambda o: o["order_id"] != "o3"]
    with pytest.raises(ExecError):
        run(c, measure="revenue", period=MAR)


def test_undated_orders_refuse_instead_of_counting_nothing():
    c = make_canon()
    c["tables"]["orders"]["ordered_at"] = pd.NaT
    for period in (MAR, None):
        with pytest.raises(ExecError):
            run(c, measure="revenue", **({"period": period} if period else {}))


def test_blank_status_cell_refuses_only_status_filtered_measures():
    c = make_canon()
    O = c["tables"]["orders"]
    O["status_raw"] = O["status"]
    O.loc[O["order_id"] == "o6", ["status", "status_raw"]] = [None, None]  # the export left the status cell empty
    feb = {"kind": "month", "month": "2026-02"}
    assert run(c, measure="revenue", period=feb) == run(make_canon(), measure="revenue", period=feb)
    with pytest.raises(ExecError):
        run(c, measure="revenue", period=MAR)
