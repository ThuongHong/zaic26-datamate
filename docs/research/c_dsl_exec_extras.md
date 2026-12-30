# DSL forms the executor accepts beyond c_dsl.md (not in the parse prompt; c_dsl.md is frozen)

- `where {field: debt_age, op, value}` on `debt_left` / `debt_age` only (any other measure: SpecError). Age = days from the
  order date to the end date of the period (`until` or `day`), so an order placed that day is 0. Only open-debt orders
  (left > 0) are kept, filtered by age, then summed. "quá 7 ngày" = `gt 7`. Several clauses AND together. Age buckets are a
  list-of-specs of `debt_left`: `lte 7` / `gte 8` + `lte 15` / `gt 15`. Kept out of `FIELDS` (`EXEC_ONLY_FIELDS` in exec/spec.py).
- `compare {kind: trend, direction}` with `by: day|week|month` and no `periods`: the spec's closed `period` is cut into
  consecutive days / Monday-weeks / calendar months (edges clipped), at least two; strictly monotonic. With `periods`, a
  `by` of day/week/month is ignored. Any other `by` is a SpecError.
- `net_qty` (measure; `type: number`): rulebook row "Nhập trừ bán, chênh nhập và bán" = Σ imported qty (non-cancelled imports, by import
  date in the period) minus Σ sold qty of counted orders (§1) of the period. `where` must hold the item filter (item only), no `by`.
  `args: {unit: "<unit asked for>"}` puts the result in that unit ("bao nhiêu gói" -> the item's base unit, "bao nhiêu hộp" -> its
  big unit; fractions stay fractions); without `unit` the result is in the import unit. Negative when more was sold than imported.
  Kept out of `MEASURES` (`EXEC_ONLY_MEASURES` in exec/spec.py), like `debt_age`.
