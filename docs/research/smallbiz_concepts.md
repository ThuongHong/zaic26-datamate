# Small-business concepts vs the DSL (2026-11-12)

Purpose: Private adds industries. Points come from general shop knowledge the DSL can apply to any business whose files
G3 maps to roles, not from rules for single questions. Sources: the **train** rulebook (§ refs) and general retail /
service practice. No public-test content.

Coverage: **yes** = a DSL measure / filter / option exists and executes from roles; **partial** = expressible only for
some layouts or by composition; **no** = not expressible (the parser must answer `unsupported`, i.e. abstain).

## Sales and orders
| Concept (owner wording) | DSL | Coverage | Note |
|---|---|---|---|
| Doanh thu, bán được bao nhiêu tiền (§1) | revenue | yes | |
| Số đơn, số bill, số hoá đơn (§1) | order_count | yes | |
| Đơn huỷ / trả, tỉ lệ huỷ (§1) | status_count, cancel_rate | yes | |
| Giá trị trung bình một đơn (§3) | avg_order_value | yes | |
| Số khách, khách mua (§3) | customer_count | yes | |
| Theo kênh, hình thức thanh toán, ca, giờ, ngày trong tuần (§1, §2) | where/by channel, payment_method, shift, hour, weekday | yes | |
| Giảm giá trên đơn, chiết khấu | — | **no** | voucher_total / points_total cover only those columns; a generic "tiền giảm giá" measure is missing |
| Số món / số mặt hàng trung bình mỗi đơn (giỏ hàng) | — | **no** | items per order |
| Số mặt hàng khác nhau đã bán | — | partial | via by item + pick count |
| Tiền khách trả lại / hoàn tiền khi trả hàng | — | **no** | refund amount (status_count gives only the count) |
| Đặt cọc, trả trước | — | **no** | deposit columns |
| Phí phục vụ, phí ship, VAT | ship_total | partial | §2 "Phí phục vụ" is not an item; no tax measure |

## Customers
| Concept | DSL | Coverage | Note |
|---|---|---|---|
| Khách mua nhiều nhất, trung thành nhất | revenue / active_days by customer | yes | |
| Nhóm khách (sỉ / lẻ / thành viên) (§1) | where/by customer_group | yes | |
| Khách mới / khách quay lại, tỉ lệ khách quay lại | new_members (member list only) | partial | first-purchase date per customer is not a measure |
| Khách lâu không quay lại | — | **no** | last purchase date per customer |

## Money owed and cash
| Concept | DSL | Coverage | Note |
|---|---|---|---|
| Còn nợ, nợ thêm, thu nợ, tuổi nợ (§4) | debt_left, debt_added, debt_collected, debt_age | yes | |
| Trả góp, kỳ góp, quá hạn | instalments_* , overdue_customers | yes | |
| Tiền mặt thu theo ca | cash_in | yes | |
| Chi phí theo loại (điện, nước, mặt bằng, lương) | — | **no** | net_profit subtracts expenses, but expenses are not a measure of their own |

## Goods
| Concept | DSL | Coverage | Note |
|---|---|---|---|
| Bán chạy, bán được bao nhiêu <đơn vị> (§3) | qty, net_qty | yes | |
| Nhập hàng, giá nhập bình quân, nhà cung cấp (§5) | import_total, import_qty, avg_import_price, import_count | yes | |
| Tồn kho, tồn theo đơn vị lớn, giá trị tồn (§5) | stock, stock_big, stock_value | yes | |
| Hết hàng cuối ngày, hàng ế (§5) | stock + having; qty + args.sold_before | yes | |
| Lãi gộp, lãi ròng, hàng lời nhất (§3, §5) | gross_profit, net_profit | yes | |
| Hạn dùng, lô sắp hết hạn (Nhà thuốc) | expiring_*, nearest_expiry | yes | pharmacy lots only; generic expiry columns of other shops untested |
| Giá bán ngày D, hiệu ứng tăng giá (§5) | unit_price, price_effect | yes | |
| Size, topping, combo | where size; toppings split in canon | partial | combos not modelled |
| Giao nhiều đợt (Vật liệu) | delivery_batches, delivered_qty | yes | |

## Staff and services
| Concept | DSL | Coverage | Note |
|---|---|---|---|
| Nhân viên bán giỏi, chăm chỉ (§3) | revenue / active_days by staff | yes | |
| Hoa hồng, tiền công thợ | commission | partial | needs a commission % in README / staff list |
| Lượt khách, phiếu dịch vụ, lịch hẹn, huỷ hẹn | order_count (tickets) | partial | appointments / no-shows not modelled |
| Gói dịch vụ, thẻ, số buổi còn lại | — | **no** | prepaid packages |
| Bảo hành, tỉ lệ bảo hành | warranty_* | yes | |
| Công suất phòng / bàn, giờ cao điểm | by hour, where table/area | partial | occupancy needs a capacity column |

## Time and comparison (§2)
All period kinds (ngày, tuần, tháng, quý, năm, N ngày, từ đầu năm, Tết, khoảng), comparisons (chênh lệch, % thay đổi,
tỉ trọng, xu hướng, cùng kỳ) and thresholds are covered.

## Candidates (general, not industry-specific), for the user to choose
1. `discount_total`: line + order discounts of counted orders (any shop with a discount column).
2. `refund_total`: money of returned orders / lines.
3. `items_per_order` and `distinct_items`: basket size, assortment sold.
4. `expense_total` by expense category (the cost book that net_profit already reads).
5. Customer recency: `first_purchase` / `last_purchase` dates, new vs returning customers, customers not back in N days.
6. `deposit_total` (đặt cọc / trả trước) when a deposit column exists.
Each needs: a G3 role for its column (where one is needed), executor code from roles only, MEANING text for the parser,
a guard entry citing the rulebook row it relies on (or "general" for concepts with no row), tests on synthetic tables,
and a train replay with zero regressions.
