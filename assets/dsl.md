# C query spec (DSL) v1 — frozen at freeze F (2026-10-29)

v1 = v0 (main session) + the changes found while building the executor on 207 development specs
(`tests/fixtures/exec_dev_specs.jsonl`, 1da4a4e); the implementation (`src/datamate/exec/`) is the
reference where this text is shorter.

For the C oracle (`docs/experiments/2026-10-29-c-oracle.md`). Designed from the train rulebook, the
DEV taxonomy (`runs/profile/taxonomy.json`: revenue 795, share 360, growth 222, customer 188, order
count 186, cancel/return 152, average 140, quantity 123, group 115, debt 72, import 59, price 53,
best seller 50, inventory 38, payment 20, profit 17, delivery 13, staff 13, expense 7, lots 3) and 45
random development DEV questions (seed 7; never the 100 oracle ids). Frozen at freeze F; changes after
that are exploratory.

## Shape
One JSON object per question, executed over `datamate.norm.canon.canonical(biz)` and the question's
`as_of_date`:
```json
{"type": "number|percent|date|string|list|table|boolean|unanswerable",
 "measure": "revenue", "args": {},
 "where": [{"field": "item", "op": "eq", "value": "Nghêu hấp sả"}],
 "period": {"kind": "month", "month": "2026-05"},
 "by": null, "pick": null, "compare": null}
```
- `{"type": "list", "items": [spec, …]}`: several independent answers in question order.
  Values of N consecutive periods ("dthu 3 tháng liền nhau kết thúc ở tháng X, mỗi tháng, từ tháng cũ đến tháng mới")
  → one item per period, oldest first (not `by: month` over the last month only).
- `{"type": "unanswerable", "reason": "…"}`: written by the spec writer (info not recorded).
  The executor also returns unanswerable when the period lies entirely outside the business's data
  range (rulebook §7); partial overlap uses the covered part.
- Oracle only: `{"type": "unsupported", "reason": "…"}` = the DSL cannot express the question; not a
  DSL type, scored as abstain.
- `having {op, value}` (top level): keeps groups of a `by` whose value passes; `pick.output: count`
  then answers "bao nhiêu mặt hàng/khách …".
- `pick {output: share}` + `having` + `by` (top level): percent of the groups meeting `having` among all groups with a counted row in the period
  ("bao nhiêu % khách có từ N đơn": `order_count` by customer, `having gte N`); walk-in customers are not groups; `type: percent`, 2 dp.
- "Trung bình mỗi ngày thứ X của kỳ": `args.per_day: true` + `where weekday = X` divides the value by the
  number of weekday-X days of the period (up to today, days without orders included); no `by`.
- "Khách sộp nhất": `avg_order_value` + `by: customer` + `args.min_orders: 3` (groups with fewer orders dropped).
- Ranking terms a rulebook may define, with no new option: "Khách hay đổi ý nhất" = `status_count {status: cancelled}` by customer;
  "Mặt hàng được ưa chuộng nhất" = `order_count` by item (items present in most counted orders);
  "Ngày đắt khách nhất" = `order_count` by day. All `pick {k: 1, output: key}`.
- Measure args: `status_count {status}` · `qty {base_unit, sold_before}` (`sold_before: true` zero-fills
  `by: item` over items sold before the period, for "mặt hàng ế") · `stock_big` / `import_qty {unit}`
  (the big unit asked for) · `debt_age {agg: max}` · `price_effect {date, n}` or `{price, n}` (no `period`) ·
  `expiring_* {n}` or `{to}` (`to` = the last expiry date when the window is written as dates, "hạn dùng từ hôm nay đến hết 22/09/2026") ·
  `customer_pays {per_order: true}` ("khách trả trung bình mỗi đơn": Σ customer-pays / counted orders, not `avg_order_value`) ·
  `net_qty {unit}` (the unit asked for: "bao nhiêu gói" → the base unit, "bao nhiêu hộp" → the big unit; no `unit` → the import unit).- Counting unsold items ("bao nhiêu mặt hàng không bán được cái nào / ế trong kỳ"): `qty` + `args.sold_before: true` + `by: item`
  + `having {op: eq, value: 0}` + `pick {output: count}`; the list of them: same with `pick {output: key}` and no `k`.

