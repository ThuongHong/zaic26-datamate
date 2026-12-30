"""Canonical column roles and the dictionaries that map README descriptions / column names to them.

Built from the DEV READMEs and DEV data only (docs/splits.json). Keys are `normalize_text` forms.
Generic roles (`name`, `date`, `discount`, `status`, `unit`) are resolved by table kind in canon.py.
"""
import re

from datamate.score import normalize_text

ROLES = {
    # order level
    "order_id": "order / bill code", "line_no": "line sequence number inside an order or import",
    "ordered_at": "date or datetime of ordering", "order_time": "time of day only; combined with ordered_at",
    "status_raw": "order status as written in the file", "customer_id": "customer code (empty = walk-in in shops with codes)",
    "customer_name": "customer name", "customer_group": "customer group", "channel": "sales channel",
    "payment_method": "payment method", "staff": "selling staff", "order_gross": "order goods total before order-level discount",
    "order_discount": "order-level discount", "order_total": "what the customer must pay for the whole order, after order discount, incl. delivery fee",
    "paid": "amount the customer paid on the order", "debt_left": "amount still owed on the order",
    "debt_days": "days of credit allowed", "due_date": "date the debt must be settled", "table": "table / room",
    "area": "area of the table", "guests": "number of guests",
    # line level
    "item_id": "item code", "item_name": "item name", "item_group": "item group", "unit": "unit of the line",
    "qty": "quantity in the line unit", "qty_base": "quantity converted to the base unit", "base_unit": "smallest counting unit",
    "unit_price": "price of one line unit", "line_discount": "line discount", "amount": "line total after line discount",
    "cost": "cost of one sale unit, as written on the sale line or catalog",
    # catalog
    "big_unit": "larger unit", "factor": "base units in one big unit", "price": "current sale price in catalog",
    "stock": "stock in base unit at end of data", "rx": "prescription-only flag of a drug (kê đơn)",
    "ingredient": "active ingredient(s) of a drug, several joined by ' + '",
    # imports
    "import_id": "import slip code", "supplier_id": "supplier code", "supplier_name": "supplier name",
    "import_total": "total of the whole import slip", "import_status": "import slip status", "import_unit": "unit of the import line",
    "import_price": "price of one import unit", "import_amount": "total of the import line", "imported_at": "import date (generic `date` in imports)",
    # price history / delivery / payments / misc
    "price_from": "date a new price starts", "new_price": "price from that date", "old_price": "price before the change",
    "delivery_date": "delivery date", "delivery_batch": "delivery batch number", "plate": "vehicle plate", "driver": "driver",
    "payment_id": "payment receipt code", "paid_at": "time of payment", "pay_amount": "amount of one payment",
    "phone": "phone number", "address": "address", "created_at": "creation time in the software", "note": "free-text note",
    "empty": "column declared empty",
    "expense_amount": "money spent in one line of an expense book", "expense_date": "date of an expense", "expense_group": "category of an expense",
    "customer_type": "kind of customer (individual / company), not the customer group",
    "refund_amount": "money handed back to a customer for returned goods (not a payment of the order)",
    "creator": "name of the user who created the row (never a date)", "ledger_at": "time of a stock-ledger row", "branch_id": "branch code", "staff_id": "staff code (staff = the staff name)",
    "shift_name": "work shift", "shift_cash": "cash taken in a shift", "shift_net": "net cash of a shift",
    "lot_id": "lot / batch code of a drug", "expiry": "expiry date of a lot",
    "ship_fee": "delivery fee of the order (order level)", "active": "item still sold (True/False)",
    "returned_qty": "quantity the customer gave back on a sale-lot row", "alias_names": "other names of an item, comma separated",
    "child_name": "name of the child of a member", "points": "loyalty points left", "promo_name": "name of a promotion",
    "promo_items": "items a promotion applies to", "promo_from": "first day of a promotion", "promo_to": "last day of a promotion",
    "size": "catalogue size / number of a product (Số / Size), blank = none", "brand": "catalogue brand of a product",
    "registered_at": "date a customer registered as a member",
    "vehicle": "vehicle model and plate written in one cell", "job": "jobs done on a repair ticket, several in one cell",
    "commission_pct": "commission percent of a mechanic", "tradein": "money taken for the customer's old phone, deducted from the order (blank = none)",
    # generic, resolved by table kind
    "name": "generic name (item / customer by table kind)", "date": "generic date (by table kind)",
    "discount": "generic discount (line / order by table kind)", "status": "generic status (order / import by table kind)",
}

