"""Query-spec (DSL, docs/research/c_dsl.md) validation. `validate` raises SpecError on anything the executor cannot evaluate."""

import re

TYPES = {"number", "percent", "date", "string", "list", "table", "boolean", "unanswerable"}
MEASURES = {
    "revenue", "order_count", "avg_order_value", "cancel_rate", "status_count", "customer_count", "qty", "gross_profit",
    "net_profit", "unit_price", "import_total", "avg_import_price", "import_qty", "debt_left", "debt_added",
    "debt_collected", "debt_age", "stock", "stock_big", "stock_value", "delivery_batches", "delivered_qty", "price_effect",
    "active_days", "import_count", "cash_in", "voucher_total", "points_total", "ship_total", "new_members",
    "warranty_rate", "plate_count", "repeat_plates", "commission", "tradein_total", "customer_pays", "overdue_customers",
    "instalments_due", "instalments_left", "instalments_overdue", "instalments_due_count", "warranty_count", "warranty_devices", "expiring_value", "expiring_lots", "expiring_items", "nearest_expiry",
    "net_qty", "discount_total", "refund_total", "expense_total", "items_per_order", "distinct_items", "new_customers",
    "returning_customers", "inactive_customers", "raw", "active_days", "import_count",
}
FIELDS = {"item", "item_group", "customer", "customer_group", "walk_in", "channel", "payment_method", "staff", "shift",
          "size", "order_revenue", "table", "area", "supplier", "status", "rx", "ingredient", "expense_group", "weekday", "branch",
          "brand", "warranty", "model", "plate", "job", "tradein", "model_line"}
EXEC_ONLY_MEASURES = set()  # measures the executor accepts but the parse prompt does not teach (net_qty joined MEASURES in parse-v9)
RULE_MEASURES: dict = {}  # rule_<id> -> head, compiled from this split's novel rulebook rows (datamate.rulec); empty on train
EXEC_ONLY_FIELDS = {"debt_age", "due_date", "has_debt", "delivery_batches"}  # accepted by validate/executor but kept out of FIELDS: the parse prompt must stay byte-identical
OPS = {"eq", "in", "gt", "gte", "lt", "lte"}
BY = {"day", "week", "month", "item", "item_group", "customer", "customer_group", "staff", "payment_method", "channel",
      "shift", "table", "supplier", "order", "expense_group", "raw", "hour", "branch", "model", "plate", "brand", "model_line"}
RAW_AGGS = {"count", "sum", "mean", "min", "max", "nunique", "active", "nights", "hours"}
RAW_OPS = {"eq", "ne", "in", "contains", "not_contains", "gt", "gte", "lt", "lte"}
PERIOD_KEYS = {  # kind -> required keys
    "day": {"date"}, "range": {"from", "to"}, "month": {"month"}, "quarter": {"q"}, "year": {"year"}, "today": set(),
    "yesterday": set(), "this_week": set(), "last_week": set(), "this_month": set(), "last_month": set(),
    "last_n_days": {"n"}, "ytd": set(), "tet": {"year"}, "until": {"date"}, "all": set(),
}
EXPR_OPS = {"div", "sub", "add", "pct_change"}
COMPARE = {"pct_change", "diff", "share", "pct_vs", "trend", "gt"}


def measures(spec):
    """Every "measure" value in the spec, document order, recursive."""
    if isinstance(spec, dict):
        return [v for k, x in spec.items() for v in ([x] if k == "measure" and isinstance(x, str) else measures(x))]
    return [m for x in spec for m in measures(x)] if isinstance(spec, list) else []


class SpecError(ValueError):
    pass


def _req(cond, msg):
    if not cond:
        raise SpecError(msg)


def validate_period(p):
    _req(isinstance(p, dict) and p.get("kind") in PERIOD_KEYS, f"bad period {p!r}")
    miss = PERIOD_KEYS[p["kind"]] - p.keys()
    _req(not miss, f"period {p['kind']} misses {sorted(miss)}")


