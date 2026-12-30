import pytest

import functools
from pathlib import Path

from datamate.parse.period_fix import repair as _repair

# rulebook-defined rules need the split's rulebook; tests answer under the Public one
RULEBOOK = (Path(__file__).resolve().parents[1] / "data/train/rulebook.md").read_text(encoding="utf-8")
repair = functools.partial(_repair, rulebook=RULEBOOK)

Q = lambda m: {"kind": "quarter", "year": 2026, "q": m}
D = lambda s: {"kind": "day", "date": s}
M = lambda s: {"kind": "month", "month": s}


@pytest.mark.parametrize("q,period,want", [
    ("Tháng T1/2026 bán bao nhiêu?", Q(1), "2026-01"),
    ("doanh thu th6/2025", Q(6), "2025-06"),
    ("thang 5/2026 bao nhieu", Q(5), "2026-05"),
    ("Doanh thu T4/26?", Q(4), "2026-04"),
    ("doanh thu 8/26 là bao nhiêu", D("2026-08-26"), "2026-08"),
    ("doanh thu 2/26", D("2026-02-26"), "2026-02"),
    ("doanh thu 6-2025", Q(6), "2025-06"),
    ("doanh thu 12-2025", D("2025-12-20"), None),  # day mismatching the digits: untouched
    ("ban 5/2025 nhieu nhat", Q(5), "2025-05"),
])
def test_repair(q, period, want):
    out = repair({"measure": "revenue", "period": period}, q, "2026-06-01")["period"]
    assert out == (M(want) if want else period)


@pytest.mark.parametrize("q,period", [
    ("doanh thu 12/05/2026", D("2026-05-12")), ("doanh thu 02/07/2025", D("2025-07-02")), ("ngày 24/03 bán gì", D("2026-03-24")),
    ("giá 50/100 D50", Q(1)), ("quý 1, T1/2026", Q(1)), ("T1/2026 và T2/2026", Q(1)), ("Q1 8/26", Q(8)),
    ("T3/2025", M("2025-03")),
])
def test_untouched(q, period):
    s = {"measure": "revenue", "period": period}
    assert repair(s, q) == s


def test_items_and_no_mutation():
    s = {"items": [{"period": Q(3)}, {"period": M("2025-01")}]}
    out = repair(s, "T3/2025 va gi", None)
    assert out["items"][0]["period"] == M("2025-03") and out["items"][1] == s["items"][1] and s["items"][0]["period"] == Q(3)


def test_quarter_spellings_stay_quarter():
    sp = {"type": "number", "measure": "revenue", "period": {"kind": "quarter", "year": 2026, "q": 1}}
    for q in ("Quí 1/2026 doanh thu", "quý 1/2026 doanh thu", "Q1/2026 dthu", "Q 1/2026 dthu", "Q.1/2026 dthu"):
        assert repair(sp, q)["period"]["kind"] == "quarter"


def test_repair_shift_pct_vs():
    spec = {"type": "percent", "measure": "revenue", "period": {"kind": "month", "month": "2025-10"},
            "compare": {"kind": "pct_vs", "where": [{"field": "shift", "op": "eq", "value": "afternoon"}]}}
    repaired = repair(spec, "thang 10/25 ca chieu ban hon hay kem ca sang bao nhieu %?")
    assert any(w.get("field") == "shift" and w.get("value") == "morning" for w in repaired["where"])


def test_repair_until_period():
    spec = {"type": "number", "measure": "debt_left", "period": {"until": "2026-04-05"}}
    repaired = repair(spec, "Tính đến hết ngày 05/04/2026, nợ còn lại bao nhiêu?")
    assert repaired["period"] == {"kind": "until", "date": "2026-04-05"}


def test_repair_order_count_cue():
    spec = {"type": "percent", "measure": "cancel_rate", "period": {"kind": "month", "month": "2025-03"}}
    repaired = repair(spec, "ad oi th3/2025 quan minh huy bnhiu don vay")
    assert repaired["type"] == "number" and repaired["measure"] == "status_count" and repaired["args"] == {"status": "cancelled"}


def test_repair_best_selling_qty():
    spec = {"type": "list", "measure": "order_count", "by": "item", "pick": {"k": 3, "order": "desc", "output": "key"},
            "period": {"kind": "month", "month": "2025-10"}}
    repaired = repair(spec, "th10/2025 top 3 mon ban nhiu nhat la mon j vay")
    assert repaired["measure"] == "qty"