# normalized README description -> role (all 70 distinct DEV descriptions)
DESC_ROLES = {
    "biển số xe": "plate", "bàn": "table", "còn nợ": "debt_left", "cột trống không có dữ liệu": "empty", "ghi chú": "note",
    "giá bán hiện tại": "price", "giá bán áp dụng từ ngày đó đơn vị cơ bản": "new_price",
    "giá nhập một đơn vị theo đơn vị nhập của dòng": "import_price", "giá trước lần đổi trống ở dòng đầu mỗi mặt hàng": "old_price",
    "giá vốn": "cost", "giảm giá": "discount", "giờ đặt đơn dòng trả hàng lúc trả": "order_time", "hình thức thanh toán": "payment_method",
    "hình thức thanh toán của đơn cash tiền mặt transfer chuyển khoản ewallet ví điện tử cod giao hàng thu tiền debt ghi nợ": "payment_method",
    "hạn thanh toán": "due_date", "hệ số số đơn vị cơ bản trong 1 đơn vị lớn": "factor", "khu vực của bàn": "area",
    "kênh bán": "channel", "mã hàng": "item_id", "mã khách": "customer_id", "mã khách trống nếu khách lẻ": "customer_id",
    "mã nhà cung cấp": "supplier_id", "mã nhân viên bán": "staff", "mã phiếu nhập": "import_id", "mã phiếu thu": "payment_id",
    "mã đơn": "order_id", "ngày bán": "ordered_at", "ngày bắt đầu áp dụng giá": "price_from", "ngày giao": "delivery_date",
    "ngày nhập": "date", "ngày tạo khách trên phần mềm": "created_at", "ngày tạo mặt hàng trên phần mềm": "created_at",
    "nhà cung cấp": "supplier_name", "nhóm hàng": "item_group", "nhóm khách": "customer_group",
    "số khách còn nợ của đơn đơn huỷ 0": "debt_left", "số khách của đơn": "guests",
    "số khách phải trả cho cả đơn đã tính giảm giá của đơn và phí giao": "order_total",
    "số lượng": "qty", "số lượng nhập": "qty", "số lượng đã đổi ra đơn vị cơ bản": "qty_base", "số ngày được nợ": "debt_days",
    "số thứ tự dòng trong phiếu nhập": "line_no", "số thứ tự dòng trong đơn": "line_no", "số tiền": "pay_amount",
    "số điện thoại": "phone", "thành tiền sau giảm": "amount", "thời điểm thu": "paid_at", "thời điểm đặt đơn ngày giờ": "ordered_at",
    "tiền hàng của đơn cộng thành tiền các mặt hàng trước giảm giá của đơn chưa gồm phí giao": "order_gross",
    "tiền nhập của cả dòng": "import_amount", "trạng thái phiếu nhập": "import_status", "trạng thái đơn": "status_raw",
    "tài xế": "driver", "tên": "name", "tên hàng": "item_name", "tên hàng file chỉ có mặt hàng có đơn vị lớn": "item_name",
    "tên khách khách lẻ nếu không lưu": "customer_name", "tồn kho đơn vị cơ bản": "stock",
    "tổng tiền hàng của đơn cộng thành tiền các dòng trước giảm giá của đơn": "order_gross",
    "tổng tiền phiếu nhập": "import_total", "tổng tiền đơn": "order_total", "đã thanh toán": "paid", "đơn giá": "unit_price",
    "đơn vị cơ bản": "base_unit", "đơn vị lớn thùng hộp tấn": "big_unit", "đơn vị nhập": "import_unit", "đơn vị tính": "unit",
    "địa chỉ": "address", "đợt giao 1 2 3": "delivery_batch",
}

