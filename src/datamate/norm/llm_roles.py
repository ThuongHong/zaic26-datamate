"""G3: map columns the deterministic normaliser cannot resolve to existing roles with an LLM (greedy, thinking off).

Output keys are `file|sheet-or-table|column` (canon.role_key). Deterministic roles always win in canonical()."""
import argparse
import json
import time
from collections import Counter
from pathlib import Path

from datamate.llm import Req
from datamate.norm import roles as R
from datamate.norm.canon import _desc_map, canonical, classify, health, resolve_columns, role_key
from datamate.norm.load import load_business
from datamate.norm.values import _empty

VERSION = "g3-v3c"  # v3c: glossary without the Public-only roles; v3: returned_qty in the role vocabulary (header rule "SL trả")
ONBOARD_VERSION = "onboard-v1"  # one-shot G3 mapping + health-check feedback loop
README_CHARS = 6000
N_SAMPLES, SAMPLE_CHARS = 3, 40
SEED = 0

GLOSSARY = {
    "order_id": "order / bill code, shared by the lines of one order", "line_no": "sequence number of a line inside an order or import",
    "ordered_at": "date or datetime of the sale (the transaction date of a sales row or order)", "order_time": "time of day only, to be combined with the order date",
    "status_raw": "order status as written in the file", "customer_id": "customer code (empty for walk-in customers)",
    "customer_name": "customer name", "customer_group": "customer group / tier", "channel": "sales channel",
    "payment_method": "payment method (cash, transfer, ...)", "staff": "selling staff code or name",
    "order_gross": "goods total of the whole order before order-level discount",
    "order_total": "what the customer must pay for the whole order, after order discount, incl. delivery fee",
    "paid": "money the customer actually paid on the order (a payment), not the sale value", "debt_left": "amount still owed on the order",
    "debt_days": "number of days of credit allowed", "due_date": "date the debt must be settled", "table": "table or room of the order",
    "area": "area / zone of the table", "guests": "number of guests of the order",
    "item_id": "item / product code", "item_name": "item / product name", "item_group": "item / product group or category",
    "qty": "quantity in the unit of the line", "qty_base": "quantity converted to the base unit",
    "returned_qty": "quantity the customer gave back (SL trả), not the quantity sold",
    "base_unit": "smallest counting unit of an item", "unit_price": "price of one line unit",
    "amount": "money value of one sale line (qty × unit price − line discount); not a payment", "cost": "cost of one sale unit",
    "big_unit": "larger unit of an item (box, carton, ton)", "factor": "number of base units in one big unit",
    "price": "current sale price in the catalog", "stock": "stock in base unit at the end of the data",
    "rx": "prescription-only flag of a drug (kê đơn / thuốc kê đơn: true/false)",
    "ingredient": "active ingredient(s) of a drug (hoạt chất), several joined by ' + '",
    "import_id": "import slip / purchase receipt code", "supplier_id": "supplier code", "supplier_name": "supplier name",
    "import_total": "total of the whole import slip", "import_status": "import slip status",
    "import_unit": "unit of an import line", "import_price": "price of one import unit", "import_amount": "total of an import line",
    "price_from": "date from which a new price applies", "new_price": "price valid from that date", "old_price": "price before the change",
    "delivery_date": "delivery date", "delivery_batch": "delivery batch number", "plate": "vehicle plate", "driver": "driver name",
    "payment_id": "payment receipt code", "paid_at": "time of a payment", "pay_amount": "amount of one payment",
    "phone": "phone number", "address": "address", "created_at": "date a catalog record (item, customer, supplier) was created in the software; never the date of a sale, payment or import",
    "size": "size / pack of a catalogue item (S, M, L, 4-6kg, ...)", "brand": "brand of a catalogue item",
    "registered_at": "date a customer registered / joined the member list", "vehicle": "vehicle of a repair ticket: model and plate in one cell",
    "job": "what was done on a repair ticket (the work cell)", "commission_pct": "commission percent of a mechanic", "imei": "IMEI / serial number of a sold device", "tradein": "money taken for the customer's old phone, deducted from the order",
    "note": "free-text note", "empty": "column with no data",
    "creator": "name of the user who created the row (never a date)", "customer_type": "kind of customer (individual / company); not the customer group",
    "expense_amount": "money spent in one line of an expense book", "lot_id": "lot / batch code of a drug (not a delivery batch)",
    "expiry": "expiry date of a lot (hạn dùng)", "order_discount": "discount on the whole order", "ship_fee": "delivery fee of the order",
    "shift_cash": "cash taken in a work shift", "shift_name": "work shift (morning / afternoon)", "shift_net": "net cash of a work shift",
    "name": "generic name (item or customer, decided by the kind of table)", "date": "generic date (order, payment or import, decided by the kind of table)",
    "discount": "generic discount (line or order, decided by the kind of table)",
    "status": "generic status (order or import, decided by the kind of table)", "unit": "generic unit of measure",
}
KINDS = {
    "orders": "one row per order (order code, date, customer, totals, status)", "lines": "sale lines: one row per item sold in an order",
    "payments": "one row per payment receipt", "items": "item catalog", "inventory": "stock per item",
    "customers": "customer list", "imports": "one row per import slip", "import_lines": "one row per item of an import slip",
    "unit_conversions": "big unit to base unit factors per item", "price_history": "price changes over time per item",
    "debt_terms": "credit terms per order (due date, days allowed)", "deliveries": "delivery book without sale amounts",
}


