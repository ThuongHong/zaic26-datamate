"""R2 (docs/experiments/2026-10-30-full-pipeline.md 1b): how many DEV answers stay correct when a business is "unseen".
  r2_masked_exec.py --samples S.jsonl --arm P-main --g3 g3_roles.json --split data/train --out FILE.json
Re-runs every cached spec twice: on canonical(biz) (ref) and on canonical(biz, g3[biz], mask=True) (masked: column roles only
from G3 roles made with the README masked). R1 vote (parse_analyze.majority) per condition, scored against gold. Single process.
Output: overall + per business {n, correct, wrong, abstain, pa, precision, coverage}, ref->masked transitions, table health
per business and condition, ids that go correct->wrong. DEV only (asserted). Run on Kaggle CPU (scripts/kaggle_job.py)."""
import argparse
import collections
import json
from pathlib import Path

from p1_score import TRAIN, read
from parse_analyze import majority

from datamate.score import score_one

NAMES = {1: "correct", -1: "wrong", 0: "abstain"}


def tally(scores):
    n, c, w = len(scores), scores.count(1), scores.count(-1)
    a = n - c - w
    return {"n": n, "correct": c, "wrong": w, "abstain": a, "pa": (c - w) / n if n else None,
            "precision": c / (c + w) if c + w else None, "coverage": (c + w) / n if n else None}


def summarize(rows):
    """rows: [{id, business_id, ref, masked}] with scores in {1, -1, 0}."""
    by_biz = collections.defaultdict(list)
    for r in rows:
        by_biz[r["business_id"]].append(r)
    trans = collections.Counter(f"{NAMES[r['ref']]}->{NAMES[r['masked']]}" for r in rows)
    return {"overall": {k: tally([r[k] for r in rows]) for k in ("ref", "masked")},
            "by_business": {b: {k: tally([r[k] for r in rs]) for k in ("ref", "masked")} for b, rs in sorted(by_biz.items())},
            "transitions": {f"{a}->{b}": trans[f"{a}->{b}"] for a in NAMES.values() for b in NAMES.values()},
            "correct_to_wrong": sorted(r["id"] for r in rows if r["ref"] == 1 and r["masked"] == -1)}


def health(c):
    o = c["tables"].get("orders")
    return {"rows": {k: len(v) for k, v in c["tables"].items()},
            "dated_orders": o is not None and "ordered_at" in o and bool(o["ordered_at"].notna().any()),
            "problems": dict(collections.Counter(p["problem"] for p in c["problems"]))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--samples", required=True)
    ap.add_argument("--arm", default="P-main")
    ap.add_argument("--g3", required=True)
    ap.add_argument("--split", default=str(TRAIN))
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    from datamate.norm.canon import canonical
    from datamate.parse.extract import run_spec
    split = Path(a.split)
    splits = json.loads(Path("docs/splits.json").read_text(encoding="utf-8"))
    g3 = json.loads(Path(a.g3).read_text(encoding="utf-8"))
    qs = {q["id"]: q for q in read(split / "questions.jsonl")}
    gold = {r["id"]: r for r in read(split / "answers.jsonl")}
    by = collections.defaultdict(list)
    for r in read(a.samples):
        if r["arm"] == a.arm:
            by[r["id"]].append(r)
    biz = sorted({qs[i]["business_id"] for i in by})
    if bad := [b for b in biz if b not in splits["dev"] or b in splits["holdout"]]:
        raise ValueError(f"not DEV-only: {bad}")
    if miss := [b for b in biz if b not in g3]:
        raise ValueError(f"businesses missing from G3 roles: {miss}")
    canon = {b: {"ref": canonical(split / "data" / b), "masked": canonical(split / "data" / b, g3[b], mask=True)} for b in biz}
    rows = []
    for qid, ss in sorted(by.items()):
        q = qs[qid]
        row = {"id": qid, "business_id": q["business_id"]}
        for cond in ("ref", "masked"):
            ex = [dict(s, **dict(zip(("status", "answer", "error"), run_spec(s["spec"], canon[q["business_id"]][cond], q["as_of_date"]))))
                  if s["spec"] is not None else s for s in ss]
            row[cond] = score_one(majority(ex), gold[qid])
        rows.append(row)
    out = {"samples": a.samples, "arm": a.arm, "g3": a.g3, **summarize(rows),
           "table_health": {b: {k: health(c) for k, c in cs.items()} for b, cs in canon.items()}}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in out["overall"].items():
        print(k, v)
    print("transitions", {k: v for k, v in out["transitions"].items() if v}, "| correct->wrong:", len(out["correct_to_wrong"]))


if __name__ == "__main__":
    main()
