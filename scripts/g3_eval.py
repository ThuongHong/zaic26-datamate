"""G3 DEV measurement from g3_eval_rows.jsonl: role accuracy and table-kind accuracy, business-cluster bootstrap 95% CI.
  g3_eval.py ROWS_JSONL    (pure JSON in, JSON out)"""
import collections
import json
import sys
from pathlib import Path

import numpy as np

N_BOOT, SEED, TOP = 2000, 0, 15


def acc(rows, ref, llm):
    """-> accuracy over rows with a non-None `ref` field, cluster bootstrap (resample businesses) CI."""
    per = collections.defaultdict(lambda: [0, 0])
    for r in rows:
        if r.get(ref) is not None:
            per[r["business_id"]][0] += r[llm] == r[ref]
            per[r["business_id"]][1] += 1
    a = np.array(list(per.values()), dtype=float)
    if not len(a):
        raise ValueError(f"no rows with {ref}")
    rng = np.random.default_rng(SEED)
    idx = rng.integers(0, len(a), size=(N_BOOT, len(a)))
    boot = a[idx, 0].sum(1) / a[idx, 1].sum(1)
    return {"acc": a[:, 0].sum() / a[:, 1].sum(), "ci95": [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))],
            "n": int(a[:, 1].sum()), "n_businesses": len(a)}


def evaluate(rows):
    cols = [r for r in rows if "column" in r]
    tabs = [r for r in rows if "ref_kind" in r]
    conf = collections.Counter((r["ref_role"], r["llm_role"]) for r in cols if r["ref_role"] is not None and r["llm_role"] != r["ref_role"])
    return {"role": acc(cols, "ref_role", "llm_role"), "kind": acc(tabs, "ref_kind", "llm_kind"),
            "top_errors": [{"ref": k[0], "llm": k[1], "n": n} for k, n in conf.most_common(TOP)]}


if __name__ == "__main__":
    rows = [json.loads(x) for x in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if x.strip()]
    print(json.dumps(evaluate(rows), indent=2, ensure_ascii=False))