Not implemented in v1 (the writer marks such questions `unsupported`): `net_profit` when the shop has no expenses
table, `compare` together with `by` (except `trend` by day/week/month), `delivery_batches` with `where`, `qty` converted to a
bigger unit. Lot and expiry questions ARE supported (`expiring_*`, `nearest_expiry`), and so is debt by age (`where debt_age`).

## Measures (rulebook section)
Counted orders = not cancelled, not returned (§1); "all orders" = every status.
| measure | value | notes |
|---|---|---|
| revenue | Σ line `amount` of counted orders | service-fee lines included (§3) |
| order_count | # counted orders | |
| avg_order_value | revenue / order_count | round half up to đồng (§3) |
| cancel_rate | # cancelled / # all orders ×100 | 2 dp (§1) |
| status_count | # orders with `args.status` | cancelled / returned / shipping |
| customer_count | # distinct customers with a counted order | walk-in excluded; customer identity §3 |
| qty | Σ `qty_base` over counted-order lines | `args.base_unit`: only items whose base unit is that unit (§3); service fee is not an item |
| gross_profit | revenue − Σ qty × line `cost` | §5 |
| net_profit | gross_profit − Σ expenses of the month | §5 |
| unit_price | sale-line `unit_price` per base unit on day D, all statuses, before line discount | §5 "Giá bán X ngày D" |
| import_total | Σ import totals by import date, cancelled imports excluded | §5 |
| avg_import_price | Σ import amount / Σ import qty (import unit) | §5 |
| import_qty | Σ import qty | converted to the unit asked (`args.unit`) |
| debt_left | Σ per-order unpaid order_total at end of day X, orders with debt > 0, not cancelled, not COD/marketplace | §4 |
| debt_added / debt_collected | §4 definitions | |
| debt_age | days from order date to X | §4 |
| stock / stock_big | stock at end of day X (base unit; `stock_big` → `[big, rest]` for "mấy <big unit> chẵn, mấy <base unit> lẻ"; `args.unit` = the big unit the question names, e.g. "mấy vỉ chẵn" → `{"unit": "vỉ"}`; a `stock_big` spec is ONE measure spec with `type: list` and no `items`) | §5 |
| stock_value | Σ stock × catalog cost per base unit, stock > 0 | §5 |
| expiring_value | pharmacy, at D (period `until` D, default today): Σ remaining stock × the lot's own import price per base unit over in-stock lots whose expiry is in D .. D + `args.n` days (or D .. `args.to`); no per-lot price in the data → abstain | §6 Nhà thuốc |
| expiring_lots / expiring_items | # such lots / the items (list, sorted) | §6 Nhà thuốc |
| nearest_expiry | `type: date`, `where item`: earliest expiry among that item's in-stock lots not yet expired at D ("YYYY-MM-DD") | §6 Nhà thuốc |
| delivery_batches | # (order, batch) with delivery date in period | §6 VLXD |
| delivered_qty | Σ base units delivered up to today for orders placed in the period (`where item`): "các đơn đặt tháng X, tới hôm nay đã chở/giao bao nhiêu …" → period = month X; no order month given → period `all` | §6 VLXD |
| price_effect | % change of qty in N days from D vs N days before D; D = `args.date`, or `args.price` = the new price the question names (D = the first rise to it in the price list, looked up by the executor) | §5 |
| active_days | # distinct days with a counted order; `by: customer` → "Khách trung thành nhất" (walk-in excluded), `by: staff` → "Nhân viên, thợ chăm chỉ nhất" | §3 |
| voucher_total / points_total / ship_total | Σ positive voucher / redeemed-points / shipping money of counted invoices, by invoice date | §6; goods revenue unchanged |
| new_members | # member-list customers whose registration date is in the period, buyers or not | Mẹ và bé §6 |
| warranty_rate | repair shop: warranty tickets / paying tickets of the period ×100; phones: warranty visits received in the quarter / devices (IMEI lines) sold in it, counted orders ×100 (`where brand` / `model_line` allowed) | 2 dp; Sửa xe and Cửa hàng điện thoại §6 |
| plate_count / repeat_plates | repair: # distinct plates (warranty-only visits included) / # plates with ≥ 2 paying tickets (`by: plate` = tickets per plate) | Sửa xe §6 |
| commission | commission % of the mechanic × Σ `Tiền` of the tickets he did in the period (`by: staff` → table) | Sửa xe §6 |
| tradein_total / customer_pays | phones: Σ old-phone money / Σ what customers must pay (after discount and trade-in, debt included) of counted orders; trade-in is not taken off revenue | Cửa hàng điện thoại §6 |
| overdue_customers / instalments_due | phones: # customers with an instalment due strictly before the date and not paid up / unpaid instalment money due up to and including the date (`where customer`) | Trả góp §6; instalments count in debt_left / debt_collected |
| instalments_left / instalments_overdue | phones: all instalment money not yet paid at the date, periods not yet due included / unpaid money of instalments due strictly before the date (`where customer`) | Trả góp §6 |
| warranty_count / warranty_devices | # warranty visits (phones: each device visit by received date; repair: warranty tickets) in the period, `where`/`by` `model_line` or `brand` / phones: # devices sold in the period that came for warranty at least once up to today | Bảo hành §6 |
| instalments_due_count | phones: # instalment periods due up to and including the date (`where customer`); "tới hạn mấy kỳ" | Trả góp §6 |
| import_count | # non-cancelled import receipts; `by: supplier` → "Nhà cung cấp chính" (not import_total) | §5 |
| net_qty | Σ imported qty (non-cancelled imports dated in the period) − Σ sold qty of counted orders of the period, `where item` required, no `by`; negative when more was sold than imported | §5 "Nhập trừ bán, chênh nhập và bán" |
| discount_total | Σ discount money of counted orders, positive: line discounts + whole-order discounts ("tiền giảm giá, chiết khấu"); an item filter keeps line discounts | §1 |
| refund_total | Σ money handed back to customers for returned goods, by the order's date ("tiền hoàn, trả lại khách"); "thu về / thu được bao nhiêu" is money taken in = `revenue`, not a refund | §1 |
| expense_total | Σ expense-book money dated in the period; `where` / `by: expense_group` = the expense category ("tiền điện tháng 3", "chi phí theo khoản") | §5 |
| items_per_order | Σ `qty_base` / # counted orders ("trung bình mỗi đơn mấy món / mấy ly") | §1, §3 |
| distinct_items | # different items sold in counted orders ("bán được bao nhiêu mặt hàng khác nhau") | §3 |
| new_customers / returning_customers | # customers whose first counted order ever is in the period / # customers with a counted order in the period who had bought before it | §3 customer identity |
| inactive_customers | # customers with no counted order in the last `args.n` days up to the period end (period `all` = up to today, `until` D = up to D); `by: customer` + `pick` lists them ("khách lâu không quay lại") | §3 |
| raw | a plain aggregate of one open table (see below) | — |