def test_repair_customer_debt_count():
    spec = {"type": "number", "measure": "debt_left", "period": {"kind": "until", "date": "2026-07-22"}}
    repaired = repair(spec, "Tính tới hết ngày 22/07/2026, cửa hàng có số khách còn công nợ là bao nhiêu?")
    assert repaired["by"] == "customer" and repaired["having"] == {"op": "gt", "value": 0} and repaired["pick"] == {"output": "count"}


def test_repair_last_week_calendar():
    spec = {"type": "list", "measure": "revenue", "by": "customer", "period": {"kind": "days", "n": 7}}
    repaired = repair(spec, "Tuần rồi khách nào mua nhiều tiền nhất, lấy 3 người?", as_of="2026-08-16")
    assert repaired["period"]["kind"] == "range" and repaired["period"]["from"] == "2026-08-03" and repaired["period"]["to"] == "2026-08-09"


ITEM = [{"field": "item", "op": "eq", "value": "Bánh croissant"}]


@pytest.mark.parametrize("q,unit", [
    ("Cuối ngày hôm nay Bánh mì bơ còn mấy hộp chẵn, mấy cái lẻ?", "hộp"),
    ("Hết hôm nay trong kho còn bao nhiêu hộp Bánh mì bơ nguyên và bao nhiêu cái lẻ?", "hộp"),
    ("ton kho gaviscon cuoi ngay hom nay dc may hop chan va may goi le", "hop"),
    ("Tồn kho Air-X cuối ngày hôm nay được mấy vỉ chẵn và mấy viên lẻ?", "vỉ"),
    ("con may thung chan may chai le", "thung"),
])
def test_whole_and_loose_units_mean_stock_big(q, unit):
    for measure in ("stock", "stock_big"):
        out = repair({"type": "number", "measure": measure, "where": ITEM, "period": {"kind": "today"}}, q, "2026-06-01")
        assert out["measure"] == "stock_big" and out["type"] == "list" and out["args"]["unit"] == unit


def test_stock_big_keeps_the_unit_the_parser_gave():
    out = repair({"type": "list", "measure": "stock_big", "args": {"unit": "vỉ"}, "where": ITEM}, "còn mấy vỉ chẵn mấy viên lẻ", "2026-06-01")
    assert out["args"]["unit"] == "vỉ"


def test_stock_big_without_loose_part_is_plain_stock():
    out = repair({"type": "list", "measure": "stock_big", "where": ITEM, "period": {"kind": "today"}}, "Bánh croissant còn bao nhiêu thùng?", "2026-06-01")
    assert out["measure"] == "stock"


def test_weekday_left_alone_when_two_days_are_named():
    spec = {"type": "number", "measure": "order_count", "where": [{"field": "weekday", "op": "eq", "value": 2}]}
    assert repair(spec, "thứ hai và thứ ba", "2026-08-10")["where"][0]["value"] == 2


@pytest.mark.parametrize("having", [None, {"op": "gte", "value": 10000000}])
def test_day_revenue_threshold_is_having_not_an_order_filter(having):
    spec = {"type": "number", "measure": "revenue", "by": "day", "pick": {"output": "count"}, "period": {"kind": "month", "month": "2026-06"},
            "where": [{"field": "order_revenue", "op": "gte", "value": 10000000}], **({"having": having} if having else {})}
    out = repair(spec, "Tháng 6/2026 shop có bao nhiêu ngày đạt doanh thu từ 10.000.000 đồng trở lên?", "2026-07-01")
    assert out["where"] == [] and out["having"] == {"op": "gte", "value": 10000000}


def test_order_threshold_stays_when_the_question_names_orders():
    spec = {"type": "number", "measure": "order_count", "by": "day", "where": [{"field": "order_revenue", "op": "gte", "value": 500000}]}
    assert repair(spec, "mấy ngày có đơn từ 500k trở lên", "2026-07-01")["where"]