def vocabulary() -> set[str]:
    return (set(R.DESC_ROLES.values()) | set(R.NAME_ROLES.values()) | set(R.CONV_ROLES.values())) - {None}


def system_prompt() -> str:
    roles = "\n".join(f"- {k}: {v}" for k, v in GLOSSARY.items())
    kinds = "\n".join(f"- {k}: {v}" for k, v in KINDS.items())
    return ("You map the columns of one table of a Vietnamese small-business data export to column roles.\n"
            f"Roles (use only these names):\n{roles}\n\nKinds of table the roles are later used for:\n{kinds}\n\n"
            "Answer with one JSON object {column name: role or null} covering the columns listed under 'Columns to map', "
            "nothing else. Use null when no role fits.")


def _samples(series) -> list[str]:
    out = []
    for v in series:
        s = str(v).strip()[:SAMPLE_CHARS]
        if not _empty(v) and s and s not in out:
            out.append(s)
        if len(out) == N_SAMPLES:
            break
    return out


def user_prompt(readme_text, t, resolved, todo) -> str:
    parts = [f"README (truncated):\n{readme_text[:README_CHARS]}\n"] if readme_text is not None else []
    parts.append(f"File: {t['file']}\nSheet/table: {t['sheet'] or t.get('table') or '-'}")
    if resolved:
        parts.append("Already resolved columns: " + json.dumps(resolved, ensure_ascii=False))
    parts.append("Columns to map (with sample values):\n" + "\n".join(
        f"- {json.dumps(c, ensure_ascii=False)}: {json.dumps(_samples(t['df'][c]), ensure_ascii=False)}" for c in todo))
    return "\n".join(parts)


def parse_reply(text, todo, biz, t):
    """-> ({column: role}, problems). Bad JSON / unknown role / unknown column -> problem row, no mapping."""
    where = {"business_id": biz, "file": t["file"], "sheet": t["sheet"] or t.get("table")}
    i = text.find("{")
    try:
        if i < 0:
            raise ValueError("no object")
        obj, _ = json.JSONDecoder().raw_decode(text[i:])
        if not isinstance(obj, dict):
            raise TypeError("not an object")
    except (ValueError, TypeError) as e:
        return {}, [{"problem": "llm_bad_json", **where, "error": str(e), "reply": text[:300]}]
    out, problems = {}, []
    for c, r in obj.items():
        if c not in todo:
            problems.append({"problem": "llm_unknown_column", **where, "column": c})
        elif r is None:
            continue
        elif not isinstance(r, str) or r not in GLOSSARY:  # a list or object in place of one role name too
            problems.append({"problem": "llm_unknown_role", **where, "column": c, "role": str(r)[:60]})
        else:
            out[c] = r
    return out, problems