## Open tables (`raw`)
The profile's `open_tables` lists tables and columns the role vocabulary does not cover, under their own headers (key
`file|sheet`), with the type `d`, the README description `desc` and a few values. Use `raw` only when no other measure
covers the question and an open column records what is asked; no rulebook rule (statuses, returns, units) is applied to it.
- `args`: `table` (the `open_tables` key), `agg` (`count` rows · `sum` · `mean` · `min` · `max` · `nunique` distinct values),
  `column` (the column aggregated; not for `count`; for `nunique` also a list of columns = distinct combinations), `filters` (AND list of `{column, op, value}`, op `eq|ne|in|contains|not_contains|gt|gte|lt|lte`;
  text compares without accents or case; `value_column` in place of `value` compares with another column of the same row,
  op `eq|ne|gt|gte|lt|lte`: "trả sau ngày hẹn" = `{column: <ngày trả>, op: gt, value_column: <ngày hẹn>}`), `date_column` (the date column the `period` applies to; rows after as_of never count),
  `group_by` (a column, with top-level `by: "raw"`; `pick` / `having` then work as usual).
- `minus_column` (with `sum` / `mean` / `min` / `max`): the aggregate runs over `column` − `minus_column` row by row
  (fee − paid = debt, sessions bought − attended = sessions left; two date columns give the days between them: returned −
  due = days late); `nonneg: true` when the rule says the difference is never negative.
