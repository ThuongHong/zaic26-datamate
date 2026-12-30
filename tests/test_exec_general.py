"""General shop measures (no industry): discounts, refunds, expenses, basket, customer recency. Fixture of test_exec.py."""
import pandas as pd
import pytest
from test_exec import AS_OF, FEB, MAR, make_canon, run  # noqa: F401  (AS_OF documents the as-of day, Wed 2026-03-18)

from datamate.exec.run import ExecError


@pytest.fixture(scope="module")
def canon():
    c = make_canon()
    O, L = c["tables"]["orders"], c["tables"]["lines"]
    L["line_discount"] = [500.0 if o == "o5" else 0.0 for o in L["order_id"]]
    O["order_discount"] = [1000.0 if o == "o5" else 0.0 for o in O["order_id"]]
    c["tables"]["refunds"] = pd.DataFrame({"order_id": ["o4"], "refund_amount": [15000.0]})
    c["tables"]["expenses"] = pd.DataFrame({"expense_date": pd.to_datetime(["2026-03-01", "2026-03-05", "2026-02-01"]),
                                            "expense_amount": [100.0, 50.0, 70.0], "expense_group": ["điện", "nước", "điện"]})
    return c


def test_discount_total_adds_line_and_order_discounts(canon):
    assert run(canon, measure="discount_total", period=MAR) == 2000  # o5: two lines x 500 + 1000 on the order
    assert run(canon, measure="discount_total", period=FEB) == 0


def test_refund_total_by_order_date(canon):
    assert run(canon, measure="refund_total", period=MAR) == 15000  # o4 (returned) placed 2026-03-02
    assert run(canon, measure="refund_total", period=FEB) == 0


def test_expense_total_with_category(canon):
    assert run(canon, measure="expense_total", period=MAR) == 150
    assert run(canon, measure="expense_total", period=MAR, where=[{"field": "expense_group", "op": "eq", "value": "tiền điện"}]) == 100
    t = run(canon, measure="expense_total", period=MAR, by="expense_group", type="table", pick={"output": "table"})
    assert t["rows"] == [["điện", 100], ["nước", 50]]


def test_items_per_order_and_distinct_items(canon):
    assert run(canon, measure="items_per_order", period=MAR) == pytest.approx(21 / 5)  # o3 3, o5 3, o6 1, o7 5 (+fee), o9 9
    assert run(canon, measure="distinct_items", period=MAR) == 3


def test_customer_recency(canon):
    assert run(canon, measure="new_customers", period=MAR) == 1        # KH2: first counted order 2026-03-17 (o2 was cancelled)
    assert run(canon, measure="new_customers", period=FEB) == 1        # KH1
    assert run(canon, measure="returning_customers", period=MAR) == 1  # KH1 bought in February
    whole = {"kind": "all"}
    assert run(canon, measure="inactive_customers", period=whole, args={"n": 3}) == 1  # KH1: last counted order 2026-03-15, 3 days ago
    assert run(canon, measure="inactive_customers", period=whole, args={"n": 4}) == 0
    with pytest.raises(ExecError):
        run(canon, measure="inactive_customers", period=whole)
