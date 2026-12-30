"""Parser vocabulary (parse-v5): the measures and options the parser may use, generated from the split's rule cards.
A measure is listed only if guard.enabled() says all its cited rule cards are present with a reviewed text."""
import os

from datamate import guard as G
from datamate.exec.spec import MEASURES

MEANING = {
    "raw": "plain aggregate of an open table (profile open_tables) as recorded, no rulebook rule applied: args table "
           "(the open_tables key), agg count|sum|mean|min|max|nunique, column, filters [{column, op eq|ne|in|contains|not_contains|gt|gte|lt|lte, "
           "value or value_column (another column of the row)}], date_column (the column the period applies to), group_by (with by \"raw\"), join {table, on [col, other col], "
           "filters, date_column, how inner|anti} for rows defined through another table; agg active with start_column / end_column "
           "= rows running on the period's last day; minus_column (+ nonneg) = column - minus_column row by row (debt, sessions left; two dates = days between); times_column (+ percent) = column x times_column row by row (commission); times = a rulebook rate per row (late fee per day); join bring = add the other table's column through the key (group_by / filter / multiply by it); end_exclusive true = the end is a return / check-out / paid day (not running that day); agg nights with start_column / end_column (end day not counted) = nights in the period, with column (price per night) = price x nights; agg hours with start_column / end_column (times of day) = session hours, past midnight wraps; a book of monthly sheets with the same headers = one table (any sheet names it); compare share of raw = group_by the column naming the part + by raw + a filter on that column (denom_where: raw filters both sides keep); deadline true = date_column is an end / due date (future days count); "
           "only for what no other measure covers",
    "revenue": "sum of line amounts of counted orders", "order_count": "number of counted orders",
    "avg_order_value": "revenue / order_count (args.min_orders: keep only groups with at least that many orders)",
    "cancel_rate": "cancelled orders / all orders, percent", "status_count": "orders with args.status (cancelled|returned|shipping)",
    "customer_count": "distinct customers with a counted order", "qty": "sum of quantity in the base unit", "gross_profit": "revenue minus cost of goods sold",
    "net_profit": "gross profit minus the month's expenses", "unit_price": "unit price of an item on a day (args none; where item, period day)",
    "import_total": "money of import slips (cancelled excluded)", "avg_import_price": "average import price weighted by import quantity",
    "import_qty": "imported quantity (args.unit)", "debt_left": "customer debt still open at end of the period date",
    "debt_added": "debt added in the period", "debt_collected": "debt repaid in the period", "debt_age": "days since the order date",
    "expiring_value": "pharmacy: remaining stock of lots expiring from D to D + args.n days, at each lot's own import price", "expiring_lots": "pharmacy: number of in-stock lots expiring from D to D + args.n days",
    "expiring_items": "pharmacy: items with such a lot (list)", "nearest_expiry": "pharmacy: earliest expiry date of an item's in-stock unexpired lots (type date, where item)",
    "stock": "stock in the base unit at end of day", "stock_big": "stock as [big units, base remainder]", "stock_value": "stock times catalog cost",
    "delivery_batches": "delivery batches dated in the period, up to today", "delivered_qty": "materials shop: quantity (base units) already delivered up to today for the orders placed in the period (`where item`)", "price_effect": "percent change of quantity after a price change (args.date, args.n)",
    "voucher_total": "voucher discount money of counted invoices, positive, by invoice date", "points_total": "money discounted by redeemed points of counted invoices, positive",
    "ship_total": "shipping fee charged on counted invoices, positive", "new_members": "customers in the member list whose registration date is in the period, buyers or not",
    "warranty_rate": "repair shop: warranty tickets / paying tickets of the period, percent", "warranty_count": "number of warranty visits (phones: each time a device is brought in, by received date; repair shop: warranty tickets) in the period; where / by model_line or brand", "warranty_devices": "phones: number of devices sold in the period (by counted orders) brought in for warranty at least once up to today", "instalments_due_count": "phone shop: number of instalment periods due up to and including the date (a period due today counts; where customer = one customer)", "plate_count": "distinct vehicle plates of the period's tickets, warranty-only visits included",
    "repeat_plates": "plates with at least 2 paying tickets in the period (by plate = tickets per such plate)", "commission": "mechanic's commission % x money of the tickets he did in the period (by staff = table)",
    "tradein_total": "phone shop: money taken for customers' old phones on counted orders (not taken off revenue)", "customer_pays": "phone shop: what customers must pay (after discount and trade-in, debt included) on counted orders",
    "overdue_customers": "phone shop: customers with an instalment due strictly before the date and not paid up", "instalments_due": "phone shop: unpaid instalment money due up to and including the date (where customer = one customer)", "instalments_left": "phone shop: all instalment money not yet paid at the date, periods not yet due included (where customer = one customer)", "instalments_overdue": "phone shop: unpaid money of instalments due strictly before the date (where customer = one customer)",
    "net_qty": "imported minus sold quantity of one item in the period (where item; args.unit = the unit asked for)", "cash_in": "cash payments by payment time incl. debt repayments; by shift/hour = cash report per shift",
    "discount_total": "discount money of counted orders, positive (line discounts + whole-order discounts): tiền giảm giá, chiết khấu",
    "refund_total": "money handed back to customers for returned goods, by order date: tiền hoàn, tiền trả lại khách (not 'thu về', which is revenue)",
    "expense_total": "money of the expense book (sổ chi phí) dated in the period; where / by expense_group = the expense category (điện, nước, mặt bằng, lương)",
    "items_per_order": "average quantity (base units) per counted order: trung bình mỗi đơn mấy món / mấy ly",
    "distinct_items": "number of different items sold in counted orders: bán được bao nhiêu mặt hàng khác nhau",
    "new_customers": "customers whose first counted order ever falls in the period: khách mới",
    "returning_customers": "customers with a counted order in the period who had bought before it: khách quay lại, khách cũ",
    "active_days": "number of distinct days with a counted order (by customer: on how many days each customer bought; by staff: worked days with sales)",
    "import_count": "number of import receipts (cancelled excluded); by supplier = receipts per supplier",
    "inactive_customers": "customers with no counted order in the last args.n days up to the period end (today by default): khách lâu không quay lại (by customer = who)",
}
OPTIONS = {  # feature -> one-line meaning of a non-measure option
    "where:rx": "`where rx` (value true/false) = prescription drugs (thuốc kê đơn) / everything else (hàng không kê đơn, trừ thuốc kê đơn)",
    "where:weekday": "`where weekday` (1 = thứ Hai … 6 = thứ Bảy, 7 = Chủ nhật, as calendar.csv); with `args.per_day: true` the value is divided by the number of such days in the period (days without orders included), no `by`",
    "where:branch": "`where branch` / `by: branch` = the branch (chi nhánh, cơ sở) as the orders record it, code or name",
    "by:hour": "`by: hour` = hour of the order time (giờ cao điểm: `pick {k: 1, output: key}`, answer the start hour)",
    "args:per_day": "`args.per_day: true` = average per calendar day of the period (trung bình mỗi ngày), no `by`",
    "args:min_orders": "`args.min_orders: N` with avg_order_value + by: rank only groups with at least N counted orders",
    "where:brand": "`where brand` (catalogue brand, Hãng) and `where size` (catalogue Số / Size: \"M\", \"XL\", \"1\"; a blank catalogue cell is no size); share of a size or brand = `compare share` with `denom_where` the product group",
    "where:tradein": "`where tradein` (true = the order has a trade-in of an old phone)",
    "where:model_line": "`where model_line` / `by: model_line` (device name before the ...GB part, whole name if none) and `where brand` / `by: brand` (first word, iPhone = Apple); warranty_rate accepts these filters",
    "where:job": "`where job` (a job as named in the question; matches the tickets whose job cell has it, warranty tickets never) with `model` / `plate` / `warranty` (true = warranty ticket, Tiền 0); `by: plate` / `by: model`",
    "where:ingredient": "`where ingredient` (value = the active ingredient exactly as asked, e.g. \"Paracetamol + Cafein\"; a combination is its own class)",
}