def test_each_side_amount_is_a_list_not_a_compare():
    q = "thang nay don tra tien mat voi don tra vi dien tu, tung ben dthu bnhiu"
    side = lambda v: {"type": "number", "measure": "revenue", "where": [{"field": "payment_method", "op": "eq", "value": v}], "period": {"kind": "this_month"}}
    spec = {**side("cash"), "type": "boolean", "compare": {"kind": "gt", "other": side("ewallet")}}
    assert repair(spec, q) == {"type": "list", "items": [side("cash"), side("ewallet")]}
    grouped = {"type": "table", "measure": "revenue", "where": [{"field": "payment_method", "op": "in", "value": ["cash", "ewallet"]}],
               "period": {"kind": "this_month"}, "by": "payment_method", "pick": {"output": "table"}}
    assert repair(grouped, q) == {"type": "list", "items": [side("cash"), side("ewallet")]}


def test_each_side_keeps_a_real_comparison():
    q = "thang nay don tien mat voi don vi dien tu, ben nao dthu nhieu hon"
    side = lambda v: {"type": "number", "measure": "revenue", "where": [{"field": "payment_method", "op": "eq", "value": v}], "period": {"kind": "this_month"}}
    spec = {**side("cash"), "type": "boolean", "compare": {"kind": "gt", "other": side("ewallet")}}
    assert repair(spec, q) == spec


def test_each_side_bang_is_payment_wording_not_a_table():
    q = "thang 10/2025, dthu cac don tra bang chuyen khoan va cac don tra bang tm moi loai bnhiu"
    grouped = {"type": "table", "measure": "revenue", "where": [{"field": "payment_method", "op": "in", "value": ["transfer", "cash"]}],
               "period": {"kind": "this_month"}, "by": "payment_method", "pick": {"output": "table"}}
    assert repair(grouped, q)["type"] == "list"
    assert repair(grouped, "moi loai doanh thu bao nhieu, cho bang") == grouped


def test_rx_said_as_don_bac_si_and_percent_is_not_a_unit():
    spec = {"type": "number", "measure": "revenue", "where": [{"field": "rx", "op": "eq", "value": False}], "period": {"kind": "month", "month": "2026-01"}}
    assert repair(spec, "Tháng 1/2026 thuốc không cần đơn bác sĩ bán được bao nhiêu tiền?")["where"] == spec["where"]
    share = {"type": "percent", "measure": "qty", "args": {"base_unit": "bịch"}, "period": {"kind": "this_month"}}
    assert repair(share, "Bỉm Bobby tháng này chiếm bao nhiêu phần trăm tổng số bịch bỉm bán ra")["args"]["base_unit"] == "bịch"


def test_order_count_typos_and_shorthand_periods():
    rev = {"type": "number", "measure": "revenue", "period": {"kind": "today"}}
    assert repair(rev, "hnay shop mình cos nhiêu ddown")["measure"] == "order_count"
    assert repair(rev, "soos bill của quý 2/2026 là bnhiu")["measure"] == "order_count"
    assert repair(rev, "hnay doanh thu bao nhieu don")["measure"] == "revenue"
    cnt = {"type": "number", "measure": "order_count", "period": {"kind": "all"}}
    assert repair(cnt, "xem giùm hqua có tổng cộng bao nhiêu đơn")["period"] == {"kind": "yesterday"}
    mon = {"type": "number", "measure": "order_count", "period": {"kind": "month", "month": "2025-03"}}
    assert repair(mon, "số đơn của quys 3/2025 là nhiêu")["period"] == {"kind": "quarter", "year": 2025, "q": 3}


def test_best_sellers_and_totals():
    days = {"type": "list", "measure": "order_count", "period": {"kind": "month", "month": "2025-04"}, "by": "day", "pick": {"k": 5, "output": "key"}}
    out = repair(days, "xem gium cho toi 5 mon ban chay nhat trong thang 4/2025")
    assert out["by"] == "item" and out["measure"] == "qty"
    cnt = {"type": "string", "measure": "order_count", "period": {"kind": "month", "month": "2026-05"}, "by": "item", "pick": {"k": 1, "output": "key"}}
    assert repair(cnt, "xem giùm sp bán dc nhieeuf nhất trong tháng 5 năm 2026 là chi")["measure"] == "qty"
    tab = {"type": "table", "measure": "revenue", "where": [{"field": "item_group", "op": "eq", "value": "trà sữa"}], "period": {"kind": "month", "month": "2025-07"},
           "by": "item", "pick": {"output": "table"}}
    out = repair(tab, "thang 7/2025 cac mat hang thuoc nhom tra sua thu duoc tong cong bao nhieu tien")
    assert out["type"] == "number" and "by" not in out and "pick" not in out
    gp = {"type": "number", "measure": "gross_profit", "period": {"kind": "month", "month": "2026-09"}}
    assert repair(gp, "xem giúp tôi lời gộp tháng 9 nawm 2025", "2026-10-01")["period"] == {"kind": "month", "month": "2025-09"}


