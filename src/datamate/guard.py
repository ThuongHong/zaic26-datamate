"""G0 rulebook guard (docs/experiments/2026-10-29-generalisation-probe.md §1). Pure CPU, no data access.

A spec cites the rulebook sections/rows its executor path relies on (RULES_USED, built against the TRAIN rulebook).
`guard` returns the cited refs whose current hash is in neither the frozen train hashes nor COMPATIBLE, or that are
missing. Callers set status `guard` when the list is non-empty. A ref is `section` (whole section) or `section :: row`.
"""
import functools
import hashlib
import itertools
import json
import re
import unicodedata
from pathlib import Path

from datamate.exec.run import MONEY
from datamate.exec.spec import EXEC_ONLY_MEASURES, MEASURES

SEP = " :: "
TRAIN_JSON = Path(__file__).with_name("guard_train.json")
PREAMBLE = "preamble"
_SEPARATOR = re.compile(r"^\s*:?-{2,}:?\s*$")
_BULLET = re.compile(r"^\s*[-*]\s+\*\*(.+?):?\*\*:?\s*(.*)$")  # "- **Label:** text" rows (rulebook §9 rules)


def h12(text: str) -> str:
    t = " ".join(unicodedata.normalize("NFC", text).split())
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:12]


def parse_rulebook(text: str) -> dict:
    """{section: {"hash", "text", "rows": {label: {"hash", "text"}}}}. Sections = markdown headings of level >= 2
    (the level-1 title differs per split and is ignored; text before the first heading is section "preamble").
    A heading that repeats an earlier one (an industry listed again under a glossary's "Theo ngành") is named after its
    parent heading, "parent / name", so the first section keeps its name; a name still taken gets " (2)", " (3)", ...
    Rows = table rows `| label | text |` (header and separator skipped) and bullets `- **label:** text`."""
    secs: dict[str, dict] = {}
    cur, table, path = PREAMBLE, [], []  # path: (level, name) of the open headings, outermost first

    def open_section(name):
        if name in secs and len(path) > 1:
            name = f"{path[-2][1]} / {name}"
        base, k = name, 2
        while name in secs:
            name, k = f"{base} ({k})", k + 1
        secs[name] = {"lines": [], "rows": {}}
        return name

    def add_row(label, body):
        rows = secs[cur]["rows"]
        if label in rows:
            raise ValueError(f"duplicate row {label!r} in section {cur!r}")
        rows[label] = {"hash": h12(f"{label} | {body}"), "text": body}

    def flush():
        # drop the header row of a table whose second line is a separator
        if len(table) >= 2 and all(_SEPARATOR.match(c) for c in table[1]):
            body = table[2:]
        else:
            body = table
        for cells in body:
            add_row(cells[0], " | ".join(cells[1:]))
        table.clear()

    open_section(PREAMBLE)
    for line in text.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
        if m:
            flush()
            if len(m[1]) == 1:
                continue
            path = [p for p in path if p[0] < len(m[1])] + [(len(m[1]), m[2].strip())]
            cur = open_section(m[2].strip())
            continue
        secs[cur]["lines"].append(line)
        if line.lstrip().startswith("|"):
            table.append([c.strip() for c in line.strip().strip("|").split("|")])
            continue
        flush()
        if b := _BULLET.match(line):
            add_row(b[1].strip(), b[2].strip())
    flush()
    return {n: {"hash": h12("\n".join(s["lines"])), "text": "\n".join(s["lines"]).strip(), "rows": s["rows"]}
            for n, s in secs.items()}


def hashes(parsed: dict) -> dict:
    """{ref: hash} for every section and every row."""
    out = {}
    for n, s in parsed.items():
        out[n] = s["hash"]
        out.update({f"{n}{SEP}{r}": v["hash"] for r, v in s["rows"].items()})
    return out