def configure_greedy(llm):
    if hasattr(llm, "kw"):  # VLLMChat
        llm.kw["enable_thinking"] = False
        llm.cfg.update(temperature=0.0, top_p=1.0, enable_thinking=False)


def _todo(t, readme, conv, mask):
    cols = list(t["df"].columns)
    det, _ = resolve_columns(cols, _desc_map(readme, t["file"], t["sheet"]), conv)
    return det, cols if mask else [c for c in cols if det[c] is None]


def _eval_rows(biz, raw, roles, rows):
    readme, conv = raw["readme"], R.conv_pairs(raw["readme"]["conventions"])
    for t in raw["tables"]:
        cols = list(t["df"].columns)
        det, _ = resolve_columns(cols, _desc_map(readme, t["file"], t["sheet"]), conv)
        m, sheet = {c: roles[role_key(t, c)] for c in cols if role_key(t, c) in roles}, t["sheet"] or t.get("table")
        rows += [{"business_id": biz, "file": t["file"], "sheet": sheet, "column": c, "ref_role": det[c], "llm_role": m.get(c)} for c in cols]
        rows.append({"business_id": biz, "file": t["file"], "sheet": sheet,
                     "ref_kind": classify({r for r in det.values() if r}), "llm_kind": classify(set(m.values()))})


def map_business(llm, biz_dir, mask=False, rows=None):
    """-> (roles {file|sheet|column: role}, problems). With mask, README text and descriptions are hidden and every column is
    mapped; `rows` (a list) then receives the eval rows."""
    biz_dir = Path(biz_dir)
    raw = load_business(biz_dir)
    readme, conv = raw["readme"], R.conv_pairs(raw["readme"]["conventions"])
    text = None if mask else (biz_dir / "README.md").read_text(encoding="utf-8")
    configure_greedy(llm)
    jobs = []
    for t in raw["tables"]:
        det, todo = _todo(t, readme, conv, mask)
        if todo:
            res = {} if mask else {c: r for c, r in det.items() if r}
            msgs = [{"role": "system", "content": system_prompt()}, {"role": "user", "content": user_prompt(text, t, res, todo)}]
            jobs.append((t, det, todo, Req(f"{biz_dir.name}|{role_key(t, '')}", 0, msgs, SEED)))
    gens = llm.generate([j[3] for j in jobs]) if jobs else []
    roles, problems = {}, []
    for (t, det, todo, req), g in zip(jobs, gens, strict=True):
        if g.finish == "overflow":
            problems.append({"problem": "llm_overflow", "business_id": biz_dir.name, "file": t["file"], "sheet": t["sheet"] or t.get("table")})
            continue
        m, p = parse_reply(g.text, todo, biz_dir.name, t)
        problems += p
        roles.update({role_key(t, c): r for c, r in m.items()})
    if mask and rows is not None:
        _eval_rows(biz_dir.name, raw, roles, rows)
    return roles, problems


HINTS = {
    "no_dated_orders": "no order has a parsed date: the sale date column (ordered_at) is missing or mapped to the wrong role",
    "dates_out_of_range": "order dates fall outside the calendar or after the end of the data: a date column is mapped to the wrong role",
    "llm_lines_rejected": "the sale lines built from this table do not reconcile with the order totals, so the table was dropped: "
                          "a money or quantity column is mapped to the wrong role (e.g. a payment mapped as the line amount)",
    "duplicate_role": "two columns of this table got the same role, so one was discarded: decide which column really has the role and "
                      "give the other its own role (compare the sample values; e.g. a quantity in retail units vs in base units)",
    "b_dropped": "rows of tables that match no table kind were dropped: map the columns so the table gets a kind",
    "c_parse": "a column of this role does not parse as the expected type: it holds another kind of value",
    "d_keys": "keys of a child table do not resolve to the parent table: an id column is mapped to the wrong role",
    "revenue_not_positive": "the sum of the sale-line amounts of the orders is not positive: the amount column is wrong or missing",
    "catalog_not_unique": "a catalogue table (items, stock or customers) has many rows per key: it is a transaction table (sale lines, "
                          "import lines) whose order / import code column is missing or mapped to the wrong role",
}