def test_stock_big_shapes_shift_and_compare_periods():
    st = {"type": "list", "measure": "stock", "args": {"unit": "xe 4m3"}, "where": [{"field": "item", "op": "eq", "value": "Cát xây tô"}], "period": {"kind": "today"}}
    assert repair(st, "cuoi ngay hom nay Cat san lap trong kho con bao nhiu xe 4m3 chan, le bao nhieu m3")["measure"] == "stock_big"
    st2 = {**st, "args": {"unit": "hộp"}}
    assert repair(st2, "Xem giúp hết hôm nay trong kho còn bao nhiêu hộp Vitamin C hộp 10 vỉ nguyên và bao nhiêu vỉ lẻ?")["measure"] == "stock_big"
    rev = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2025-01"}}
    assert repair(rev, "xem giup tong tien ban cua ca sang thang 1/2025 la bao nhiu")["where"] == [{"field": "shift", "op": "eq", "value": "morning"}]
    pct = {"type": "percent", "measure": "revenue", "period": {"kind": "this_month"}, "compare": {"kind": "pct_change", "vs": "same_period_last_year"}}
    assert repair(pct, "doanh thu tu dau thang nay den het hom nay hon hay kem cung ky th truoc bn %")["compare"]["vs"] == "previous"
    tet = {"type": "percent", "measure": "revenue", "period": {"kind": "tet", "year": 2026}, "compare": {"kind": "pct_change", "vs": "previous"}}
    assert repair(tet, "xem giumf dthu tết năm nay so vs tết năm trc thay đổi mấy phần trăm")["compare"]["vs"] == "same_period_last_year"
    assert repair(tet, "dthu tết năm nay so với trước tết thay đổi mấy phần trăm")["compare"]["vs"] == "previous"


def test_expiring_window_counts_from_the_stated_day():
    spec = {"type": "number", "measure": "expiring_items", "args": {"n": 90}, "period": {"kind": "until", "date": "2026-09-26"}}
    q = "tinh den het ngay 28/06/2026, co bao nhieu mat hang con lo ton sap het han trong 90 ngay toi, tuc han dung tu 28/06/2026 den het 26/09/2026"
    assert repair(spec, q)["period"] == {"kind": "until", "date": "2026-06-28"}


def test_today_as_a_filter_bound_keeps_all():
    spec = {"type": "number", "measure": "order_count", "where": [{"field": "due_date", "op": "gt", "value": "today"}], "period": {"kind": "all"}}
    assert repair(spec, "Tính tới hnay, có mấy đơn bán chịu mà ngày phải trả còn sau hôm nay?")["period"] == {"kind": "all"}
    assert repair({**spec, "where": []}, "Tới hôm nay có mấy đơn bán chịu?")["period"] == {"kind": "all"}


def test_rulebook_rules_need_their_definition_in_the_split_rulebook():
    spec = {"type": "string", "measure": "order_count", "period": {"kind": "month", "month": "2026-05"}, "by": "item", "pick": {"k": 1, "output": "key"}}
    q = "sp bán chạy nhất tháng 5/2026 là gì"
    assert repair(spec, q)["measure"] == "qty"
    trace = []
    assert _repair(spec, q, rulebook="| Bán chạy | theo doanh thu |", trace=trace)["measure"] == "order_count"
    assert trace == ["-3"]


def test_end_of_today_states_keep_their_period():
    spec = {"type": "number", "measure": "instalments_left", "period": {"kind": "all"}}
    assert repair(spec, "Đến hết hôm nay, khách Ông Hiếu Anh còn thiếu bao nhiêu tiền góp?")["period"] == {"kind": "all"}
    assert repair({**spec, "measure": "order_count"}, "hqua có tổng cộng bao nhiêu đơn")["period"] == {"kind": "yesterday"}