def freeze(rulebook_path, out=TRAIN_JSON):
    """Write the frozen train baseline. Run once by hand; a test checks it against data/train/rulebook.md."""
    h = hashes(parse_rulebook(Path(rulebook_path).read_text(encoding="utf-8")))
    Path(out).write_text(json.dumps(h, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")


TRAIN = json.loads(TRAIN_JSON.read_text(encoding="utf-8"))

# Reviewed versions accepted besides TRAIN: {"section", "row" (None = whole section), "hash", "reason"}. Filled by the reviewer only.
# No public_test content ships with the solution (FAQ 2026-11-09: the public test is used neither for training nor at
# inference). A cited row is accepted when the split's rulebook has it (section and row label), whatever its text;
# see _bad_refs. COMPATIBLE stays as the hook for reviewed versions and is empty.
COMPATIBLE: list[dict] = []

S1, S2, S3, S4, S5 = ("1. Đơn hàng và doanh thu", "2. Thời gian", "3. Xếp hạng", "4. Công nợ", "5. Kho, nhập hàng, giá vốn")
S7, S8, S9, S10 = "7. Không trả lời được", "8. Cách ghi trong file", "9. Đáp án và chấm điểm", "10. Từ ngữ"
CF, PH, VL = "Cà phê", "Nhà thuốc", "Vật liệu xây dựng"
MB, SX, DT = "Mẹ và bé", "Sửa xe", "Cửa hàng điện thoại"

# feature -> [(section, row label | None = whole section)]; `path:line` = executor/normaliser code the entry covers.
RULES_USED = {
    # normaliser conventions, applied to every spec (see features())
    "global": [
        (PREAMBLE, None),                       # run.py:85-88 orders after as_of ignored; status from the order (preamble)
        (S8, "Ô để trống ở các dòng sau của cùng một nhóm dòng"),  # canon.py:233-241 fill-down of order-level roles
        (S8, "Trạng thái đơn"),                 # canon.py:26-47,272-281 map_status to the four statuses; run.py:22 COUNTED
        (S8, "Hai dòng của **cùng một đơn** giống nhau ở mọi ô"),      # canon.py:242-247 dup lines of one order dropped
        (S8, "Bảng không ghi theo đơn"),        # canon.py:215-217 no_order tables keep identical rows
        (S8, "Ngày không ghi năm"),             # canon.py:148,206 sheet year for dates without year
        (S8, "Tên gọi, nhãn"),                  # run.py:153-157,226 item alias; run.py:235-242 customer name match
        (S10, "Đơn vị cơ bản, đơn vị lớn"),     # canon.py:295-343 qty_base from unit conversions
    ],
    "measure:revenue": [(S1, "Đơn thuộc kỳ nào"), (S1, "Đơn tính vào doanh thu"), (S1, "Doanh thu một đơn"), (S1, "Bán được bao nhiêu tiền, thu về bao nhiêu tiền"),
                        (S3, "Mặt hàng")],      # run.py:402-406 Σ amount of COUNTED; :164,414 service fee kept in revenue
    "measure:order_count": [(S1, "Đơn thuộc kỳ nào"), (S1, "Số đơn"), (S1, "Đơn tính vào doanh thu"), (S3, "Mặt hàng")],  # run.py:427-429,409-417 COUNTED orders; service lines not items
    "measure:avg_order_value": [(S1, "Đơn thuộc kỳ nào"), (S1, "Doanh thu một đơn"), (S3, "Giá trị trung bình một đơn"), (S9, "Làm tròn")],  # run.py:432-433 revenue/order_count
    "measure:cancel_rate": [(S1, "Đơn thuộc kỳ nào"), (S1, "Tỉ lệ đơn huỷ trong kỳ"), (S1, "Đơn bị huỷ")],  # run.py:444-452 cancelled / all statuses, 2 dp
    "measure:status_count": [(S1, "Đơn thuộc kỳ nào"), (S1, "Đơn bị huỷ"), (S8, "Trạng thái đơn")],  # run.py:436-441 orders with args.status
    "measure:customer_count": [(S1, "Đơn thuộc kỳ nào"), (S1, "Số đơn"), (S3, "Xác định khách")],  # run.py:455-461 distinct ckey of COUNTED orders; walk-in out
    "measure:qty": [(S1, "Đơn thuộc kỳ nào"), (S3, "Bán chạy"), (S3, "Bán được bao nhiêu <đơn vị>"), (S3, "Mặt hàng"), (S10, "Đơn vị cơ bản, đơn vị lớn")],  # run.py:464-474 Σ qty_base, base_unit filter, no service
    "measure:gross_profit": [(S1, "Đơn thuộc kỳ nào"), (S5, "Lãi gộp"), (S5, "Giá vốn"), (S3, "Hàng lời nhất")],  # run.py:477-492 qty × line cost; catalog cost fallback
    "measure:net_profit": [(S5, "Lãi ròng một tháng"), (S5, "Lãi gộp")],  # run.py:495-496 (needs expenses table; raises today)
    "measure:unit_price": [(S1, "Đơn thuộc kỳ nào"), (S5, "Giá bán X ngày D")],  # run.py:499-506 unit_price per base unit, all statuses, before line discount
    "measure:import_total": [(S5, "Tiền nhập hàng trong kỳ")],  # run.py:606-621 Σ import slips by date, cancelled out (:547,559)
    "measure:avg_import_price": [(S5, "Giá nhập bình quân một mặt hàng trong tháng")],  # run.py:624-631 Σ amount / Σ qty
    "measure:import_qty": [(S5, "Nhập trừ bán, chênh nhập và bán"), (S5, "Tiền nhập hàng trong kỳ"), (S10, "Đơn vị cơ bản, đơn vị lớn")],  # run.py:634-663 converted to args.unit
    "measure:net_qty": [(S1, "Đơn thuộc kỳ nào"), (S5, "Nhập trừ bán, chênh nhập và bán"), (S10, "Đơn vị cơ bản, đơn vị lớn")],  # run.py m_net_qty: Σ import qty - Σ sold qty of counted orders, in the import unit
    "args:per_order": [(DT, "Thu máy cũ")],  # run.py m_customer_pays: Σ customer-pays / counted orders
    "measure:debt_left": [(S2, "Đến hết ngày X, tính đến hôm nay"), (S4, "Đơn được tính vào nợ"), (S4, "Nợ một đơn tại ngày X"), (S4, "Đơn COD, đơn bán qua sàn TMĐT"),
                          (S4, "Nợ theo khách")],  # run.py:737-777 orders not cancelled, no COD/market, order_total - payments, left > 0
    "measure:debt_added": [(S1, "Đơn thuộc kỳ nào"), (S4, "Nợ thêm, trả nợ, thu nợ trong kỳ")],  # run.py:804-815 debt orders, total minus same-day payments
    "measure:debt_collected": [(S4, "Nợ thêm, trả nợ, thu nợ trong kỳ")],  # run.py:818-829 payments after the order day within period
    "measure:debt_age": [(S2, "Đến hết ngày X, tính đến hôm nay"), (S4, "Tuổi nợ"), (S4, "Đơn COD, đơn bán qua sàn TMĐT")],  # run.py:779-790 days from order date to X
    "measure:stock": [(S2, "Đến hết ngày X, tính đến hôm nay"), (S5, "Mặt hàng hết hàng cuối ngày")],  # run.py:666-708 end-of-data stock replayed back to X
    "measure:stock_big": [(S2, "Đến hết ngày X, tính đến hôm nay"), (S5, "Tồn theo đơn vị lớn")],  # run.py:711-724 [big, rest in base unit]
    "measure:stock_value": [(S2, "Đến hết ngày X, tính đến hôm nay"), (S5, "Giá trị hàng tồn kho")],  # run.py:727-734 Σ stock × catalog cost, stock > 0
    "measure:expiring_value": [(S2, "Đến hết ngày X, tính đến hôm nay"), (PH, "Hàng hết hạn trong N ngày tới")],  # run.py _lots: remaining stock of lots expiring in D..D+N x the lot's own import price per base unit
    "measure:expiring_lots": [(S2, "Đến hết ngày X, tính đến hôm nay"), (PH, "Hàng hết hạn trong N ngày tới")],
    "measure:expiring_items": [(S2, "Đến hết ngày X, tính đến hôm nay"), (PH, "Hàng hết hạn trong N ngày tới")],
    "measure:nearest_expiry": [(S2, "Đến hết ngày X, tính đến hôm nay"), (PH, "Lô gần hết hạn nhất của một thuốc")],  # run.py m_nearest_expiry: earliest expiry among in-stock unexpired lots
    "measure:delivered_qty": [(VL, "Giao nhiều đợt")],  # run.py m_delivered_qty: delivered base units of orders placed in the period
    "measure:delivery_batches": [(VL, "Giao nhiều đợt")],  # run.py:509-523 (order, batch) with delivery date in period, cancelled out
    "measure:price_effect": [(S5, "Hiệu ứng tăng giá"), (S2, "N ngày gần nhất")],  # run.py:526-531 qty N days from D vs N days before
    # rows a split rulebook may add beyond TRAIN: a feature is enabled only where the split's rulebook has its row label (no hashes kept)
    "measure:active_days": [(S1, "Đơn thuộc kỳ nào"), (S3, "Khách trung thành nhất"), (S3, "Nhân viên, thợ chăm chỉ nhất")],  # run.py m_active_days distinct days with a COUNTED order
    "measure:cash_in": [(S1, "Báo cáo tiền mặt theo ca")],  # run.py m_cash_in: cash payments by payment time, debt repayments included
    "measure:import_count": [(S5, "Nhà cung cấp chính")],  # run.py m_import_count non-cancelled receipts
    "by:hour": [(S3, "Giờ cao điểm")],  # run.py key(): order creation hour, answer = start hour
    "where:weekday": [(S2, "Trung bình mỗi ngày thứ X của kỳ")],  # run.py _one: calendar.csv weekday 1=Mon..7=Sun
    "args:per_day": [(S2, "Trung bình mỗi ngày thứ X của kỳ")],  # run.py _value: divide by the weekday-X days of the period up to as_of
    "measure:voucher_total": [(MB, "Tiền giảm voucher, tiền giảm nhờ dùng điểm, phí ship")],  # run.py _extra_total: positive voucher money of counted invoices by invoice date
    "measure:points_total": [(MB, "Tiền giảm voucher, tiền giảm nhờ dùng điểm, phí ship")],
    "measure:ship_total": [(MB, "Tiền giảm voucher, tiền giảm nhờ dùng điểm, phí ship")],
    "measure:new_members": [(MB, "Khách thành viên mới trong tháng")],  # run.py m_new_members: member rows with registration date in the period
    "measure:warranty_rate": [(SX, "Bảo hành"), (DT, "Bảo hành")],  # run.py m_warranty_rate: repair tickets (phones: see the phone entries below)
    "measure:plate_count": [(SX, "Dòng xe, biển số")],  # run.py m_plate_count: distinct plates, warranty-only visits included
    "measure:repeat_plates": [(SX, "Khách quen, xe tới nhiều lần")],  # run.py m_repeat_plates: plates with >= 2 paying tickets
    "measure:commission": [(SX, "Lượt xe, phiếu")],  # run.py m_commission: README DanhSachTho %, no rulebook row of its own: gated by the tickets row
    "where:job": [(SX, "Việc ghi trong ô Làm gì")],  # exec/jobs.py
    "where:warranty": [(SX, "Bảo hành")], "where:model": [(SX, "Dòng xe, biển số")], "where:plate": [(SX, "Dòng xe, biển số")],
    "by:model": [(SX, "Dòng xe, biển số")], "by:plate": [(SX, "Dòng xe, biển số")],
    "measure:tradein_total": [(DT, "Thu máy cũ")], "measure:customer_pays": [(DT, "Thu máy cũ")], "where:tradein": [(DT, "Thu máy cũ")],  # run.py _order_money
    "measure:instalments_due_count": [(DT, "Trả góp")], "measure:warranty_devices": [(DT, "Bảo hành")], "measure:warranty_count": [(SX, "Bảo hành"), (DT, "Bảo hành")],  # run.py m_instalments_due_count / _visits
    "measure:overdue_customers": [(DT, "Trả góp")], "measure:instalments_due": [(DT, "Trả góp")], "measure:instalments_left": [(DT, "Trả góp")], "measure:instalments_overdue": [(DT, "Trả góp")],  # run.py _instal_state
    "where:model_line": [(DT, "Dòng máy, hãng")], "by:model_line": [(DT, "Dòng máy, hãng")], "by:brand": [(MB, "Số sữa, size bỉm"), (DT, "Dòng máy, hãng")],
    "where:brand": [(MB, "Số sữa, size bỉm"), (DT, "Dòng máy, hãng")],  # run.py _one brand: catalogue Hãng
    "args:min_orders": [(S3, "Khách sộp nhất")],  # run.py m_avg_order_value: groups with >= N orders
    # period kinds (exec/period.py)
    "period:day": [(S2, "Ngày X, hôm nay, hôm qua")],  # period.py:54
    "period:today": [(S2, "Ngày X, hôm nay, hôm qua")],  # period.py:60
    "period:yesterday": [(S2, "Ngày X, hôm nay, hôm qua")],  # period.py:62
    "period:range": [(S2, "Từ X đến Y, nhóm X–Y")],  # period.py:56
    "period:until": [(S2, "Đến hết ngày X, tính đến hôm nay")],  # period.py:58
    "period:this_week": [(S2, "Tuần")],  # period.py:64 Monday -> today
    "period:last_week": [(S2, "Tuần")],  # period.py:66 full Mon-Sun
    "period:month": [(S2, "Tháng M/Y"), (S2, "Tháng M, quý Q không ghi năm")],  # period.py:77-86 incl. month without year
    "period:quarter": [(S2, "Tháng M, quý Q không ghi năm")],  # period.py:87-90 calendar quarters
    "period:year": [(S2, "Tháng M/Y")],  # period.py:76 whole calendar year
    "period:this_month": [(S2, "Tháng này")],  # period.py:70 day 1 -> today
    "period:last_month": [(S2, "Tháng M/Y")],  # period.py:72 whole previous month
    "period:last_n_days": [(S2, "N ngày gần nhất")],  # period.py:73 n days incl. today
    "period:ytd": [(S2, "Từ đầu năm, từ đầu năm tới nay")],  # period.py:75 01/01 -> today
    "period:tet": [(S2, "Tết năm Y, dịp Tết, mùa Tết")],  # period.py:39-46,91-94 23 tháng Chạp -> mùng 10 via calendar.csv
    "period:all": [(S2, "Đến hết ngày X, tính đến hôm nay")],  # period.py:52 no restriction, up to today
    # comparison kinds (run.py:933-960, period.py previous/last_year)
    "compare:pct_change": [(S1, "Phần trăm thay đổi, tăng trưởng"), (S2, "Tháng này")],  # run.py:943-950; previous() same-days rule
    "compare:diff": [(S1, "Chênh lệch, hơn / kém, tăng / giảm bao nhiêu (số, không phải %)")],  # run.py:948 cur - base
    "compare:share": [(S1, "Doanh thu theo nhóm khách")],  # run.py:951-953 denominator = whole shop incl. walk-in
    "compare:pct_vs": [(S2, "Ca sáng, ca chiều"), (S1, "Phần trăm thay đổi, tăng trưởng")],  # run.py:954-958 base = morning
    "compare:trend": [(S1, "Phần trăm thay đổi, tăng trưởng")],  # run.py:938-941 strictly monotonic values
    "compare:gt": [(S3, "Mặt hàng")],  # run.py:959-961 value comparison
    "compare:previous": [(S1, "Phần trăm thay đổi, tăng trưởng")],  # run.py:943 previous period of same length
    "compare:same_period_last_year": [(S1, "Phần trăm thay đổi, tăng trưởng")],  # run.py:945 period.last_year
    # filters and groupings
    "where:shift": [(S2, "Ca sáng, ca chiều")],  # run.py:22-23,294 06:00-13:59 / 14:00-21:59
    "where:size": [(CF, "Size M, size L")],  # run.py:297 name ends with (M)/(L), case-insensitive
    "where:walk_in": [(S1, "Doanh thu theo nhóm khách"), (S3, "Xác định khách")],  # run.py:290 walk-in flag
    "where:customer": [(S3, "Xác định khách")],  # run.py:235-243 code or accent/space-insensitive name
    "where:customer_group": [(S1, "Doanh thu theo nhóm khách")],  # run.py:108 walk-in has no group
    "where:channel": [(S4, "Đơn COD, đơn bán qua sàn TMĐT")],  # run.py:25,745 MARKET channel class
    "where:payment_method": [(S1, "Doanh thu theo hình thức thanh toán")],  # run.py:56-65,_pm cash/transfer/ewallet/cod/debt classes
    "where:item": [(S3, "Mặt hàng"), (S8, "Tên gọi, nhãn")],  # run.py:226 item alias match
    "where:item_group": [(S3, "Nhóm hàng")],
    "where:rx": [(PH, "Thuốc kê đơn")],  # run.py _one rx: kê đơn flag from the drug list, others not rx
    "where:ingredient": [(PH, "Doanh thu theo hoạt chất")],  # run.py _one ingredient: exact string, combination its own class  # run.py:189-199 group from item_attr, exact group name
    "where:staff": [(S3, "Nhân viên bán giỏi nhất")],  # run.py staff filter
    "where:order_revenue": [(S1, "Doanh thu một đơn")],  # run.py order-level revenue filter
    "where:supplier": [(S5, "Tiền nhập hàng trong kỳ")],  # run.py:570-582 supplier filter on imports
    "where:status": [(S1, "Đơn bị huỷ"), (S8, "Trạng thái đơn")],  # run.py status filter
    "where:debt_age": [(S4, "Tuổi nợ")],  # run.py _open_debt: days from order date to X
    "op:strict": [(S2, "Quá N, hơn N, trên N, dưới N")],  # run.py:858-861 _having gt/lt exclude N, gte/lte include N
    "by:week": [(S2, "Tuần")],  # run.py:314-315 week starts Monday
    "by:shift": [(S2, "Ca sáng, ca chiều")],  # run.py:324
    "by:item": [(S3, "Mặt hàng")],  # run.py:317 service lines are not items
    "by:item_group": [(S3, "Nhóm hàng")],  # run.py:319
    "by:customer": [(S3, "Xác định khách")],  # run.py:91-94 customer key
    "by:customer_group": [(S1, "Doanh thu theo nhóm khách")],  # run.py:108
    "by:payment_method": [(S1, "Doanh thu theo hình thức thanh toán")],  # run.py:56-65
    "by:staff": [(S3, "Nhân viên bán giỏi nhất")],  # run.py staff key
    "by:supplier": [(S5, "Tiền nhập hàng trong kỳ")],  # run.py:594-603
    "by:day": [(S2, "Ngày X, hôm nay, hôm qua")],  # run.py:310 calendar day of the order
    "by:month": [(S2, "Tháng M/Y")],  # run.py:312 calendar month
    "by:channel": [(S4, "Đơn COD, đơn bán qua sàn TMĐT")],  # run.py:25 MARKET channel class
    "by:order": [(S1, "Số đơn")],  # run.py:329 one group per order
    "by:table": [(S8, "Tên gọi, nhãn")], "where:table": [(S8, "Tên gọi, nhãn")],  # run.py:280,331 data labels, no own rule
    "where:area": [(S8, "Tên gọi, nhãn")],  # run.py:280 data label, no own rule
    "where:branch": [(S8, "Tên gọi, nhãn")], "by:branch": [(S8, "Tên gọi, nhãn")],  # run.py _one / key(): the order's branch code, a data label
    "pick": [(S9, "Bằng nhau"), (S9, "Danh sách")],  # run.py:852-856,911-930 ties by key ascending, top-k desc
    "args:sold_before": [(S5, "Mặt hàng không bán được trong kỳ (ế)")],
    # general aggregates over the train rules they rest on (counted orders, import slips, calendar days); a split's own
    # definitions of them reach the parser through guard.split_rules
    "measure:active_days": [(S1, "Đơn thuộc kỳ nào"), (S1, "Đơn tính vào doanh thu")],  # run.py m_active_days: distinct days with a counted order
    "measure:import_count": [(S5, "Tiền nhập hàng trong kỳ")],  # run.py m_import_count: non-cancelled receipts
    "by:hour": [(S1, "Đơn thuộc kỳ nào")],  # run.py key(): hour of the order time
    "where:weekday": [(S2, "Tuần")],  # run.py _one: calendar.csv weekday 1 = Monday .. 7 = Sunday
    "args:per_day": [(S2, "Ngày X, hôm nay, hôm qua")],  # run.py _value: divided by the calendar days of the period up to today
    "args:min_orders": [(S3, "Giá trị trung bình một đơn")],  # run.py m_avg_order_value: groups with >= N counted orders
    # general shop measures (2026-11-12, train rulebook rows only)
    "measure:discount_total": [(S1, "Đơn tính vào doanh thu"), (S1, "Doanh thu một đơn")],  # run.py m_discount_total: line + order discounts of COUNTED orders
    "measure:refund_total": [(S1, "Đơn tính vào doanh thu"), (S1, "Đơn thuộc kỳ nào")],  # run.py m_refund_total: refunds by order date
    "measure:expense_total": [(S5, "Lãi ròng một tháng")],  # run.py m_expense_total: the expense book §5 subtracts
    "measure:raw": [(PREAMBLE, None)], "by:raw": [(PREAMBLE, None)],  # run.py m_raw: an open-table aggregate as recorded; only the as_of cut-off applies
    "where:expense_group": [(S5, "Lãi ròng một tháng")], "by:expense_group": [(S5, "Lãi ròng một tháng")],
    "measure:items_per_order": [(S1, "Số đơn"), (S3, "Bán chạy")],  # run.py m_items_per_order: qty / order_count
    "measure:distinct_items": [(S1, "Đơn tính vào doanh thu"), (S3, "Mặt hàng")],  # run.py m_distinct_items
    "measure:new_customers": [(S1, "Số đơn"), (S3, "Xác định khách")],  # run.py m_new_customers: first COUNTED order in the period
    "measure:returning_customers": [(S1, "Số đơn"), (S3, "Xác định khách")],
    "measure:inactive_customers": [(S1, "Số đơn"), (S3, "Xác định khách"), (S2, "N ngày gần nhất")],  # run.py:899-909 items sold before the period
    # output formatting (run.py:864-878)
    "fmt:money": [(S9, "Làm tròn"), (S9, "Số, phần trăm")],  # run.py:20,874 MONEY -> integer đồng, round_half_up
    "fmt:percent": [(S9, "Số, phần trăm"), (S9, "Làm tròn")],  # run.py:870 percent -> 2 dp
    "type:number": [(S9, "number")], "type:percent": [(S9, "percent")], "type:date": [(S9, "date")],
    "type:boolean": [(S9, "boolean")], "type:string": [(S9, "string")], "type:list": [(S9, "list")], "type:table": [(S9, "table")],
    "type:unanswerable": [(S7, None), (S9, "unanswerable")],  # run.py:970-971 Unanswerable raised on missing tables/columns/data
}


def _walk(spec, feats):
    t = spec.get("type")
    feats.add(f"type:{t}")
    if t == "unanswerable":
        return
    for s in spec.get("items") or []:
        _walk(s, feats)
    if "items" in spec:
        return
    if "expr" in spec:
        for k in ("a", "b"):
            _walk(spec["expr"][k], feats)
        return
    m = spec["measure"]
    feats.add(f"measure:{m}")
    if m in MONEY:
        feats.add("fmt:money")
    if t == "percent" or m in {"cancel_rate", "price_effect", "warranty_rate"}:
        feats.add("fmt:percent")
    periods = [spec.get("period")]
    c = spec.get("compare")
    if c:
        feats.add(f"compare:{c['kind']}")
        periods += c.get("periods") or []
        vs = c.get("vs", "previous" if c["kind"] in {"pct_change", "diff"} else None)
        if isinstance(vs, dict):
            periods.append(vs)
        elif vs:
            feats.add(f"compare:{vs}")
        for w in c.get("where") or c.get("denom_where") or []:
            feats.add(f"where:{w['field']}")
        if isinstance(c.get("other"), dict):
            _walk(c["other"], feats)
    for p in periods:
        if p:
            feats.add(f"period:{p['kind']}")
    for w in spec.get("where") or []:
        feats.add(f"where:{w['field']}")
        if w.get("op", "eq") in {"gt", "lt"}:
            feats.add("op:strict")
    if (spec.get("having") or {}).get("op") in {"gt", "lt"}:
        feats.add("op:strict")
    if spec.get("by"):
        feats.add(f"by:{spec['by']}")
    if spec.get("pick"):
        feats.add("pick")
    for a in ("sold_before", "per_day", "min_orders", "per_order"):
        if (spec.get("args") or {}).get(a):
            feats.add(f"args:{a}")


def features(spec: dict) -> set[str]:
    """Feature names of a DSL v1 spec (exec/spec.py); always includes "global". Raises on an unknown measure."""
    f = {"global"}
    if spec.get("type") != "unanswerable" and "items" not in spec and "expr" not in spec and spec.get("measure") not in MEASURES | EXEC_ONLY_MEASURES:
        raise ValueError(f"unknown measure {spec.get('measure')!r}")
    for k in ("a", "b") if "expr" in spec else ():
        features(spec["expr"][k])  # an unknown measure inside a part raises too
    _walk(spec, f)
    return f


def refs(spec: dict, rules=None) -> set[tuple]:
    """Cited (section, row|None) pairs of a spec. A feature without an entry is an error: RULES_USED must be extended."""
    rules = RULES_USED if rules is None else rules
    out = set()
    for f in features(spec):
        if f not in rules:
            raise KeyError(f"feature {f!r} has no RULES_USED entry")
        out.update(rules[f])
    return out


def _ref(section, row):
    return section if row is None else f"{section}{SEP}{row}"


def _ok_hashes(compatible):
    ok: dict[str, set] = {}
    for c in COMPATIBLE if compatible is None else compatible:
        ok.setdefault(_ref(c["section"], c.get("row")), set()).add(c["hash"])
    return ok


def _bad_refs(cited, cur, ok):
    """Cited (section, row) refs that are absent from `cur` (the split's rulebook). `ok` (reviewed hashes) is unused: no row
    version is shipped with the solution, a row present in the split's rulebook is read as the definition to apply."""
    return [r for r in (_ref(s, w) for s, w in sorted(cited, key=lambda r: (r[0], r[1] or ""))) if r not in cur]


def novel_rows(parsed: dict, compatible=None) -> list[dict]:
    """H2 router input: rows of the split's rulebook that are new vs TRAIN or changed, minus reviewed COMPATIBLE versions."""
    cur, ok = hashes(parsed), _ok_hashes(compatible)
    return [{"section": s, "row": r, "text": v["text"]} for s, sec in parsed.items() for r, v in sec["rows"].items()
            if cur[(ref := _ref(s, r))] != TRAIN.get(ref) and cur[ref] not in ok.get(ref, ())]


def split_rules(parsed: dict, limit=8000) -> str:
    """Prompt text of what this split's rulebook says beyond TRAIN: whole sections TRAIN does not have, then the new or changed
    rows of the other sections. Empty on a rulebook identical to TRAIN (the parse prompt stays byte-identical there)."""
    new = [n for n in parsed if n not in TRAIN and parsed[n]["text"]]
    parts = [f"## {n}\n{parsed[n]['text']}" for n in new]
    parts += [f"- [{r['section']}] **{r['row']}**: {r['text']}" for r in novel_rows(parsed) if r["section"] not in new]
    return "\n".join(parts)[:limit]


def cards(parsed: dict) -> list[dict]:
    """Rule cards of a rulebook: {section, term, text, key}; key = hash of the whitespace-normalised `term | text`."""
    return [{"section": n, "term": t, "text": r["text"], "key": r["hash"]} for n, s in parsed.items() for t, r in s["rows"].items()]


def enabled(parsed: dict, compatible=None, rules=None) -> set[str]:
    """Features (RULES_USED keys) whose cited rule cards are all present in this split's rulebook with a train or reviewed text."""
    rules = RULES_USED if rules is None else rules
    cur, ok = hashes(parsed), _ok_hashes(compatible)
    return {f for f, cited in rules.items() if not _bad_refs(cited, cur, ok)}


def guard(spec: dict, rulebook_parsed: dict, compatible=None, rules=None) -> list[str]:
    """Cited refs that are missing from the rulebook or whose hash is in neither TRAIN nor `compatible`. Empty = pass."""
    cur, ok = hashes(rulebook_parsed), _ok_hashes(compatible)
    cited = refs(spec, rules)
    bad = _bad_refs(cited, cur, ok)
    # a row added to any cited section is a rule the executor never saw (plan §1: "rows added to a cited section")
    secs = {sec for sec, _ in cited}
    bad += sorted(k for k in cur if SEP in k and k.split(SEP)[0] in secs and k not in TRAIN
                  and cur[k] not in ok.get(k, ()) and k not in bad)
    return bad


BIGRAMS_JSON = Path(__file__).with_name("guard_train_bigrams.json")
PLACEHOLDER = re.compile(r"\b[XNDMYQ]\b")  # a lone capital in a rulebook label stands for a value (Ngày X, Tháng M/Y)


@functools.lru_cache(maxsize=8192)  # term_guard re-tokenises the whole rulebook per question
def _tokens(text):
    from datamate.parse.mask import _plain
    return tuple(re.findall(r"[a-z0-9]+", _plain(text)))


def bigrams(text: str, placeholders=True) -> set[str]:
    """Adjacent accent-stripped word pairs; a placeholder breaks the chain (rulebook text only)."""
    parts = PLACEHOLDER.split(text) if placeholders else [text]
    return {f"{a} {b}" for t in map(_tokens, parts) for a, b in itertools.pairwise(t)}


def freeze_bigrams(rulebook_path, out=BIGRAMS_JSON):
    """Bigrams of the whole train rulebook, frozen: the private image may not ship the train split."""
    Path(out).write_text(json.dumps(sorted(bigrams(Path(rulebook_path).read_text(encoding="utf-8")))) + "\n", encoding="utf-8")


TRAIN_BIGRAMS = frozenset(json.loads(BIGRAMS_JSON.read_text(encoding="utf-8"))) if BIGRAMS_JSON.exists() else None


def novel_bigrams(label: str, known=None) -> set[str]:
    return bigrams(label) - (TRAIN_BIGRAMS if known is None else known)


IMPLEMENTED = {(c["section"], c["row"], c["hash"]) for c in COMPATIBLE if c["reason"].startswith("implemented")}
_BOLD = re.compile(r"\*\*(.+?)\*\*")
CITED = {r for v in RULES_USED.values() for r in v}


def terms(label: str, body: str) -> list[str]:
    """A row's terms: the comma/slash-separated parts of its label and its **bold** defined terms."""
    return [t for t in re.split(r"[,/]", label) + _BOLD.findall(body) if t.strip()]


def _cited(sec, label, cited=None) -> bool:
    cited = CITED if cited is None else cited
    return (sec, label) in cited or (sec, None) in cited


def term_guard(question: str, rulebook_parsed: dict, known=None, *, train=None, cited=None, implemented=None, need=2) -> list[str]:
    """Refs of rulebook rows the executor does not implement and whose term the question uses: >= min(2, n) of the term's n
    distinctive bigrams occur in the question. Rows absent from TRAIN (added rows, new industry sections): distinctive =
    unseen in the train rulebook. TRAIN rows no executor path cites (e.g. the pharmacy rows): distinctive = absent from
    the rows that are cited. The parser never reads the rulebook, so it cannot know such a rule.
    train / cited / implemented / need override TRAIN / CITED / IMPLEMENTED / 2 (Branch H hide-one-rule simulation)."""
    train = TRAIN if train is None else train
    implemented = IMPLEMENTED if implemented is None else implemented
    q = bigrams(question, placeholders=False)
    impl = {g for sec, s in rulebook_parsed.items() for label, row in s["rows"].items() if _cited(sec, label, cited)
            for g in bigrams(label) | bigrams(row["text"])}
    out = []
    for sec, s in rulebook_parsed.items():
        for label, row in s["rows"].items():
            ref = f"{sec}{SEP}{label}"
            if (sec, label, row["hash"]) in implemented or (ref in train and _cited(sec, label, cited)):
                continue
            for t in terms(label, row["text"]):
                nov = bigrams(t) - impl if ref in train else novel_bigrams(t, known)
                if nov and len(nov & q) >= min(need, len(nov)):
                    out.append(ref)
                    break
    return out


def diff(train_parsed: dict, other_parsed: dict) -> list[dict]:
    """Changed / added / dropped sections and rows: {"kind": changed|added|dropped, "section", "row", "old", "new"}."""
    out = []
    for n in sorted(set(train_parsed) | set(other_parsed)):
        a, b = train_parsed.get(n), other_parsed.get(n)
        if a is None or b is None:
            out.append({"kind": "added" if a is None else "dropped", "section": n, "row": None,
                        "old": a and a["text"], "new": b and b["text"]})
            continue
        for r in sorted(set(a["rows"]) | set(b["rows"])):
            x, y = a["rows"].get(r), b["rows"].get(r)
            if x is None or y is None:
                out.append({"kind": "added" if x is None else "dropped", "section": n, "row": r,
                            "old": x and x["text"], "new": y and y["text"]})
            elif x["hash"] != y["hash"]:
                out.append({"kind": "changed", "section": n, "row": r, "old": x["text"], "new": y["text"]})
        if a["hash"] != b["hash"] and not any(d["section"] == n for d in out):
            out.append({"kind": "changed", "section": n, "row": None, "old": a["text"], "new": b["text"]})  # non-row text
    return out


# ---- answer-shape guard: answers whose TYPE contradicts the question (competition answer types) ---------------------------
def _fold(text: str) -> str:
    """NFC, lower case, accents off (đ -> d): users type with and without diacritics."""
    t = unicodedata.normalize("NFD", unicodedata.normalize("NFC", text).lower().replace("đ", "d"))
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


# not "bao nhieu phan": in food shops "phan" is a serving
_PCT = re.compile(r"%|\bphan\s*tr\w{0,4}\b|ptram|\bt[iy]\s*(?:le|trong)\b|\bchiem\s+(?:may|bao nhieu|bn|nhieu)\s+phan\b")
# plural asks ("liet ke", "nhung sp nao") can have a one-element gold list (fewer candidates than asked)
_PLURAL = re.compile(r"liet ke|\bnhung\b|danh sach|\bke giup\b")
_NOUN = r"(?:sp|san pham|mat hang|mon|hang|khach|nguoi|dong|nhan vien|nv|nha cung cap|ncc|tho|thang)\b"
# a number is k only if it is not part of a date ("thang 8", "ngay 15", "8/2025", "t8")
_K = re.compile(r"\btop\s*\d+|(?<![\w/])(?<!thang )(?<!quy )(?<!ngay )(?:[2-9]|[1-9]\d|hai|ba|bon|bay|chin|muoi)\s*" + _NOUN)
# "moi nguoi" with typos: "moi ngui", "tug ngui", "tung khach"
_TABLE_CUE = re.compile(r"\bkem\b|\bbang\b|\b(?:moi|tung|tug)\s+(?:ng\w{0,3}i|khach)\b|va so tien|va so no")
_NAMES_CUE = re.compile(r"\bnao\b|\bgi\b|\bai\b|\btop\b")
_COUNT = re.compile(r"\b(?:may|bao nhieu|bn|nhieu|so)\s+(?:luong\s+)?(?:don|ddown?|ddon|bill|hoa don|luot|phieu|khach|nguoi)\b")
_MONEY_CUE = re.compile(r"tien|doanh thu|doanh so|dthu|\bgia\b|\bdong\b|vnd|tri gia")
_ISO = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")


def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _table_to_list(t: dict, names: bool):
    cols = list(zip(*t["rows"], strict=True)) if t["rows"] else []
    if names and (s := next((c for c in cols if all(isinstance(v, str) for v in c)), None)):
        return list(s)
    nums = [c for c in cols if all(_is_num(v) for v in c)]
    return list(nums[0]) if len(nums) == 1 and not names else None


def shape(ans: dict, question_text: str, spec: dict | None = None):
    """-> (answer, None) with the answer retyped where its type contradicts the question, or (None, "shape:<rule>") to abstain.
    Rules: task spec of 2026-11-06; DEV numbers in the report."""
    q = _fold(question_text)
    typ, val = ans.get("type"), ans.get("answer")
    if typ == "date" and not (isinstance(val, str) and _ISO.match(val)):
        ans, typ = {"type": "string", "answer": str(val)}, "string"
    pct = bool(_PCT.search(q))
    if typ == "number" and pct and _is_num(val):
        return {"type": "percent", "answer": round(val, 2)}, None
    if typ == "percent" and not pct:
        return None, "shape:pct_no_cue"
    if typ == "table" and not _TABLE_CUE.search(q):
        lst = _table_to_list(val, bool(_NAMES_CUE.search(q)))
        if lst is None:
            return None, "shape:table"
        ans, typ, val = {"type": "list", "answer": lst}, "list", lst
    if typ == "list" and isinstance(val, list) and len(val) == 1 and not _K.search(q) and not _PLURAL.search(q):
        if isinstance(val[0], str):
            return {"type": "string", "answer": val[0]}, None
        if _is_num(val[0]):
            return {"type": "number", "answer": val[0]}, None
    if (typ == "number" and spec and spec.get("measure") in MONEY and (spec.get("pick") or {}).get("output") != "count"
            and _COUNT.search(q) and not _MONEY_CUE.search(q)):
        return None, "shape:count_vs_money"
    return ans, None


# ---- unanswerable guards: "no such data" is often our matching / normalising gap, "nobody can say" is often a real one ------
_NOT_FOUND = re.compile(r"not found|does not exist|doesn.t exist|no such|no match|khong tim thay|khong ton tai|khong co\s+(?:mat hang|san pham|mon|nhan vien|khach|nha cung cap|ncc|thuoc)")
_ENTITY = re.compile(r"\b(?:items?|products?|dish(?:es)?|staff|employees?|customers?|suppliers?|vendors?|mat hang|san pham|mon|nhan vien|khach|nha cung cap|ncc|thuoc)\b")
_NOT_NAME = re.compile(r"nhom|group|categor|loai\b|column|field|cot\b|truong|thong tin|information|gender|gioi tinh|address|dia chi|payment|method|schema|expiry|period|range")


def unans_name(spec: dict) -> bool:
    """Rule A: the parser's unanswerable reason says a named item/product/dish/staff/customer/supplier was not found."""
    t = _fold(str(spec.get("reason") or ""))
    return spec.get("type") == "unanswerable" and bool(_NOT_FOUND.search(t) and _ENTITY.search(t) and not _NOT_NAME.search(t))


def unans_cov(spec: dict, unclassified: bool) -> bool:
    """Rule B: the executor said unanswerable while the normaliser left a table of the business unclassified."""
    return spec.get("type") != "unanswerable" and unclassified


# no bare "gioi": "ban gioi nhat" is measurable (top seller) even where a rulebook does not define it
_SUBJECTIVE = re.compile(r"\b(?:nhiet tinh|tan tam|tan tinh|chu dao|de tinh|khach kho tinh|kho tinh nhat|vui ve|de thuong|hai long|cham chi|co tam|"
                         r"duoc yeu thich|uy tin|dang tin cay|tin cay|than thien|ngon nhat|lanh nghe|tay nghe cao|quy men|hay khen)\b")
_RATING = re.compile(r"danh gia|review|rating|feedback|\bsao\b|khen|phan hoi")


def has_rating(text: str) -> bool:
    """README / column text that suggests ratings, reviews or feedback are recorded."""
    return bool(_RATING.search(_fold(text)))


def subjective(question: str, rulebook_parsed: dict, rated: bool) -> bool:
    """Rule C: the question ranks by an evaluative quality that neither the rulebook nor the business data defines."""
    if rated or not (m := _SUBJECTIVE.search(_fold(question))):
        return False
    rb = _fold(" ".join(f"{n} {s['text']}" for n, s in rulebook_parsed.items()))
    return not re.search(r"\b" + m[0] + r"\b", rb)
