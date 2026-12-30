"""Run canonical() over every train business and report the pre-registered normaliser checks."""
import json
import os
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from datamate.norm.canon import _row_match, canonical, has_dated_orders

PUBLIC = os.environ.get("CANON_SPLIT") == "public"  # public: load check only (no splits, no gold)
ROOT = Path("data/public_test/public_test/data" if PUBLIC else "data/train/data")
OUT = Path("runs/norm/canon_public.json" if PUBLIC else "runs/norm/canon_train.json")


def run(biz: str) -> dict:
    try:
        c = canonical(ROOT / biz)
    except Exception as e:  # noqa: BLE001 - the failure is the result of check (a)
        return {"biz": biz, "checks": {"a_ran": {"value": False, "pass": False, "error": f"{type(e).__name__}: {e}",
                                                  "trace": traceback.format_exc()[-1500:]}}}
    st = c["stats"]
    probs: dict[str, dict] = {}
    for p in c["problems"]:
        d = probs.setdefault(p["problem"], {"n": 0, "examples": []})
        d["n"] += 1
        if len(d["examples"]) < 2:
            d["examples"].append({k: v for k, v in p.items() if k != "problem"})
    lines = c["tables"].get("lines")
    return {"biz": biz, "dated_orders": has_dated_orders(c["tables"]),
            "row_match": None if lines is None else _row_match(lines),  # S7(d) calibration of the G3 row check
            "kinds": st["rows_kept"], "rows_raw": st["rows_raw_total"], "checks": st["checks"],
            "problems": probs, "coverage": st["coverage"],
            "stats": {k: st[k] for k in ("fill_order_id", "fills", "non_data", "dup_dropped", "blank_dropped",
                                         "unclassified_rows", "qty_base_default_suspicious", "returned_by_negative_qty", "orders_from_lines")
                      if k in st}}


def line(r: dict) -> str:
    ch = r["checks"]
    f = lambda k: ("-" if ch.get(k, {}).get("value") is None else f"{ch[k]['value']:.4f}") + ("" if ch.get(k, {}).get("pass") else "!")
    kinds = ",".join(f"{k}:{v}" for k, v in r.get("kinds", {}).items())
    probs = ",".join(f"{k}={v['n']}" for k, v in r.get("problems", {}).items())
    return f"{r['biz']} a={f('a_ran')} b_drop={f('b_dropped')} acc={f('b_accounted')} c_parse={f('c_parse')} d_keys={f('d_keys')} | {kinds} | rows={r.get('rows_raw')} | {probs}"


def main_public():
    bizs = sorted(p.name for p in ROOT.iterdir() if p.is_dir())
    with ProcessPoolExecutor(int(os.environ.get("NORM_WORKERS", "4"))) as ex:
        res = list(ex.map(run, bizs))
    for r in res:
        print(("" if r.get("dated_orders") else "NO_DATED_ORDERS ") + line(r), flush=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"businesses": res}, ensure_ascii=False, indent=1, default=str))


def main():
    if PUBLIC:
        return main_public()
    sp = json.loads(Path("docs/splits.json").read_text())
    bizs = sorted(sp["dev"] + sp["holdout"])
    with ProcessPoolExecutor(int(os.environ.get("NORM_WORKERS", "4"))) as ex:
        res = list(ex.map(run, bizs))
    for r in res:
        print(line(r), flush=True)
    ok = {r["biz"]: all(c["pass"] for c in r["checks"].values()) for r in res}
    cov = {s: Counter() for s in ("dev", "holdout")}
    for r in res:
        s = "dev" if r["biz"] in sp["dev"] else "holdout"
        if "coverage" in r:
            cov[s]["n"] += r["coverage"]["n"]
            cov[s]["mapped"] += r["coverage"]["mapped"]
    summary = {"dev_pass": sum(ok[b] for b in sp["dev"]), "dev_n": len(sp["dev"]),
               "holdout_pass": sum(ok[b] for b in sp["holdout"]), "holdout_n": len(sp["holdout"]),
               "readme_desc_coverage": {s: dict(c) for s, c in cov.items()}}
    print(f"DEV passing all checks: {summary['dev_pass']}/{summary['dev_n']}  HOLDOUT: {summary['holdout_pass']}/{summary['holdout_n']}")
    print("README description coverage:", summary["readme_desc_coverage"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"summary": summary, "businesses": res}, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