def feedback_prompt(base, prev, fails) -> str:
    items = "\n".join(f"- {f['check']}: value {f['value']}, required {f['threshold']}. {HINTS.get(f['check'], '')}\n  "
                      + json.dumps({k: v for k, v in f.items() if k not in ("check", "value", "threshold", "sources", "file", "sheet")},
                                   ensure_ascii=False, default=str) for f in fails)
    return (f"{base}\n\nYour previous mapping of these columns: {json.dumps(prev, ensure_ascii=False)}\n\n"
            f"The dataset built from your mappings of this business failed these health checks:\n{items}\n\n"
            "Correct the mapping if a mistake of yours causes the failures. Answer with the full corrected JSON object "
            "{column name: role or null} for ALL columns listed under 'Columns to map', nothing else.")


def _changes(a, b) -> int:
    return sum(a.get(k) != b.get(k) for k in a.keys() | b.keys())


def onboard_business(llm, biz_dir, mask=False, rounds=3, trace=None, rows=None):
    """G3 one-shot (round 0), then up to `rounds` re-asks: canonical() -> health(); the tables involved in a failure (all LLM-mapped
    tables for a business-level failure) get one re-ask with the failed checks and examples. Keeps the round with fewest critical
    failures, then fewest role changes vs round 0. -> (roles, problems); `trace` gets one row per round."""
    biz_dir = Path(biz_dir)
    biz, t0 = biz_dir.name, time.time()
    roles0, problems = map_business(llm, biz_dir, mask)
    raw = load_business(biz_dir)
    readme, conv = raw["readme"], R.conv_pairs(raw["readme"]["conventions"])
    text = None if mask else (biz_dir / "README.md").read_text(encoding="utf-8")
    cur, best, mine = roles0, None, []
    for rnd in range(rounds + 1):
        fails = health(canonical(biz_dir, cur, mask))
        n_ch = _changes(cur, roles0)
        row = {"business_id": biz, "round": rnd, "n_fail": len(fails), "fails": [f["check"] for f in fails], "n_changed": n_ch,
               "elapsed_s": round(time.time() - t0, 2), "kept": False}
        mine.append(row)
        if best is None or (len(fails), n_ch) < best[0]:
            best = ((len(fails), n_ch), cur, row)
        if not fails or rnd == rounds:
            break
        t0 = time.time()
        jobs = []
        for t in raw["tables"]:
            det, todo = _todo(t, readme, conv, mask)
            if not todo:  # fully deterministic table: the loop cannot change it
                continue
            fs = [f for f in fails if "sources" not in f or [t["file"], t["sheet"]] in f["sources"]]
            if fs:
                res = {} if mask else {c: r for c, r in det.items() if r}
                prev = {c: cur.get(role_key(t, c)) for c in todo}
                msgs = [{"role": "system", "content": system_prompt()},
                        {"role": "user", "content": feedback_prompt(user_prompt(text, t, res, todo), prev, fs)}]
                jobs.append((t, todo, Req(f"{biz}|{role_key(t, '')}|r{rnd + 1}", rnd + 1, msgs, SEED)))
        if not jobs:
            break
        nxt = dict(cur)
        for (t, todo, _), g in zip(jobs, llm.generate([j[2] for j in jobs]), strict=True):
            if g.finish == "overflow":
                problems.append({"problem": "llm_overflow", "business_id": biz, "file": t["file"], "sheet": t["sheet"] or t.get("table"),
                                 "round": rnd + 1})
                continue
            m, p = parse_reply(g.text, todo, biz, t)
            problems += [{**x, "round": rnd + 1} for x in p]
            if any(x["problem"] == "llm_bad_json" for x in p):
                continue  # keep the previous mapping of this table
            nxt = {k: v for k, v in nxt.items() if k not in {role_key(t, c) for c in todo}}
            nxt.update({role_key(t, c): r for c, r in m.items()})
        cur = nxt
    best[2]["kept"] = True
    if trace is not None:
        trace += mine
    if mask and rows is not None:
        _eval_rows(biz, raw, best[1], rows)
    return best[1], problems