# descriptions that vary in wording but name one role; checked after the exact table (normalized text, accents kept)
DESC_PATTERNS = [
    (re.compile(r"^tổng tiền của cả phiếu\b"), "order_total"),
    (re.compile(r"^khách đã trả cho cả đơn\b"), "paid"),
    (re.compile(r"^khách còn nợ của cả đơn\b"), "debt_left"),
    (re.compile(r"^khách cần trả cho cả đơn\b"), "order_total"),
    (re.compile(r"^tiền giảm của cả dòng\b"), "line_discount"),
    (re.compile(r"^tổng tiền hàng của cả đơn\b"), "order_gross"),
    (re.compile(r"^giảm giá của cả đơn\b|^tiền bớt cho cả đơn\b"), "order_discount"),
    (re.compile(r"^phí giao hàng\b"), "ship_fee"),
    (re.compile(r"^còn kinh doanh\b"), "active"),
    (re.compile(r"^thành tiền của dòng\b"), "amount"),
    (re.compile(r"^đơn giá\b"), "unit_price"),
    (re.compile(r"^tên khách\b"), "customer_name"),
    (re.compile(r"^hàng bán\b"), "item_name"),
    (re.compile(r"^số (?:hoá|hóa) đơn\b"), "order_id"),
    (re.compile(r"^số lượng khách trả lại\b"), "returned_qty"),
    (re.compile(r"^số lượng (?:nhập|bán lấy từ lô)\b|^số lượng \(?trống"), "qty"),
    (re.compile(r"^số lô\b|^mã lô\b"), "lot_id"),
    (re.compile(r"^hạn sử dụng\b|^hạn dùng\b"), "expiry"),
    (re.compile(r"^hoạt chất\b"), "ingredient"),
    (re.compile(r"^thuốc kê đơn\b"), "rx"),
    (re.compile(r"^hệ số[: ].*đơn vị lớn\b|^quy đổi đơn vị lớn\b"), "factor"),
    (re.compile(r"^tên gọi khác\b"), "alias_names"),
    (re.compile(r"^tên bé\b|^tên ở nhà của bé\b"), "child_name"),
    (re.compile(r"^điểm còn\b"), "points"),
    (re.compile(r"^tên chương trình\b"), "promo_name"),
    (re.compile(r"^hàng áp dụng\b"), "promo_items"),
    (re.compile(r"^từ ngày\b"), "promo_from"),
    (re.compile(r"^đến ngày\b"), "promo_to"),
    (re.compile(r"^tên hàng\b"), "item_name"),
    (re.compile(r"^ngày bán\b"), "ordered_at"),
    (re.compile(r"^kênh bán\b"), "channel"),
    (re.compile(r"^số thứ tự (?:đơn|hoá đơn|hóa đơn|phiếu)\b"), "order_id"),  # the sequence number of the order itself, not of a line in it
    (re.compile(r"^ghi chú\b"), "note"),
    (re.compile(r"\bimei\b|\bserial\b"), "imei"),  # a device id, never a note
]


def desc_role(d: str | None) -> str | None:
    return DESC_ROLES.get(d) or next((r for rx, r in DESC_PATTERNS if d and rx.search(d)), None)


# `## Quy ước` definitions ("**col** là <desc>"): descriptions that differ from the column-section wording
CONV_ROLES = {
    "tồn cuối ngày cuối có dữ liệu theo đơn vị cơ bản": "stock",
    "số tiền trả lần đó": "pay_amount",
    "số khách phải trả cho cả đơn": "order_total",
    "giá vốn một đơn vị bán": "cost",
    "số khách còn nợ của đơn tính đến hết ngày cuối dữ liệu": "debt_left",
    "tổng tiền của cả phiếu nhập": "import_total",
    "ngày khách phải trả hết đơn": "due_date",
    "số ngày được nợ tính từ ngày đặt": "debt_days",
}
CONV_PAIR = re.compile(r"\*\*([^*]+?)\*\* là (.+?)(?:;|\.(?:\s|$)|$)")
SEQ_NAMES = {"stt", "số thứ tự"}
CONV_ORDER = re.compile(r"các dòng cùng \*\*([^*]+)\*\* là một đơn")  # "**Đơn**: các dòng cùng **STT** là một đơn"
# conv-defined import roles are only valid in a table that has an import code; elsewhere "Đơn giá" is a sale price
CONV_NEEDS_IMPORT_ID = {"import_price", "import_amount", "import_total"}

