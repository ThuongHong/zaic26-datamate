"""General question-wording repairs (Vietnamese usage and train rulebook rows), each with a question and spec of its own."""
from pathlib import Path

import pytest

from datamate.parse.period_fix import repair

RB = Path(__file__).resolve().parents[1] / "data/train/rulebook.md"
pytestmark = pytest.mark.skipif(not RB.exists(), reason="train data not linked")
AS_OF = "2026-05-20"


def fix(spec, q):
    return repair(spec, q, AS_OF, rulebook=RB.read_text(encoding="utf-8"))


def test_millions_written_tr_cu_trieu():
    s = fix({"type": "number", "measure": "revenue", "by": "day", "having": {"op": "gte", "value": 40}, "pick": {"output": "count"},
             "period": {"kind": "this_month"}}, "tháng này mấy ngày bán được từ 40tr trở lên")
    assert s["having"]["value"] == 40_000_000


def test_th_nay_is_this_month():
    s = fix({"type": "number", "measure": "revenue", "period": {"kind": "this_week"}}, "doanh thu th này bao nhiêu")
    assert s["period"] == {"kind": "this_month"}


def test_own_shop_is_not_a_customer():
    s = fix({"type": "number", "measure": "revenue", "where": [{"field": "customer", "op": "eq", "value": "Minh"}],
             "period": {"kind": "this_month"}}, "doanh thu tiem minh thang nay")
    assert "where" not in s


def test_sold_for_how_much_is_revenue_not_profit():
    s = fix({"type": "number", "measure": "gross_profit", "period": {"kind": "this_month"}}, "tháng này bán được bao nhiêu tiền")
    assert s["measure"] == "revenue"


def test_average_per_order_is_aov():
    s = fix({"type": "number", "measure": "revenue", "period": {"kind": "this_month"}}, "trung bình 1 đơn tháng này bao nhiêu")
    assert s["measure"] == "avg_order_value"


def test_status_filter_needs_a_status_word():
    s = fix({"type": "number", "measure": "revenue", "where": [{"field": "status", "op": "eq", "value": "returned"}],
             "period": {"kind": "this_month"}}, "1 đơn đem về bao nhiêu tiền tháng này")
    assert "where" not in s


def test_shop_cancelled_orders():
    s = fix({"type": "number", "measure": "order_count", "where": [{"field": "customer", "op": "eq", "value": "quán"}],
             "period": {"kind": "this_month"}}, "tháng này quán bị hủy mấy đơn")
    assert s["measure"] == "status_count" and s["args"] == {"status": "cancelled"} and not s.get("where")


def test_status_filter_without_return_words_is_kept():
    s = fix({"type": "number", "measure": "order_count", "where": [{"field": "status", "op": "eq", "value": "shipping"}],
             "period": {"kind": "this_month"}}, "tháng này còn mấy đơn đang xử lý")
    assert s["where"] == [{"field": "status", "op": "eq", "value": "shipping"}]


def test_status_filter_kept_for_any_status_word_of_the_rules():
    s = fix({"type": "number", "measure": "order_count", "where": [{"field": "status", "op": "eq", "value": "completed"}],
             "period": {"kind": "this_month"}}, "tháng này hoàn thành mấy đơn")
    assert s["where"] == [{"field": "status", "op": "eq", "value": "completed"}]


def test_status_filter_dropped_without_a_status_word():
    s = fix({"type": "number", "measure": "revenue", "where": [{"field": "status", "op": "eq", "value": "completed"}],
             "period": {"kind": "this_month"}}, "doanh thu tháng này bao nhiêu")
    assert "where" not in s