- `times_column` (with `sum` / `mean` / `min` / `max`): `column` × `times_column` row by row, `percent: true` when it is a
  percentage (amount × commission % = commission); `times`: a rate the rulebook gives multiplies each row (late fee =
  50.000 đ × days late: `column` returned date, `minus_column` due date, `nonneg: true`, `times: 50000`).
- No `period` → every row up to as_of. A `period` needs `date_column`. `where` is not used with `raw`.
- `raw` drops no row by itself: when the README, the conventions or the rulebook say some rows do not count (a note or
  status saying huỷ, a cancelled booking or ticket), add the filter that drops them (`not_contains` on that column).
- A row that runs over a span (membership, rental, contract, course, warranty: a start and an end column): `agg: active`,
  `start_column`, `end_column` (blank end = still running) counts the rows running on the period's last day (today without a
  period); with `column` it counts distinct values of it (members, rooms). "đang còn hiệu lực / đang thuê / đang hoạt động".
  The end day itself counts for an expiry / valid-until date ("còn hạn ngày D": D ≤ hết hạn); `end_exclusive: true` when
  the end is a return, check-out or paid day ("trả sau D", "chưa trả hoặc trả sau D", a guest leaving that morning).
- A stay from a start day to an end day not counted (check-in / check-out): `agg: nights`, `start_column`, `end_column`
  sums the nights falling in the period (no `date_column`); with `column` (a price per night) it sums price × nights
  ("đêm phòng", "doanh thu phòng"). `filters` / `group_by` work as usual.
- A session from a start to an end time of day (giờ vào / giờ ra, bắt đầu / kết thúc): `agg: hours`, `start_column`,
  `end_column` sums the session lengths in hours (an end before the start ran past midnight); `date_column` picks the
  period as usual ("tổng số giờ hát", "phòng nào nhiều giờ nhất" with `group_by`).
- A book kept as one sheet per month (same headers in every sheet) is one table: name any of its sheets and the rows of
  every month are read; `date_column` and the `period` pick the months.