# normalized column name -> role, for tables / columns with no README description (KiotViet-style exports)
NAME_ROLES = {
    "hãng": "brand", "size": "size",  # catalogue brand / size columns (general shop headers)
    "phòng": "table", "số phòng": "table", "sân": "table", "ghế": "table",  # a room / court / chair is the place of a sale, like a table
    "thợ": "staff", "xe": "vehicle", "công việc": "job", "việc làm": "job", "hoa hồng (%)": "commission_pct", "hoa hồng": "commission_pct",
    "ngày đăng ký": "registered_at", "thu máy cũ": "tradein",  # repair tickets, staff lists, members, phone trade-ins (general headers)
    "imei": "imei",
    "mã hóa đơn": "order_id", "mã phiếu": "payment_id", "mã nhập hàng": "import_id", "mã ncc": "supplier_id",
    "mã hàng": "item_id", "mã sp": "item_id", "mã sản phẩm": "item_id", "tên hàng": "item_name", "đơn vị": "unit", "bằng": "factor",
    "sl trả": "returned_qty", "số lượng trả": "returned_qty", "sl trả đvt cơ bản": "returned_qty", "sl trả lại": "returned_qty", "mã kh": "customer_id", "mã khách hàng": "customer_id",
    "khách hàng": "customer_name", "tên khách hàng": "customer_name", "điện thoại": "phone",
    "thời gian": "date", "thời gian tạo": "created_at", "ngày tạo": "created_at",
    "tổng tiền hàng": "order_gross", "giảm giá": "discount", "tổng sau giảm giá": "order_total", "khách đã trả": "paid",
    "phương thức thanh toán": "payment_method", "trạng thái": "status", "kênh bán": "channel", "người bán": "staff",
    "ghi chú": "note", "ghi chú kh": "note", "stt": "line_no", "đvt": "unit", "đơn vị tính": "unit", "số lượng": "qty",
    "số lượng quy đổi": "qty_base", "đơn giá": "unit_price", "thành tiền": "amount", "giá vốn": "cost", "giá bán": "price",
    "giá trị": "pay_amount", "cần trả ncc": "import_total", "quy đổi": "factor", "tồn cuối kỳ": "stock",
    "nhóm hàng 3 cấp": "item_group", "nhóm khách hàng": "customer_group",
    "kiểu khách": "customer_group", "loại khách": "customer_group", "hạng khách": "customer_group", "phân loại khách": "customer_group",
    "kiểu khách hàng": "customer_group", "loại khách hàng": "customer_group", "hạng khách hàng": "customer_group", "phân loại khách hàng": "customer_group",
    "nhóm kh": "customer_group", "đối tượng kh": "customer_type", "đối tượng khách": "customer_type",
    "người tạo": "creator", "người lập": "creator", "nguoi_tao": "creator", "ca": "shift_name", "tiền mặt thu": "shift_cash", "tiền mặt ròng của ca": "shift_net", "sl": "qty",
    "tiền chi": "expense_amount", "số tiền chi": "expense_amount", "khoản chi": "expense_amount",
    "mã lô": "lot_id", "số lô": "lot_id", "lô": "lot_id", "hạn dùng": "expiry", "hạn sử dụng": "expiry", "hsd": "expiry",
    "giảm giá hđ": "order_discount", "giảm giá hóa đơn": "order_discount", "phí ship": "ship_fee", "phí giao hàng": "ship_fee",
    "tong tien": "order_total",
    "thuốc kê đơn": "rx", "kê đơn": "rx", "hoạt chất": "ingredient",
}