def health_summary(trace_rows) -> dict:
    """Counts only (no business names) over the kept round of each business."""
    kept = [r for r in trace_rows if r["kept"]]
    return {"n_businesses": len(kept), "n_healthy": sum(r["n_fail"] == 0 for r in kept),
            "failing_checks": dict(Counter(c for r in kept for c in r["fails"]))}


def _append(path, rows):
    with open(path, "a", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


def map_all(llm, split, businesses, out, mask=False, onboard=False, rounds=3):
    """Resumable per business: businesses already in g3_roles.json are skipped. Returns {business: roles}.
    With onboard, also appends the per-round rows to onboard_trace.jsonl."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    f = out / "g3_roles.json"
    allr = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    for b in businesses:
        if b in allr:
            continue
        rows, trace = [], []
        try:
            if onboard:
                roles, problems = onboard_business(llm, Path(split) / "data" / b, mask, rounds, trace, rows)
                _append(out / "onboard_trace.jsonl", trace)
            else:
                roles, problems = map_business(llm, Path(split) / "data" / b, mask, rows)
        except Exception as e:  # noqa: BLE001 - one business's files or reply never stop the others: rule roles only
            roles, problems = {}, [{"problem": "g3_failed", "business_id": b, "error": f"{type(e).__name__}: {e}"[:300]}]
        _append(out / "g3_problems.jsonl", problems)
        if mask:
            _append(out / "g3_eval_rows.jsonl", rows)
        allr[b] = roles
        f.write_text(json.dumps(allr, ensure_ascii=False, indent=1), encoding="utf-8")
    return allr


def main(argv=None):
    from datamate.predict import _revision, _version, make_llm

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--mask", action="store_true")
    ap.add_argument("--businesses", nargs="+")
    ap.add_argument("--onboard", action="store_true", help=f"{ONBOARD_VERSION}: health-check feedback loop after the one-shot mapping")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--health-summary", action="store_true", help="write health_summary.json (counts only; needs --onboard)")
    a = ap.parse_args(argv)
    split, out = Path(a.split), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    bs = a.businesses or cfg.get("businesses") or sorted(p.name for p in (split / "data").iterdir() if p.is_dir())
    meta = {"config": cfg, "prompt_version": ONBOARD_VERSION if a.onboard else VERSION, "model": cfg["model"], "mask": a.mask, "businesses": bs,
            "onboard": a.onboard, "rounds": a.rounds if a.onboard else 0,
            "sampling": {"temperature": 0.0, "enable_thinking": False}, "seed": SEED,
            "revision": _revision(cfg["model"]) if cfg["backend"] == "vllm" else None,
            "versions": {p: _version(p) for p in ("vllm", "torch", "transformers", "pandas")},
            "start": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "end": None}
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    map_all(make_llm(cfg), split, bs, out, a.mask, a.onboard, a.rounds)
    if a.health_summary:
        if not a.onboard:
            raise SystemExit("--health-summary needs --onboard")
        tr = [json.loads(x) for x in (out / "onboard_trace.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        (out / "health_summary.json").write_text(json.dumps(health_summary(tr), indent=2), encoding="utf-8")
    meta["end"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
