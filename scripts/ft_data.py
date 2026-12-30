"""Fine-tune data: distinct gold-verified specs (executed answer scores +1) from parse samples of one DEV fold.

Folds are by business: fold k = docs/splits.json dev[k::2]. Writes train.jsonl {id, business_id, spec} for the
fold's businesses and eval_ids.json = the 300 DEV eval ids of the OTHER fold (the fine-tuned model never sees them)."""
import argparse
import collections
import json
from pathlib import Path

from datamate.score import score_one

ROOT = Path(__file__).resolve().parents[1]
EVAL_IDS = ROOT / "docs/experiments/2026-10-29-parser-probe/ids.json"


def read(p):
    return [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]


def build(samples, gold, train_biz):
    seen, rows, stats = set(), [], collections.Counter()
    for r in samples:
        if r["business_id"] not in train_biz or r["id"] not in gold:
            continue
        stats["samples"] += 1
        if r.get("status") != "ok" or score_one(r["answer"], gold[r["id"]]) != 1:
            continue
        key = (r["id"], json.dumps(r["spec"], sort_keys=True, ensure_ascii=False))
        if key not in seen:
            seen.add(key)
            rows.append({"id": r["id"], "business_id": r["business_id"], "spec": r["spec"]})
    stats["rows"], stats["questions"] = len(rows), len({r["id"] for r in rows})
    stats["questions_sampled"] = len({r["id"] for r in samples if r["business_id"] in train_biz})
    return rows, dict(stats)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--samples", nargs="+", required=True)
    ap.add_argument("--fold", type=int, choices=(0, 1), required=True, help="train fold; eval on the other")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    dev = json.loads((ROOT / "docs/splits.json").read_text())["dev"]
    train_biz, eval_biz = set(dev[a.fold::2]), set(dev[1 - a.fold::2])
    qs = {q["id"]: q for q in read(ROOT / "data/train/questions.jsonl")}
    gold = {g["id"]: g for g in read(ROOT / "data/train/answers.jsonl")}
    rows, stats = build([r for f in a.samples for r in read(f)], gold, train_biz)
    eval_ids = [i for i in json.loads(EVAL_IDS.read_text()) if qs[i]["business_id"] in eval_biz]
    assert not {r["business_id"] for r in rows} & {qs[i]["business_id"] for i in eval_ids}, "fold leak"
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "train.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (out / "eval_ids.json").write_text(json.dumps(eval_ids))
    stats["eval_ids"] = len(eval_ids)
    (out / "stats.json").write_text(json.dumps(stats, indent=1))
    print(stats)


if __name__ == "__main__":
    main()
