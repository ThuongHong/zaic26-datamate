## Composing measures (`expr`)
When the rulebook defines the asked quantity as a formula of quantities the DSL can compute and no single measure gives it, write each part as a spec and combine them:
{"type": "number", "expr": {"op": "div", "a": {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2026-03"}}, "b": {"type": "number", "measure": "customer_count", "period": {"kind": "month", "month": "2026-03"}}}, "dp": 0}
- `op`: `div` (a / b), `sub` (a − b), `add` (a + b), `pct_change` (100 × (a − b) / b).
- `a` and `b` are ordinary number specs, each with its own `where` and `period`. No `by`, `pick`, `compare`, list or nested `expr` inside them.
- `type: percent` multiplies `div` by 100. `dp` = the decimal places the rulebook asks for (default 0 for number, 2 for percent).
- If a single measure gives the quantity, use it. If a part cannot be computed, use `unsupported`.
