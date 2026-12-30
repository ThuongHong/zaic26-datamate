"""Executor tests for the generic rows the public rulebook adds (data/public_test/public_test/rulebook.md); fixture of test_exec.py (as_of Wed 2026-03-18)."""
import pandas as pd
import pytest
from test_exec import FEB, MAR, D, make_canon, run, stock_canon

from datamate.exec.run import ExecError, execute
from datamate.exec.spec import SpecError, validate

BY_DAY = {"measure": "active_days", "by": "customer"}


@pytest.fixture(scope="module")
def canon():
    c = make_canon()
    O = c["tables"]["orders"]
    O["staff"] = ["An", "An", "Bo", "Bo", "An", "Bo", "Bo", "An", "An"]  # o1..o9; counted March orders: o3 Bo, o9 An, o5 An, o6 Bo, o7 Bo
    return c


def test_loyal_customer(canon):
    """'Khách trung thành nhất | khách (xác định như dòng Xác định khách) có nhiều ngày có mua nhất trong kỳ'"""
    # March counted: KH1 buys 03-15 (o4 returned does not count), KH2 03-17 and 03-18; walk-ins excluded
    assert run(canon, type="string", pick={"k": 1}, period=MAR, **BY_DAY) == "Le Binh"
    assert run(canon, type="table", period=MAR, pick={"k": 5}, **BY_DAY)["rows"] == [["Le Binh", 2], ["Nguyen An", 1]]


def test_big_spender_needs_three_orders_arg(canon):
    """'Khách sộp nhất | khách có giá trị trung bình một đơn cao nhất trong kỳ, chỉ xét khách có từ 3 đơn trở lên trong kỳ'"""
    top = lambda mo: run(canon, type="string", measure="avg_order_value", by="customer", pick={"k": 1}, period=MAR, args={"min_orders": mo})
    assert run(canon, type="string", measure="avg_order_value", by="customer", pick={"k": 1}, period=MAR) == "Nguyen An"  # 40000 on 1 order
    assert top(2) == "Le Binh"  # KH2: (15000 + 55000) / 2; KH1 has 1 order
    with pytest.raises(ExecError):
        top(3)  # nobody qualifies
    with pytest.raises(ExecError):
        run(canon, measure="avg_order_value", period=MAR, args={"min_orders": 2})  # needs by


def test_fickle_customer_is_status_count_by_customer(canon):
    """'Khách hay đổi ý nhất | khách có nhiều đơn huỷ nhất trong kỳ'"""
    assert run(canon, type="string", measure="status_count", args={"status": "cancelled"}, by="customer", pick={"k": 1}, period=FEB) == "Le Binh"


def test_favourite_item_counts_orders_not_qty(canon):
    """'Mặt hàng được ưa chuộng nhất | mặt hàng có mặt trong nhiều đơn nhất trong kỳ' (§1 'Số đơn': cancelled and returned orders do not count)"""
    # A is in o3, o5, o7 (3 orders, 9 pieces); C: 9 pieces in 1 order; B: o5, o6 (o4 returned)
    assert run(canon, type="table", measure="order_count", by="item", pick={"k": 3, "output": "table"}, period=MAR)["rows"] == [
        ["Item A", 3], ["Item B", 2], ["Item C", 1]]


def test_busiest_day_and_peak_hour(canon):
    """'Ngày đắt khách nhất | ngày có nhiều đơn nhất trong kỳ'; 'Giờ cao điểm | khung một giờ tròn theo giờ tạo đơn ... Đáp án là giờ bắt đầu khung, type number'"""
    assert run(canon, type="date", measure="order_count", by="day", pick={"k": 1}, period=MAR) == "2026-03-02"  # 5 days with 1 order each: earliest
    assert run(canon, type="number", measure="order_count", by="hour", pick={"k": 1, "output": "key"}, period=MAR) == 9  # 4 orders at 9h, o6 at 15h
    assert run(canon, type="table", measure="order_count", by="hour", pick={"k": 2, "output": "table"}, period=MAR)["rows"] == [[9, 4], [15, 1]]


