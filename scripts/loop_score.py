"""Score loop decisions (scripts/loop_eval.py) against train gold: answered / correct / wrong, precision, PA over the set.

usage: loop_score.py DECISIONS.json [--gold data/train/answers.jsonl] [--journal DIR]
With --journal, also counts runs by final status and model steps.
"""
import argparse
import collections
import json
from pathlib import Path

from datamate.parse.run import read_jsonl
from datamate.score import score_one


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("decisions")
    ap.add_argument("--gold", default="data/train/answers.jsonl")
    ap.add_argument("--journal")
    a = ap.parse_args()
    dec = json.loads(Path(a.decisions).read_text(encoding="utf-8"))
    gold = {r["id"]: r for r in read_jsonl(a.gold)}
    out = collections.Counter()
    by_votes = collections.defaultdict(collections.Counter)
    for qid, d in dec.items():
        if d["answer"] is None:
            out["abstain"] += 1
            continue
        s = score_one({"id": qid, **d["answer"]}, gold[qid])
        out["correct" if s == 1 else "wrong"] += 1
        by_votes[f"{d['votes'][0]}/{d['runs']}"]["correct" if s == 1 else "wrong"] += 1
    n, c, w = len(dec), out["correct"], out["wrong"]
    res = {"n": n, "answered": c + w, "correct": c, "wrong": w, "abstain": out["abstain"],
           "precision": round(c / max(1, c + w), 3), "pa": round((c - w) / max(1, n), 3),
           "by_votes": {k: dict(v) for k, v in sorted(by_votes.items())}}
    if a.journal:
        st, steps = collections.Counter(), collections.Counter()
        for p in Path(a.journal).glob("*.jsonl"):
            for r in read_jsonl(p)[1:]:
                if r["kind"] == "final":
                    st[r["status"]] += 1
                elif r["kind"] == "model":
                    steps["model_calls"] += 1
        res["run_status"], res["calls"] = dict(st), dict(steps)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
