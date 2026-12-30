"""Closest real filter values for executor 'not found' errors (arm flag value_hints): pure, no LLM."""
import ast
import re

from datamate.parse.mask import _plain

COLS = {"item": "item_name", "item group": "item_group", "item_group": "item_group", "channel": "channel",
        "customer_group": "customer_group", "customer": "customer_name"}
NOT_FOUND = re.compile(r"^(item group|item|channel|customer_group|customer) (.+) not found in data$", re.DOTALL)
NO_SALES = "filter matches no sales in any period"
STATUS_ERR = "status_count needs args.status"
SPEC_FIELD = {"item": "item", "item_group": "item group", "customer": "customer", "customer_group": "customer_group", "channel": "channel"}
CAP = 600


def _tri(s):
    s = f"  {s} "
    return {s[i:i + 3] for i in range(len(s) - 2)}


def _sim(a, b):
    """Max over (lowercase, accent-stripped) variants of character-trigram Jaccard."""
    best = 0.0
    for x, y in ((a.lower(), b.lower()), (_plain(a), _plain(b))):
        ta, tb = _tri(x), _tri(y)
        best = max(best, len(ta & tb) / len(ta | tb))
    return best


def _values(canon, col):
    return sorted({str(v) for t in canon["tables"].values() if col in t for v in t[col].dropna().unique()})


def _asks(rows):
    """Distinct (field, value) -> True when the value exists but never sells (so it is not suggested again)."""
    out = {}
    for r in rows:
        e = r.get("error") or ""
        if m := NOT_FOUND.match(e):
            try:
                v = ast.literal_eval(m[2])
            except (ValueError, SyntaxError):
                v = m[2].strip("'\"")
            out[(m[1], str(v))] = None
        elif e == NO_SALES:  # the named filter exists but never sells: show neighbours of it
            for w in (r.get("spec") or {}).get("where") or []:
                if w.get("field") in SPEC_FIELD:
                    for v in w["value"] if isinstance(w.get("value"), list) else [w.get("value")]:
                        out[(SPEC_FIELD[w["field"]], str(v))] = True
        elif e == STATUS_ERR:
            out[("status", None)] = None
    return out


def candidates(rows, canon, k=8):
    """rows: earlier sample rows (dicts with error, spec). Returns the VALUE CANDIDATES block or ''."""
    lines = []
    for (field, x), exists in _asks(rows).items():
        if field == "status":
            vals = _values(canon, "status")
            line = f'status needs one of: {", ".join(json_q(v) for v in vals)}.'
        else:
            vals = [v for v in _values(canon, COLS[field]) if not (exists and _plain(v) == _plain(x))]
            if not vals:
                continue
            top = sorted(vals, key=lambda v: (-_sim(x, v), v))[:k]
            line = f'{field} "{x}" is not in the data. Closest values: {", ".join(json_q(v) for v in top)}'
        lines.append(line)
    out = "=== VALUE CANDIDATES ==="
    for ln in lines:
        if len(out) + len(ln) + 1 > CAP:
            break
        out += "\n" + ln
    return out if len(out) > len("=== VALUE CANDIDATES ===") else ""


def json_q(v):
    return '"' + v.replace('"', "'") + '"'