# roles that describe the order, not the line: filled down inside an order and taken from the first non-empty row
ORDER_LEVEL = [
    "status_raw", "customer_id", "customer_name", "customer_group", "channel", "payment_method", "staff", "ordered_at",
    "order_time", "order_gross", "order_discount", "order_total", "tradein", "paid", "debt_left", "debt_days", "due_date", "table",
    "area", "guests", "ship_fee", "delivery_date", "delivery_batch", "plate", "driver", "note", "branch_id",
]
# context rules: a table whose columns show it is an import ledger / expense book reads its other columns accordingly (names only, no README needed)
IMPORT_MARK = re.compile(r"^(?:sl|số lượng|ngày|đvt|đơn vị) nhập$|^(?:nhà cung cấp|ncc)$|^(?:số |mã )?phiếu nhập$")
IMPORT_NAMES = {"số phiếu": "import_id", "mã phiếu": "import_id", "phiếu": "import_id", "sl nhập": "qty", "số lượng nhập": "qty", "số lượng": "qty",
                "ngày nhập": "date", "ngày": "date", "đvt nhập": "import_unit", "đơn vị nhập": "import_unit", "giá nhập": "import_price",
                "đơn giá": "import_price", "thành tiền": "import_amount", "product": "item_name", "tên hàng": "item_name",
                "hàng hóa": "item_name", "mặt hàng": "item_name", "nhà cung cấp": "supplier_name", "ncc": "supplier_name"}
EXPENSE_NAMES = {"nhóm": "expense_group", "loại": "expense_group", "hạng mục": "expense_group", "mục": "expense_group", "khoản": "expense_group",
                 "lưu ý": "note", "ghi chú": "note", "nội dung": "note", "diễn giải": "note"}
EXPENSE_DATE = re.compile(r"^ngày\b")

MONEY = {"order_gross", "order_discount", "order_total", "tradein", "paid", "debt_left", "line_discount", "amount", "cost", "unit_price",
         "price", "import_total", "import_price", "import_amount", "new_price", "old_price", "pay_amount", "factor", "expense_amount", "ship_fee", "refund_amount"}
NUMBER = {"returned_qty", "points", "qty", "qty_base", "stock", "debt_days", "guests", "line_no", "delivery_batch", "commission_pct"}  # parse_qty value (unit text dropped)
DATE = {"ordered_at", "due_date", "delivery_date", "price_from", "paid_at", "created_at", "imported_at", "registered_at", "expense_date", "expiry", "promo_from", "promo_to", "ledger_at"}
IDS = {"order_id", "customer_id", "item_id", "import_id", "supplier_id", "payment_id", "staff", "staff_id", "lot_id"}


# camelCase / snake_case column names (MaLo, ma_lo, HanSuDung): words split, accents stripped -> role
PLAIN_NAME_ROLES = {"tien hoan tra": "refund_amount", "tien hoan": "refund_amount", "hoan tien": "refund_amount", "gia von hang": "cost","ma lo": "lot_id", "so lo": "lot_id", "han su dung": "expiry", "han dung": "expiry", "hsd": "expiry",
                    "ma chi nhanh": "branch_id", "chi nhanh": "branch_id", "sl tra quy doi": "returned_qty"}


KEEP_NAME = {"creator", "customer_type"}  # roles that only stop another rule from taking the column: it keeps its own name


def norm(s) -> str:
    return normalize_text(str(s))


def conv_pairs(conventions: list[dict]) -> dict[str, str]:
    """normalized column name -> role, from `**col** là <description>` convention lines (unknown descriptions skipped)."""
    out = {}
    for c in conventions:
        for m in CONV_PAIR.finditer(c["text"]):
            d = norm(m[2])
            if role := CONV_ROLES.get(d) or DESC_ROLES.get(d):
                out[norm(m[1])] = role
        for m in CONV_ORDER.finditer(c["text"].lower()):
            out["seq:" + norm(m[1])] = "order_id"  # applies only to a sales table (canon._prep_table), not to every sheet with that column
    return out
