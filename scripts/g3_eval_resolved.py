"""G3 DEV measure, exploratory variant (defined after g3-v1's errors): roles compared after canon.GENERIC resolution by the
reference table kind, plus key executor roles; business-cluster bootstrap 95% CI.  g3_eval_resolved.py ROWS_JSONL"""
import collections
import json
import sys
from pathlib import Path

import numpy as np

from datamate.norm.canon import GENERIC

KEY = {"order_id", "ordered_at", "amount", "order_total", "order_gross", "status_raw", "item_name", "item_id", "qty", "unit_price",
       "customer_name", "paid", "pay_amount"}


def ci(d):
    b = list(d)
    x, n = np.array([d[i][0] for i in b]), np.array([d[i][1] for i in b])
    rng = np.random.default_rng(0)
    bs = [x[s].sum() / n[s].sum() for s in (rng.integers(0, len(b), len(b)) for _ in range(2000))]
    return round(x.sum() / n.sum(), 4), [round(float(np.percentile(bs, q)), 4) for q in (2.5, 97.5)], int(n.sum())


def main():
    rows = [json.loads(line) for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if line.strip()]
    kind = {(r["business_id"], r["file"], r["sheet"]): r["ref_kind"] for r in rows if "ref_kind" in r}
    res = lambda r, k: (GENERIC[r].get(k) or GENERIC[r].get("default")) if r in GENERIC else r
    by, key, err = collections.defaultdict(lambda: [0, 0]), collections.defaultdict(lambda: [0, 0]), collections.Counter()
    for r in (r for r in rows if "column" in r and r["ref_role"]):
        k = kind[(r["business_id"], r["file"], r["sheet"])]
        a, b = res(r["ref_role"], k), res(r["llm_role"], k) if r["llm_role"] else None
        ok = a == b
        by[r["business_id"]][0] += ok
        by[r["business_id"]][1] += 1
        if a in KEY:
            key[r["business_id"]][0] += ok
            key[r["business_id"]][1] += 1
        if not ok:
            err[(a, b)] += 1
    print(json.dumps({"resolved_role_acc": ci(by), "key_role_acc": ci(key),
                      "top_errors_resolved": [[a, b, n] for (a, b), n in err.most_common(12)]}, indent=1))


if __name__ == "__main__":
    main()