def validate(spec: dict) -> dict:
    _req(isinstance(spec, dict), "spec must be an object")
    if isinstance(spec.get("where"), dict):
        spec["where"] = [spec["where"]] if spec["where"] else []
    if isinstance(spec.get("compare"), dict) and isinstance(spec["compare"].get("where"), dict):
        spec["compare"]["where"] = [spec["compare"]["where"]] if spec["compare"]["where"] else []
    _req(spec.get("type") in TYPES, f"bad type {spec.get('type')!r}")
    if spec["type"] == "unanswerable":
        return spec
    if "expr" in spec:  # lever E: a formula of two plain number specs
        e, dp = spec["expr"], spec.get("dp", 0)
        _req(spec["type"] in {"number", "percent"} and isinstance(e, dict) and e.get("op") in EXPR_OPS, "bad expr")
        _req(isinstance(dp, int) and not isinstance(dp, bool) and 0 <= dp <= 4, f"bad dp {dp!r}")
        for k in ("a", "b"):
            s = e.get(k)
            _req(isinstance(s, dict) and s.get("type") in {"number", "percent"}
                 and all(s.get(x) is None for x in ("expr", "items", "by", "pick", "compare")), f"bad expr part {k}")
            validate(s)
        return spec
    if "items" in spec:
        _req(spec["type"] == "list" and isinstance(spec["items"], list) and spec["items"], "bad list-of-specs")
        for s in spec["items"]:
            validate(s)
        return spec
    if spec.get("measure") in RULE_MEASURES:  # a compiled rule takes the period only
        _req(spec["type"] == RULE_MEASURES[spec["measure"]]["output"], f"{spec['measure']} is a {RULE_MEASURES[spec['measure']]['output']}")
        _req(not any(spec.get(k) for k in ("where", "by", "args", "compare", "pick", "having")), f"{spec['measure']} takes a period only")
        if spec.get("period") is not None:
            validate_period(spec["period"])
        return spec
    _req(spec.get("measure") in MEASURES | EXEC_ONLY_MEASURES, f"unknown measure {spec.get('measure')!r}")
    _req(isinstance(spec.get("args", {}), dict), "args must be an object")
    _req(not spec.get("args", {}).get("per_order") or spec["measure"] == "customer_pays", "args.per_order only applies to customer_pays")
    _req(spec["measure"] != "net_qty" or any(w.get("field") == "item" for w in spec.get("where") or []), "net_qty needs where item")
    if spec["measure"] == "raw":
        a = spec.get("args") or {}
        _req(isinstance(a.get("table"), str) and a.get("agg", "count") in RAW_AGGS, "raw needs args.table and agg in " + "/".join(sorted(RAW_AGGS)))
        col = a.get("column")
        _req(a.get("agg") != "active" or isinstance(a.get("start_column"), str), "raw agg active needs args.start_column (and end_column)")
        _req(a.get("agg") not in {"nights", "hours"} or isinstance(a.get("start_column"), str) and isinstance(a.get("end_column"), str),
             "raw agg nights / hours needs args.start_column and args.end_column")
        _req(a.get("agg", "count") in {"count", "active", "nights", "hours"} or isinstance(col, str)
             or (a.get("agg") == "nunique" and isinstance(col, list) and col and all(isinstance(x, str) for x in col)),
             "raw agg other than count needs args.column (nunique: a column or a list of columns)")
        for f in a.get("filters") or []:
            _req(isinstance(f, dict) and isinstance(f.get("column"), str) and f.get("op", "eq") in RAW_OPS
                 and ("value" in f or isinstance(f.get("value_column"), str) and f.get("op", "eq") in {"eq", "ne", "gt", "gte", "lt", "lte"}),
                 f"bad raw filter {f!r}")
        _req(not a.get("end_exclusive") or a.get("agg") == "active", "raw end_exclusive belongs to agg active")
        _req(a.get("agg") in {"active", "nights", "hours"} or not (a.get("start_column") or a.get("end_column")),
             "raw start_column / end_column belong to agg active / nights / hours")
        _req("where" not in a, "raw: filter with args.filters, not args.where")
        _req((spec.get("compare") or {}).get("kind") != "share" or spec.get("by") == "raw",
             "raw takes no where: a share of raw groups by the column naming the part (args.group_by, by \"raw\", a filter on that column) or divides two raw specs with expr")
        _req(not a.get("minus_column") or isinstance(a["minus_column"], str) and isinstance(col, str) and a.get("agg") in {"sum", "mean", "min", "max"},
             "raw minus_column needs a column and agg sum / mean / min / max")
        _req(not (a.get("times_column") or a.get("times") is not None) or isinstance(col, str) and a.get("agg") in {"sum", "mean", "min", "max"},
             "raw times_column / times need a column and agg sum / mean / min / max")
        _req(not a.get("times_column") or isinstance(a["times_column"], str), "raw times_column is one column")
        _req(a.get("times") is None or isinstance(a["times"], (int, float)) and not isinstance(a["times"], bool), "raw times is a number")
        _req((spec.get("by") == "raw") == bool(a.get("group_by")), "raw: by \"raw\" goes with args.group_by")
        _req(not spec.get("where"), "raw: filter with args.filters, not where")
        for j in [a["join"]] if isinstance(a.get("join"), dict) else a.get("join") or []:
            on = j.get("on") if isinstance(j, dict) else None
            pairs = on if isinstance(on, list) and on and isinstance(on[0], list) else [on]
            _req(isinstance(j, dict) and isinstance(j.get("table"), str) and j.get("how", "inner") in {"inner", "anti"}
                 and all(isinstance(p, list) and len(p) == 2 and all(isinstance(x, str) for x in p) for p in pairs),
                 f"bad raw join {j!r}: needs table, on [left column, right column] (or a list of pairs), how inner|anti")
            for f in j.get("filters") or []:
                _req(isinstance(f, dict) and isinstance(f.get("column"), str) and f.get("op", "eq") in RAW_OPS and "value" in f, f"bad raw join filter {f!r}")
            br = j.get("bring")
            _req(br is None or j.get("how", "inner") == "inner" and (isinstance(br, str) or isinstance(br, list) and br and all(isinstance(x, str) for x in br)),
                 "raw join bring: a column (or a list) of the other table, with how inner")
    for w in spec.get("where") or []:
        _req(isinstance(w, dict) and w.get("field") in FIELDS | EXEC_ONLY_FIELDS and w.get("op", "eq") in OPS and "value" in w, f"bad where {w!r}")
        _req(w.get("op", "eq") != "in" or isinstance(w["value"], list), "op in needs a list")
        _req(w["field"] != "debt_age" or spec["measure"] in {"debt_left", "debt_age"}, "where debt_age only applies to debt_left / debt_age")
    if spec.get("period") is not None:
        validate_period(spec["period"])
    _req(spec.get("by") is None or spec["by"] in BY, f"bad by {spec.get('by')!r}")
    pk = spec.get("pick")
    if pk is not None:
        _req(isinstance(pk, dict) and pk.get("order", "desc") in {"desc", "asc"} and pk.get("output", "key") in {"key", "value", "table", "count", "share"}
             and isinstance(pk.get("k", 1), int) and pk.get("k", 1) >= 1, f"bad pick {pk!r}")
        _req(spec.get("by"), "pick needs by")
        _req(pk.get("output") != "share" or spec.get("having"), "pick share needs having")
    c = spec.get("compare")
    if c is not None:
        _req(isinstance(c, dict) and c.get("kind") in COMPARE, f"bad compare {c!r}")
        k = c["kind"]
        if k in {"pct_change", "diff"}:
            v = c.get("vs", "previous")
            _req(isinstance(v, dict) or v in {"previous", "same_period_last_year"}, f"bad vs {v!r}")
            if isinstance(v, dict):
                validate_period(v)
        if k == "pct_vs":
            _req(isinstance(c.get("where"), list) and c["where"], "pct_vs needs where")
        if k == "trend":
            # Canonicalize op / direction
            if "direction" not in c:
                if c.get("op") in {"strictly_increasing", "increasing"}:
                    c["direction"] = "increasing"
                elif c.get("op") in {"strictly_decreasing", "decreasing"}:
                    c["direction"] = "decreasing"
            # Canonicalize granularity / by
            if "by" not in spec or not spec["by"]:
                spec["by"] = c.get("granularity") or c.get("by")
            # Canonicalize string periods
            ps = c.get("periods")
            if isinstance(ps, list):
                norm_ps = []
                for p in ps:
                    if isinstance(p, str):
                        if re.match(r"^\d{4}-\d{2}$", p):
                            norm_ps.append({"kind": "month", "month": p})
                        elif re.match(r"^\d{4}-\d{2}-\d{2}$", p):
                            norm_ps.append({"kind": "day", "date": p})
                        else:
                            norm_ps.append(p)
                    else:
                        norm_ps.append(p)
                c["periods"] = norm_ps
                ps = norm_ps

            _req(c.get("direction") in {"increasing", "decreasing"} and spec.get("by") in {None, "day", "week", "month"}, "bad trend")
            if ps is None:  # no periods: the spec's period is cut into consecutive `by` units
                _req(spec.get("period") is not None and spec.get("by"), "trend needs periods or period + by day/week/month")
            else:
                _req(isinstance(ps, list) and len(ps) >= 2, "bad trend")
                for p in ps:
                    validate_period(p)
        if k == "gt":
            _req(isinstance(c.get("other"), dict), "gt needs other spec")
            validate(c["other"])
    return spec
