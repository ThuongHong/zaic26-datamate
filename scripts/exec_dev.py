"""Executor development loop. `sample`: stratified DEV question sample (never oracle ids / HOLDOUT; questions only, no gold).
`run`: execute tests/fixtures/exec_dev_specs.jsonl and compare with gold (allowed: development data, read after writing the specs)."""
import argparse
import collections
import json
import pickle
import random
import re
import warnings
from pathlib import Path

from datamate.exec.run import ExecError, execute
from datamate.norm.canon import canonical
from datamate.score import score_one

FIXES = """Fixes found through this loop (first run 102/140):
- canon: 'TỔNG NGÀY'/'Tổng tháng'/'Cộng'/'Ghi chú' footer rows with an amount but no quantity were sale lines (revenue 2-3x too big) -> dropped as non-data
- canon: a table-assignment sheet (order, table, area, guests) was a second 'orders' table -> orders merged per order_id
- canon: the delivery book (order, item, batch, date, plate, qty_base) was classified as sale lines -> classified as deliveries
- exec: invoice-only shop has no lines -> order goods total (tiền hàng) is the revenue; item questions are unanswerable
- exec: shops without customer data (walk_in unknown) -> customer questions unanswerable instead of crashing
- exec: customer names with ' - phone' suffix are matched after stripping the phone
- exec: shift needs the time of day: taken from a same-date creation-time column when ordered_at has no time
- exec: base unit of an item without catalog = unit of lines sold without conversion; missing qty_base filled with qty x factor
- exec: trend comparison and price_effect need no period; dict-valued compare.vs crashed the validator
- spec: 127 'cơm trắng ... bao nhiêu phần' was my spec error (qty, not revenue)
"""
ROOT = Path("data/train")
CACHE = Path("runs/exec_dev/cache")
FIX = Path("tests/fixtures/exec_dev_specs.jsonl")
LOG = Path("runs/exec_dev/exec_dev.log")
HEAD = re.compile(r'^\{"id": "([^"]+)", "business_id": "([^"]+)"')


def eligible():
    """Question lines of DEV businesses that are not oracle ids; the id/business are read before the text is parsed."""
    oracle = set(json.loads(Path("docs/experiments/2026-10-29-c-oracle/ids.json").read_text()))
    dev = set(json.loads(Path("docs/splits.json").read_text())["dev"])
    for line in (ROOT / "questions.jsonl").open():
        m = HEAD.match(line)
        if m and m.group(2) in dev and m.group(1) not in oracle:
            yield json.loads(line)


def load(biz):
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / f"{biz}.pkl"
    if not p.exists():
        warnings.filterwarnings("ignore")
        c = canonical(ROOT / "data" / biz)
        p.write_bytes(pickle.dumps({k: c[k] for k in ("tables", "readme", "biz_dir", "profile")}))
    return pickle.loads(p.read_bytes())


def sample(n_per, seed=0):
    by = collections.defaultdict(list)
    for q in eligible():
        by[q["business_id"]].append(q)
    rng = random.Random(seed)
    for b in sorted(by):
        for q in rng.sample(by[b], min(n_per, len(by[b]))):
            print(json.dumps(q, ensure_ascii=False))


def run(only=None):
    specs = [json.loads(x) for x in FIX.open() if x.strip()]
    gold = {}
    ids = {s["id"] for s in specs}
    for line in (ROOT / "answers.jsonl").open():
        m = re.match(r'^\{"id": "([^"]+)"', line)
        if m and m.group(1) in ids:
            gold[m.group(1)] = json.loads(line)
    canon, rows = {}, []
    for s in specs:
        if only and s["business_id"] != only and s["id"] != only:
            continue
        b = s["business_id"]
        if b not in canon:
            canon[b] = load(b)
        try:
            pred = execute(s["spec"], canon[b], s["as_of_date"])
            sc = score_one({"type": pred["type"], "answer": pred["answer"]}, gold[s["id"]])
            err = None
        except ExecError as e:
            pred, sc, err = None, None, f"{type(e).__name__}: {e}"
        except Exception as e:  # noqa: BLE001 - dev loop reports every failure
            pred, sc, err = None, None, f"BUG {type(e).__name__}: {e}"
        rows.append((s, pred, gold[s["id"]], sc, err))
    top = lambda sp: sp.get("measure") or ("list" if "items" in sp else sp["type"])
    stat = collections.defaultdict(lambda: [0, 0])
    out = []
    for s, pred, g, sc, err in rows:
        m = top(s["spec"])
        stat[m][0] += 1
        stat[m][1] += sc == 1
        if sc != 1:
            out.append(f"{s['id']} {s['business_id']} {m} score={sc} err={err}\n   spec={json.dumps(s['spec'], ensure_ascii=False)}\n   pred={json.dumps(pred, ensure_ascii=False)[:300]}\n   gold={json.dumps({k: g[k] for k in ('type', 'answer')}, ensure_ascii=False)[:300]}")
    n, ok = sum(v[0] for v in stat.values()), sum(v[1] for v in stat.values())
    summ = [f"overall {ok}/{n}"] + [f"  {m}: {v[1]}/{v[0]}" for m, v in sorted(stat.items(), key=lambda kv: -kv[1][0])]
    text = "\n".join(summ + out + ["", FIXES])
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text(text)
    print(text)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sample", "run"])
    ap.add_argument("--n", type=int, default=7)
    ap.add_argument("--only")
    a = ap.parse_args()
    sample(a.n) if a.cmd == "sample" else run(a.only)
