"""Evaluation only (local): how the train-question variants score against their original questions.

usage: variant_report.py VARIANT_REPLAY.jsonl ORIGINAL_REPLAY.jsonl [--show N]
Per family (noaccent, telex, vni, abbr, mixed): variants whose original question ends correct, and how many of those stay
correct / abstain / turn wrong. --show lists N broken variants per family with the original and the variant wording and the
chosen spec of each, for diagnosing failure classes (no per-question fixes: a class must hold across questions).
"""
import argparse
import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def chosen(row):
    sel = next((c for c in row["meta"].get("candidates") or [] if c.get("selection") == "selected"), None)
    return sel["repair"]["spec"] if sel else None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("variants")
    ap.add_argument("original")
    ap.add_argument("--show", type=int, default=0)
    a = ap.parse_args()
    var = {r["id"]: r for r in map(json.loads, open(a.variants, encoding="utf-8"))}
    org = {r["id"]: r for r in map(json.loads, open(a.original, encoding="utf-8"))}
    text = {q["id"]: q["question"] for f in ("data/train/questions.jsonl", "runs/variants/v1/questions.jsonl")
            for q in map(json.loads, open(ROOT / f, encoding="utf-8"))}
    stat, broken = collections.defaultdict(collections.Counter), collections.defaultdict(list)
    for vid, r in var.items():
        qid, fam = vid.split("__")
        if org[qid]["score"] != 1:
            stat[fam]["original_not_correct"] += 1
            continue
        stat[fam][{1: "correct", 0: "abstain", -1: "wrong"}[r["score"]]] += 1
        if r["score"] != 1:
            broken[fam].append((qid, vid, r))
    for fam in ("noaccent", "telex", "vni", "abbr", "mixed"):
        c = stat[fam]
        n = c["correct"] + c["abstain"] + c["wrong"]
        print(f"{fam:9} n={n:4} correct={c['correct']:4} abstain={c['abstain']:3} wrong={c['wrong']:3} "
              f"PA={(c['correct'] - c['wrong']) / max(n, 1):.3f}  (original not correct: {c['original_not_correct']})")
    for fam in ("noaccent", "telex", "vni", "abbr", "mixed"):
        for qid, vid, r in broken[fam][:a.show]:
            print(f"\n[{fam}] {r['score']:+d} {r['meta'].get('decision')}\n  Q : {text[qid]}\n  V : {text[vid]}")
            print(f"  so: {json.dumps(chosen(org[qid]), ensure_ascii=False)[:260]}")
            print(f"  sv: {json.dumps(chosen(r), ensure_ascii=False)[:260]}")


if __name__ == "__main__":
    main()