def vocabulary(parsed: dict, compatible=None, hide=()) -> str:  # hide: measures removed everywhere (P-hide proxy)
    on = G.enabled(parsed, compatible)
    miss = MEASURES - set(MEANING)
    if miss:
        raise KeyError(f"measures without a MEANING: {sorted(miss)}")
    ms = sorted(MEASURES - set(hide) - ({"raw"} if os.environ.get("DATAMATE_OPEN_SCHEMA", "1") == "0" else set()))
    lines = [f"- {m}: {MEANING[m]}" for m in ms if f"measure:{m}" in on]
    lines += [f"- {txt}" for f, txt in OPTIONS.items() if f in on]
    off = sorted(m for m in ms if f"measure:{m}" not in on)
    out = "Measures enabled for this rulebook (use no other measure):\n" + "\n".join(lines)
    return out + ("\nNot available in this rulebook (answer {\"type\":\"unsupported\"}): " + ", ".join(off) if off else "")


def hide_dsl(dsl_text: str, hide=()) -> str:
    """DSL doc without the Measures-table rows of hidden measures; a row `a / b` keeps only its visible names."""
    if not hide:
        return dsl_text
    out = []
    for ln in dsl_text.split("\n"):
        cells = ln.split("|")
        if ln.startswith("|") and len(cells) > 2:
            names = [x.strip() for x in cells[1].split(" / ")]
            if names and set(names) <= MEASURES | set(hide) and set(names) & set(hide):
                keep = [x for x in names if x not in hide]
                if not keep:
                    continue
                cells[1] = " " + " / ".join(keep) + " "
                ln = "|".join(cells)
        out.append(ln)
    return "\n".join(out)