def test_hardest_working_staff_counts_days(canon):
    """'Nhân viên, thợ chăm chỉ nhất | người có nhiều ngày làm việc nhất trong kỳ; ngày làm việc là ngày có ít nhất một đơn ... do người đó bán hoặc làm'"""
    # Bo: 03-02, 03-17, 03-18 = 3 days; An: 03-03, 03-15 = 2 (o4 returned by Bo on 03-02 is the same day anyway)
    assert run(canon, type="string", measure="active_days", by="staff", pick={"k": 1}, period=MAR) == "Bo"
    assert run(canon, measure="active_days", period=MAR) == 5  # shop-wide distinct days


def test_weekday_average(canon):
    """'Trung bình mỗi ngày thứ X của kỳ | chia cho số ngày thứ X trong kỳ, kể cả ngày không có đơn, phiếu'"""
    mon = [{"field": "weekday", "value": 1}]  # calendar.csv weekday: 1 = Monday .. 7 = Sunday
    assert run(canon, measure="revenue", where=mon, period=MAR) == 30000  # o3 on Mon 03-02
    # Mondays of March up to as_of: 2, 9, 16 -> 3 days, including those without orders
    assert run(canon, measure="revenue", where=mon, period=MAR, args={"per_day": True}) == 10000
    assert run(canon, measure="order_count", where=mon, period=MAR, args={"per_day": True}) == 0.33
    # no weekday filter: all 18 days up to as_of
    assert run(canon, measure="order_count", period=MAR, args={"per_day": True}) == 0.28
    # a complete past month is not clipped: Feb 2026 has 4 Wednesdays (4, 11, 18, 25), o1 is on Tue 02-10
    assert run(canon, measure="order_count", where=[{"field": "weekday", "value": 2}], period=FEB, args={"per_day": True}) == 0.25


def test_main_supplier_counts_receipts_not_money():
    """'Nhà cung cấp chính | nhà cung cấp có nhiều phiếu nhập nhất trong kỳ, bỏ phiếu huỷ. Khác nhà cung cấp nhập nhiều tiền nhất'"""
    c = stock_canon()
    T = c["tables"]
    T["imports"] = pd.concat([T["imports"], pd.DataFrame({"import_id": ["P4", "P5"], "imported_at": [D("2026-03-12")] * 2, "import_total": [10.0, 10.0],
                                                          "import_status": "Đã nhập", "supplier_id": ["N1", "N1"]})], ignore_index=True)
    T["import_lines"] = pd.concat([T["import_lines"], pd.DataFrame({"import_id": ["P4", "P4", "P5"], "item_id": ["A", "B", "A"], "import_unit": "cái",
                                                                    "qty": 1.0, "import_price": 10.0})], ignore_index=True)
    q = lambda m, **k: execute({"type": k.pop("type", "string"), "measure": m, "period": {"kind": "month", "month": "2026-03"}, "by": "supplier", **k}, c, "2026-03-31")["answer"]
    assert q("import_count", pick={"k": 1}) == "N1"  # P1, P4, P5 vs N2: P3 (P2 cancelled)
    assert q("import_total", pick={"k": 1}) == "N2"  # most money is a different supplier
    assert q("import_count", type="table", pick={"k": 2, "output": "table"})["rows"] == [["N1", 3], ["N2", 1]]
    assert q("import_count", type="number", by=None, ) == 4  # P4 has two lines but is one receipt
    assert q("import_count", type="number", by=None, where=[{"field": "item", "value": "Item B"}]) == 1


