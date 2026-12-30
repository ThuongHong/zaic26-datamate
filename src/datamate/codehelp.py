"""Verified helper library for G2 v2 code (docs/experiments/2026-10-30-full-pipeline.md §7.6).

Imported into the sandbox namespace next to `tables`, `as_of` and `calendar`; every helper goes through the same
executor code as the DSL path (datamate.exec.run), so rulebook rules are implemented once. `setup` binds one business and date."""
import inspect
import re

from datamate.exec import period as P
from datamate.exec import run as R
from datamate.exec.spec import BY, FIELDS, MEASURES, OPS, PERIOD_KEYS, SpecError, validate
from datamate.sandbox import TYPES

_S = {}
COMMON_ARGS = ("per_day", "sold_before")  # args read outside the m_* functions (_value / _universe)


def setup(canon, as_of, calendar):
    """Bind the business (`canon`: dict with tables + readme), as_of and calendar (DataFrame or csv path) to the helpers."""
    cal = P.load_calendar(str(calendar)) if isinstance(calendar, str) or hasattr(calendar, "__fspath__") else calendar
    _S.clear()
    _S.update(ctx=R.Ctx(canon, as_of, cal), as_of=P._date(as_of), cal=cal)
    return _S["as_of"], cal


def _ctx():
    if "ctx" not in _S:
        raise RuntimeError("codehelp.setup() was not called")
    return _S["ctx"]


def metric(name, period=None, where=None, by=None, **args):
    """One verified DSL metric (rulebook §1-§8 as the executor implements them). Without `by`: the final rounded value
    (money int, counts int, rates 2 decimals). With `by`: dict label -> UNROUNDED value (rank it, then fmt_answer it).
    `where` = list of {"field", "op", "value"}; may raise ExecError ("not found in data", "period required") or Unanswerable."""
    c = _ctx()
    if name in _S.get("hidden", ()):  # rule-hidden task variant: fails exactly like a name outside MEASURES
        raise SpecError(f"unknown measure {name!r}")
    spec = {"type": "number", "measure": name, "args": args, "period": period, "where": where or [], "by": by}
    validate(spec)
    if not by:
        return R._leaf(c, spec)
    rng = R._rng(c, spec)
    v = R._value(c, spec, rng)
    if args.get("sold_before"):
        v = R._universe(c, spec, v, rng)
    return {c.label(by, k): x for k, x in v.items()}


def period(p):
    """Resolve a DSL period dict, e.g. {"kind": "month", "month": "2026-03"}, against as_of -> (start, end) dates; None = open end."""
    return P.resolve(p, _S["as_of"] if "as_of" in _S else _ctx().as_of, _S["cal"])


def tet_range(year):
    """Rulebook calendar rule: Tết `year` = 23 tháng Chạp (year-1) .. mùng 10 tháng Giêng (year), as (start, end) solar dates."""
    return P.tet_range(year, _ctx().cal)


def valid_orders(period=None, where=None):
    """Orders the rulebook counts (status completed or shipping, date <= as_of, line-level `where` applied); `period` is a DSL period dict."""
    c = _ctx()
    return c.orders(where or [], P.resolve(period, c.as_of, c.cal) if period else (None, None), R.COUNTED)


def rank(values, k=1, order="desc"):
    """Top-k [(key, value)] of a dict by value; ties broken by key ascending as text (rulebook §9). order: desc or asc."""
    return R._sort(values, order)[:k]


def round_half_up(x, nd=0):
    """Rulebook §9 rounding, half up at nd decimals (Python's round() is banker's rounding); int if nd == 0 else float."""
    return R._num(x, nd)


def fmt_answer(value, type):
    """Build the `answer` dict as the executor does: number (int if whole else 2 decimals; round money with round_half_up first), percent (2 decimals), boolean, date (ISO text), string, list, table ({"columns", "rows"}), unanswerable."""
    if type not in TYPES:
        raise ValueError(f"type must be one of {sorted(TYPES)}")
    if type == "unanswerable":
        return {"type": type, "answer": value if isinstance(value, str) else ""}
    if type == "boolean":
        value = bool(value)
    elif type == "percent":
        value = R._num(value, 2)
    elif type == "number":
        value = int(value) if float(value).is_integer() else R._num(value, 2)
    elif type == "date":
        value = value.isoformat() if hasattr(value, "isoformat") else str(value)
    return {"type": type, "answer": value}


HELPERS = (metric, period, tet_range, valid_orders, rank, round_half_up, fmt_answer)


def install(g, canon):
    """Sandbox side: define tables, as_of, calendar and the helpers in the namespace `g` (needs g["AS_OF"], g["CALENDAR_PATH"])."""
    as_of, cal = setup(canon, g["AS_OF"], g["CALENDAR_PATH"])
    _S["hidden"] = frozenset(g.get("HIDDEN", ()))
    g.update(tables=canon["tables"], as_of=as_of, calendar=cal)
    g.update({f.__name__: f for f in HELPERS})


# §6 industry names (public rulebook rows): kept out of the code-gen prompt so it stays byte-identical to the stored F2 training prompts (runs/f1/sft.jsonl)
SECTION6 = {"measure": {"voucher_total", "points_total", "ship_total", "new_members", "warranty_rate", "plate_count", "repeat_plates", "commission", "tradein_total", "customer_pays", "overdue_customers", "instalments_due", "instalments_left", "instalments_overdue", "instalments_due_count", "warranty_count", "warranty_devices", "expiring_value", "expiring_lots", "expiring_items", "nearest_expiry"},
            "where": {"brand", "warranty", "model", "plate", "job", "tradein", "model_line"}, "by": {"model", "plate", "brand", "model_line"}}


def helper_doc(hidden=()):
    """Prompt text: every helper's signature + first docstring line, and the metric vocabulary generated from the executor (minus `hidden` names)."""
    lines = [f"- `{f.__name__}{inspect.signature(f)}`: " + " ".join(inspect.getdoc(f).splitlines()) for f in HELPERS]
    args = {m: sorted(set(re.findall(r'\ba(?:\.get\(|\[)"(\w+)"', inspect.getsource(R.MEASURE_FN[m])))) for m in MEASURES if m not in set(hidden) | SECTION6["measure"]}
    lines.append(f"metric names (extra **args per name; all accept {', '.join(COMMON_ARGS)}):")
    lines += [f"  - {m}" + (f": {', '.join(a)}" if a else "") for m, a in sorted(args.items())]
    lines.append("where fields: " + ", ".join(sorted(FIELDS - SECTION6["where"])) + "; ops: " + ", ".join(sorted(OPS)))
    lines.append("by: " + ", ".join(sorted(BY - SECTION6["by"])))
    lines.append("period kinds (required keys): " + "; ".join(f"{k}({', '.join(sorted(v))})" if v else k for k, v in sorted(PERIOD_KEYS.items())))
    return "\n".join(lines)
