"""Branch H baseline: R1 (>= 2 executed samples agree, no guards) on all DEV questions from the cached DSL runs.
Writes per-question rows + summary, the 5 business folds (seed 2026) and the abstained ids that lever A re-samples.
  PYTHONPATH=scripts python scripts/h_dev_baseline.py OUT_DIR RUN_DIR..."""
import collections
import json
import random
import sys
from pathlib import Path

from parse_analyze import load_arms, question_rows


def folds(businesses, k=5, seed=2026):
    b = sorted(businesses)
    random.Random(seed).shuffle(b)
    return {x: i % k for i, x in enumerate(b)}


def main(out, runs):
    gold = {r["id"]: r for r in map(json.loads, Path("data/train/answers.jsonl").read_text().splitlines())}
    dev = set(json.loads(Path("docs/splits.json").read_text())["dev"])
    ss = load_arms(runs)["P-q35"]
    rows = question_rows(ss, gold)
    if {r["business_id"] for r in rows} != dev or len(rows) != sum(g["id"] in ss for g in gold.values()):
        raise ValueError("runs do not cover exactly the DEV businesses")
    fold = folds(dev)
    for r in rows:
        r["fold"] = fold[r["business_id"]]
        r["reason"] = None if r["r1"] else "r1_disagree" if r["disagree"] else "no_exec"
    c = collections.Counter(r["r1"] for r in rows)
    summary = {"n": len(rows), "correct": c[1], "wrong": c[-1], "abstain": c[0], "pa": (c[1] - c[-1]) / len(rows),
               "abstain_reasons": collections.Counter(r["reason"] for r in rows if r["reason"]), "runs": runs}
    out = Path(out)
    (out / "dev_r1_rows.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (out / "dev_r1_summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    (out / "folds.json").write_text(json.dumps(fold, indent=1, sort_keys=True) + "\n")
    (out / "ids-dev-abstain.json").write_text(json.dumps(sorted(r["id"] for r in rows if r["reason"])) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