def test_returned_order_is_out_of_revenue_of_its_order_period(canon):
    """'Đơn thuộc kỳ nào | ... Đơn trả hàng sau kỳ, kể cả trả sau hôm nay, vẫn bị loại khỏi doanh thu kỳ đặt'"""
    c = make_canon()
    O = c["tables"]["orders"]
    O.loc[O.order_id == "o5", "status"] = "returned"  # ordered 03-15, returned later (the status is the state as of today)
    assert run(c, measure="revenue", period=MAR) == 149000 - 40000


def test_delivery_batches_up_to_as_of():
    """'Giao nhiều đợt | tính đến hết hôm nay. ... mỗi đợt của mỗi đơn tính một đợt, kể cả đợt của đơn sau đó trả hàng. Đợt đã chở vẫn tính dù đơn sau đó trả hàng'"""
    c = make_canon()
    c["tables"]["deliveries"] = pd.DataFrame({"order_id": ["o5", "o5", "o4", "o2", "o7"], "delivery_batch": [1, 2, 1, 1, 1],
                                              "delivery_date": [D("2026-03-16"), D("2026-03-18"), D("2026-03-03"), D("2026-03-03"), D("2026-03-25")]})
    # o4 is returned (batch counts), o2 cancelled (out), o7's batch is after as_of (out)
    assert run(c, measure="delivery_batches", period=MAR) == 3


def test_customer_pays_per_order(canon):
    """'Thu máy cũ | Khách phải trả ... chỉ tính đơn không huỷ, không trả (§1)': per_order = mean over the same counted orders"""
    q = lambda **k: run(canon, measure="customer_pays", args={"per_order": True}, **k)
    assert q(period=MAR) == 29800  # o3 30000, o5 40000, o6 15000, o7 55000, o9 9000 (o4 returned)
    assert q(period=FEB) == 35000  # o2 cancelled
    assert run(canon, measure="customer_pays", period=MAR) == 149000
    with pytest.raises(SpecError, match="per_order"):
        run(canon, measure="revenue", period=MAR, args={"per_order": True})


def test_net_qty_import_minus_sold_in_import_unit():
    """'Nhập trừ bán, chênh nhập và bán | phần bán là số lượng của đơn tính vào doanh thu (§1), quy về cùng đơn vị với phần nhập'"""
    c = stock_canon()  # item A sold 2 (03-05) + 4 (03-25) base units
    T = c["tables"]
    T["orders"] = pd.concat([T["orders"], pd.DataFrame({"order_id": ["s3", "s4"], "ordered_at": [D("2026-03-06")] * 2, "status": ["cancelled", "returned"],
                                                        "walk_in": False, "customer_id": "K", "customer_name": "x"})], ignore_index=True)
    T["lines"] = pd.concat([T["lines"], pd.DataFrame({"order_id": ["s3", "s4"], "item_id": "A", "item_name": "Item A", "qty": 50.0, "qty_base": 50.0,
                                                      "unit": "cái", "unit_price": 10.0, "amount": 500.0})], ignore_index=True)
    q = lambda **k: execute({"type": "number", "measure": "net_qty", "period": {"kind": "month", "month": "2026-03"}, "where": [{"field": "item", "value": "Item A"}], **k}, c, "2026-03-31")["answer"]
    il = T["import_lines"]
    T["import_lines"] = il[il["import_id"].isin(["P1", "P2"])]
    assert q() == 4  # 10 - 6; cancelled import P2 (99) and cancelled / returned orders (50 each) excluded
    T["import_lines"] = il[il["import_id"].isin(["P2", "P3"])]
    assert q() == (24 - 6) / 24  # 1 thùng imported; sold 6 cái put in thùng
    T["import_lines"] = il
    assert q(args={"unit": "cái"}) == 10 + 24 - 6  # mixed import units are fine once the unit is asked for
    with pytest.raises(ExecError, match="no common unit"):
        q()
    with pytest.raises(SpecError, match="item"):
        validate({"type": "number", "measure": "net_qty", "period": {"kind": "month", "month": "2026-03"}})

