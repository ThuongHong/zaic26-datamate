"""Names present in the business data that the question probably mentions (accent-free token overlap)."""
import re

from datamate.parse.mask import _plain

FIELDS = {"item": "item_name", "item_group": "item_group", "customer": "customer_name", "supplier": "supplier_name"}


def _tokens(s):
    return [t for t in re.split(r"[^0-9a-z]+", _plain(s)) if t]


def candidates(question, canon, k=8):
    """{field: [names]} for item, item_group, customer, supplier; names in original spelling, best first."""
    q = set(_tokens(question))
    out = {}
    for field, col in FIELDS.items():
        names = {str(v) for t in canon["tables"].values() if col in t for v in t[col].dropna().unique()}
        scored = []
        for name in names:
            toks = set(_tokens(name))
            hit = toks & q
            if toks and len(hit) / len(toks) >= 0.5 and any(len(t) >= 3 or any(c.isdigit() for c in t) for t in hit):
                scored.append((-len(hit) / len(toks), -len(hit), name))
        if scored:
            out[field] = [n for *_, n in sorted(scored)[:k]]
    return out