- `deadline: true` when `date_column` is an end, expiry or due date: its days after today count ("hết hạn trong 7 ngày
  tới" = that range with `deadline: true`); without it, rows dated after today never count.
- `count` counts rows. When several rows make up one thing asked about (the lines of one ticket; one delivery trip = an
  order code + a trip number), count that thing's key instead: `agg: nunique`, `column` = its key column(s).
- `raw` reads one table as recorded, with no rule across rows. When the rows asked for are defined through another table
  (repayments = payments on orders sold on credit; the returns of orders placed in the period; tickets of one kind of
  customer), add `join`: `{table, on: [this table's key column, the other table's key column] (or a list of such pairs),
  filters (on the other table), date_column (the other table's date the period applies to), how: inner | anti}`; `inner`
  keeps the rows whose key the filtered other table has, `anti` the rows it lacks. `bring: <column>` (or a list; how inner) adds the
  other table's column to each row through its key, for `group_by`, `filters`, `column` or `times_column` ("loại xe nào
  được thuê nhiều nhất": rentals joined to the vehicle list on Biển số, `bring: Loại xe`, `group_by: Loại xe`; "hoa hồng
  thợ": tickets joined to the staff list on Thợ, `bring: Hoa hồng (%)`, `times_column` it with `percent: true`). The other table is an `open_tables`
  key or a canonical table (`orders`, `lines`, `payments` …, role columns such as `order_id`, `payment_method`, `status`).
  Without a join that defines them, a `raw` aggregate of the whole table answers a different question → `unsupported`.
- e.g. a laundry with an open sheet `NhanDo.xlsx|Phiếu` (columns Ngày nhận, Người nhận, Loại đồ, Số kg, Tiền):
  "tháng 5 chị Lan nhận bao nhiêu phiếu giặt chăn" →
  `{"type": "number", "measure": "raw", "args": {"table": "NhanDo.xlsx|Phiếu", "agg": "count", "date_column": "Ngày nhận",
  "filters": [{"column": "Người nhận", "op": "eq", "value": "Lan"}, {"column": "Loại đồ", "op": "contains", "value": "chăn"}]},
  "period": {"kind": "month", "month": "2025-05"}}`; "ai nhận nhiều kg nhất": `agg: sum, column: Số kg,
  group_by: Người nhận`, `by: "raw"`, `pick: {k: 1}`, `type: string`.
- An absence claim (`unanswerable`) must also hold for `open_tables`: if an open column records the thing asked, it is not
  unanswerable.

## Filters (`where`, AND)
Fields: `item` (name, any spelling in the data, or code), `item_group`, `customer` (code or name),
`customer_group`, `walk_in` (true = order with no customer recorded), `channel` (sales channel value as in the data;
"bán tại quầy / tại cửa hàng" = the in-store channel, not `walk_in`; "qua điện thoại" = the phone channel), `payment_method` (cash/transfer/ewallet/cod/debt as written
on the order, §1; "tm" / "tiền tươi" = cash, "ck" = transfer, "thu hộ / COD" = cod), `staff`, `shift` (morning 06:00–13:59, afternoon 14:00–21:59 by order time, §2),
`weekday` (1 = Monday … 6 = Saturday, 7 = Chủ nhật, as `calendar.csv`; "thứ Hai" = 1), `size` (item name ends with `(M)`/`(L)`, case-insensitive, §6), `order_revenue` (order-level revenue,
for "đơn có doanh thu từ X trở lên"), `table`, `area`, `branch` (chi nhánh / cơ sở as recorded on the order; also `by: branch`), `rx` (true = prescription drug, false = all other items; Nhà thuốc),
`ingredient` (active ingredient string, exact; a combination is its own class; Nhà thuốc),
`brand` / `size` (catalogue brand / size columns; share of a size or brand = `compare share` with `denom_where` the product group), `brand` / `model_line` (phones: brand / model line of the item as the split's rulebook defines them), `tradein` (true = the order has an old-phone trade-in),
`has_debt` (true = the order was sold on credit / ghi nợ; a "vay" ending a question typed without accents is the particle "vậy", not credit), `due_date` (credit orders: the due date recorded in the
debt book; value `"today"`, `"YYYY-MM-DD"` or `"YYYY-MM"` = that month; a due date after today → `gt "today"`; counting such orders up to today → period `all`), `delivery_batches` (materials
shops: # delivery batches the order has had up to today; at least 2 batches → `gte 2`; period = the order date),
`job` (repair: a job as named in the question, read as the split's rulebook defines job words; warranty tickets never match), `model`, `plate`, `warranty` (true = warranty ticket),
`debt_age` (only on `debt_left` / `debt_age`: days from the order date to the period's end date; open-debt orders only; "nợ quá 7 ngày" → `gt 7`;
age buckets = a `list` of `debt_left` specs, e.g. `lte 7` / `gte 8` + `lte 15` / `gt 15`). Ops: `eq`, `in`, `gt`, `gte`, `lt`, `lte`
(§2: "quá/hơn/trên/dưới N" exclude N; "từ N trở lên" includes N). Value matching for names: exact
after `normalize_text`, then any spelling present in the data; no match → error (the executor never
guesses a near name).

## Periods (`period`, resolved against `as_of_date`, §2)
`day {date}` · `range {from, to}` (inclusive) · `month {month: YYYY-MM}` (or `{month: M}` without
year → this year unless after today, else last year) · `quarter {year, q}` · `year {year}` ·
`today` · `yesterday` · `this_week` (Monday → today) · `last_week` (full Mon–Sun) · `this_month`
(1st → today) · `last_month` · `last_n_days {n}` (n days ending today) · `ytd` · `tet {year}`
(23 tháng Chạp → mùng 10 tháng Giêng via `calendar.csv`) · `all` (no restriction) ·
`until {date}` (stock/debt state at end
of that day). Records dated after today are ignored, except cancel/return status taken from the
order (rulebook preamble).

## Grouping and ranking
- `by`: `day` | `week` | `month` | `item` | `item_group` | `customer` | `customer_group` | `staff` |
  `payment_method` | `channel` | `shift` | `table` | `supplier` | `order` | `model` | `plate` | `brand` | `model_line`. Values: shift `morning` /
  `afternoon`; `hour` = hour of order creation (answer = start hour: `type: number`, `pick {k: 1, output: key}`); payment method as a class (`cash`, `transfer`, `ewallet`, `cod`, `debt`) or the raw
  spelling. `where` also takes `supplier` and `status`. Items and customers use their code when the shop
  has codes (§3 customer identity).
- `pick {order: desc|asc, k: 1, output: key|value|table}`: ties → code ascending, no code → name
  (§9). `k = 1` + `output: key` answers "ngày/tháng/khách/mặt hàng nào …". `output: table` → columns
  `[key, measure]`. Lists without a measure ("liệt kê") → code ascending (§9).

## Comparison (`compare`)
- `{kind: pct_change, vs}` with `vs` = `previous` (previous period of the same length; `this_month` →
  same number of days of last month, clamped at its end, §2) | `same_period_last_year` | a period
  object: (cur − base) / base × 100, 2 dp.
- `{kind: diff, vs}`: cur − base, same unit (§1).
- `{kind: share, denom_where?}`: measure with `where` / the same measure and period with
  `denom_where` (default none: shop total incl. walk-in) × 100 (§1).
  With `raw` (no `where`): `group_by` the column that names the part, top-level `by: "raw"`, and a filter on that column
  naming the part ("gói năm chiếm bao nhiêu %": filter Gói eq năm); the whole is the same aggregate over every group;
  `denom_where` holds raw filters (`{column, op, value}`) both sides keep (a huỷ note dropped). "Which has the biggest
  share" = `pick` instead of the filter; `type: table` lists every group's share.
- `{kind: pct_vs, where}`: `compare.where` is the base B and replaces the top-level filters on the same fields;
  the top-level `where` is the compared side A: (A − B) / B × 100. Afternoon vs morning (§2, the base is ca sáng):
  top-level `where shift = afternoon`, `compare.where shift = morning`.
- "Tết so với trước Tết" (§2: the same number of days right before 23 tháng Chạp): `period {kind: tet, year}` +
  `compare {kind: pct_change, vs: previous}`.
- `{kind: trend, periods: [...], direction: increasing|decreasing}` → boolean (strictly monotonic);
  the spec has no `period`. Or `by: day|week|month` with no `periods`: the spec's `period` is cut into consecutive
  days / Monday-weeks / calendar months, at least two ("tháng sau cao hơn tháng trước", "tăng đều qua các tuần").
- `{kind: gt, other: spec}` → boolean comparison of two values.

## Output formatting (§9)
Money → integer đồng (round half up); percent → 2 dp; dates `YYYY-MM-DD`, month answers `YYYY-MM`;
names exactly as in the data (most frequent spelling for the chosen code).

## Resolved in v1 (were open)
- Customer and item identity without codes: equality after removing accents, case and spaces, and a
  " - phone" suffix on names; two codes with one name → error, not a guess (§3).
- Stock at a past date: end-of-data stock − later imports + later counted sales (unit-tested only;
  dev specs used as-of dates at the data end).
- Invoice-only shops (no line table): revenue = Σ order gross ("Tiền hàng", 7/7 dev specs); item
  questions → unanswerable. Gross profit without any cost → unanswerable.
- Debt without a payments table: the ledger's debt column, only at or after the data end; else error.
- Mixed concepts beyond this list → `raw` when an open table records them, else `unsupported` (abstain) in the oracle;
  `unanswerable` only when neither the role tables nor `open_tables` record the information.

## Parser side (not part of the DSL; synthesis #2)
The LLM parser emits a free reasoning draft, then this JSON (X14, DECO-G/DCCD), with few-shot
examples chosen by masked question template (X13, DAIL-SQL) and the business profile from
`canonical()["profile"]` in the prompt (X11). Tested in the parser probe (11-01 → 11-05), not here.
