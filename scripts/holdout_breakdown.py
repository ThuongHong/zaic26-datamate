"""Aggregate-only HOLDOUT breakdown of a parser run: R1 outcome counts per business and stratum, and sample error
classes (first 60 chars of our executor's error message). Prints counts only, never question text or answers."""
import json
import re
import sys
from collections import Counter, defaultdict

from p1_score import read
from parse_analyze import TRAIN, load_arms, question_rows

STRATA = {"L": {"biz_101", "biz_104", "biz_115", "biz_129"}, "I": {"biz_119", "biz_120", "biz_121", "biz_122"},
          "F": {"biz_123", "biz_124"}}  # generalisation-probe §2


def main(run_dirs):
    by_id = load_arms(run_dirs)["P-main"]
    gold = {g["id"]: g for g in read(TRAIN / "answers.jsonl") if g["id"] in by_id}
    rows = question_rows(by_id, gold)
    out = {"per_business": {}, "per_stratum": {}, "errors": Counter()}
    agg = defaultdict(Counter)
    for r in rows:
        k = {1: "correct", -1: "wrong", 0: "abstain"}[r["r1"]]
        agg[r["business_id"]][k] += 1
        agg["stratum " + next(s for s, b in STRATA.items() if r["business_id"] in b)][k] += 1
    for k, c in sorted(agg.items()):
        n = sum(c.values())
        (out["per_stratum"] if k.startswith("stratum") else out["per_business"])[k] = {
            "n": n, **c, "pa": round((c["correct"] - c["wrong"]) / n, 3), "coverage": round((c["correct"] + c["wrong"]) / n, 3)}
    for ss in by_id.values():
        for s in ss.values():
            if s["status"] != "ok":
                # HOLDOUT is aggregate only: model free text (unsupported, invalid_json) is dropped, and values
                # quoted from the question are cut from our own error templates
                msg = "" if s["status"] in {"unsupported", "invalid_json"} else re.sub(r"'value': .*|'[^']*'", "…", str(s.get("error") or ""))
                out["errors"][f'{s["status"]}: {re.sub(r"[0-9]+", "N", msg)[:60]}'] += 1
    out["errors"] = dict(out["errors"].most_common(15))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
