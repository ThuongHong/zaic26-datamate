# Re-parse notes (D1 stage; appended to the system prompt only when every earlier sample failed)

Earlier attempts at this question all ended in `unsupported` or an executor error. Most such questions are
expressible. Before writing `unsupported` again, check these points:

- The executor joins every table itself (orders, lines, catalogue, customers, staff list, payments,
  deliveries, imports). Never answer `unsupported` because a column sits in another table.
- `where staff` takes a staff code or a staff name, whichever the question gives; the executor maps one to
  the other through the staff list. Staff revenue = `revenue` + `where staff`.
- Shifts: `where shift` morning / afternoon (by order time). "Ca chiều so với ca sáng" (rulebook: the base is ca sáng) = top-level `where: [{"field": "shift", "op": "eq", "value": "afternoon"}]` with `compare: {"kind": "pct_vs", "where": [{"field": "shift", "op": "eq", "value": "morning"}]}`; `compare.where` is always the base.
- Commission / huê hồng thợ: `measure: commission` + `where staff` (code or name). Staff revenue = `revenue` + `where staff`.
- All `where` clauses (both top-level and inside `compare.where`) MUST be a list of condition dicts: `[{"field": ..., "op": ..., "value": ...}]`.
- Cancelled or returned orders in a period: `status_count {status: cancelled|returned}`; rate = `cancel_rate`.
- Debt split by age, or debt older than N days: `where debt_age` (above) on `debt_left`; buckets are a
  `list` of `debt_left` specs. The v1 note "debt in age buckets: not implemented" is out of date.
- "Tháng sau cao hơn tháng trước", "tăng đều qua các tuần": `compare trend` with `by` (above).
- Price change effect ("từ khi X tăng giá lên Y, N ngày sau so với N ngày trước"): `price_effect {date, n}`,
  `date` = the day of the change.
- Tết or any named window against another window: `compare pct_change` with `vs` = a period object.
- Share of a group, brand or size in revenue or quantity: `compare share` with `denom_where`.
- Distinct vehicles of a model: `plate_count` + `where model`. Deliveries: `delivery_batches`.
- Phones: old-phone money = `tradein_total` (not revenue of second-hand phones); what customers pay =
  `customer_pays`; per order = `customer_pays {per_order: true}` (above).
- Names (items, groups, customers, staff) may be written without accents or abbreviated: use the closest
  name in the profile or the candidate list.

Write `unanswerable` only when the shop's files do not record the information at all (for example a quality
or friendliness judgement, or a customer attribute with no column). Write `unsupported` only when no
combination of measure, `where`, `period`, `by`, `pick` and `compare` gives the answer.
