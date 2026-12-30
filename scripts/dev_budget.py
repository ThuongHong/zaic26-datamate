"""DEV error budget from an existing parse run: oracle@k + taxonomy of every non-correct question.
Usage: dev_budget.py RUN_OUT_DIR ARM IDS_OUT.json (DEV only; never run on HOLDOUT)."""
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, "scripts")
from p1_score import TRAIN, read
from parse_analyze import load_arms, majority

from datamate.score import score_one

run, arm = sys.argv[1], sys.argv[2]
gold = {r["id"]: r for r in read(TRAIN / "answers.jsonl")}
qs = {r["id"]: r for r in read(TRAIN / "questions.jsonl")}
ss_by = load_arms([Path(run)])[arm]
tax = collections.Counter(); ex = collections.defaultdict(list)
for qid, ss in ss_by.items():
    g = gold[qid]; sam = list(ss.values())
    ok = [s for s in sam if s["status"] == "ok"]
    sc = [score_one(s["answer"], g) == 1 for s in ok]
    r1 = score_one(majority(sam), g)
    if r1 == 1: k = "R1 correct"
    elif r1 == -1: k = "R1 wrong (agreeing samples wrong)"
    elif not ok: k = "abstain: no sample executed [" + ",".join(sorted({s['status'] for s in sam})) + "]"
    elif any(sc): k = "abstain: a correct sample exists (selection loss)"
    else: k = "abstain: executed samples all wrong"
    tax[k] += 1
    if k != "R1 correct": ex[k].append(qid)
n = len(ss_by)
print(f"{run} {arm} n={n} samples/q={collections.Counter(len(v) for v in ss_by.values())}")
print("oracle@k (any executed sample correct):", sum(any(score_one(s['answer'], gold[q]) == 1 for s in v.values() if s['status'] == 'ok') for q, v in ss_by.items()) / n)
for k, v in tax.most_common(): print(f"{v:4d}  {k}")
Path(sys.argv[3]).write_text(json.dumps(dict(ex), indent=1))
