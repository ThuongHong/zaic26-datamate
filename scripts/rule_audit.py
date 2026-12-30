"""Evaluation only: which period_fix rules change which parsed specs, per split (overfitting audit of the repair rules).

usage: rule_audit.py RUN_DIR SPLIT_DIR [REPLAY.jsonl]
For every sample spec of RUN_DIR/samples.jsonl, repair() runs with the split's rulebook and a trace; per rule it reports the
samples and distinct questions / businesses it changed, and (with a replay) how many of those questions end correct (+1),
abstained (0) or wrong (-1). A rule that changes one question of one business is fitted to that question, not a general rule.
"""
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from datamate.parse.period_fix import repair  # noqa: E402


def main():
    run, split = Path(sys.argv[1]), Path(sys.argv[2])
    rb = (split / "rulebook.md").read_text(encoding="utf-8")
    qs = {q["id"]: q for q in map(json.loads, (split / "questions.jsonl").open(encoding="utf-8"))}
    score = {}
    if len(sys.argv) > 3:
        score = {r["id"]: r["score"] for r in map(json.loads, open(sys.argv[3], encoding="utf-8"))}
    samples = collections.Counter()
    qids = collections.defaultdict(set)
    for line in (run / "samples.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        if not isinstance(r.get("spec"), dict):
            continue
        q = qs[r["id"]]
        trace = []
        repair(r["spec"], q["question"], q["as_of_date"], rulebook=rb, trace=trace)
        for rule in set(trace):
            samples[rule] += 1
            qids[rule].add(r["id"])
    print(f"{'rule':>5} {'samples':>8} {'questions':>9} {'biz':>4}  end score of those questions (+1/0/-1)")
    for rule in sorted(samples, key=lambda x: (x.lstrip("-").rstrip("abc").zfill(3), x)):
        ids = qids[rule]
        biz = {qs[i]["business_id"] for i in ids}
        sc = collections.Counter(score.get(i) for i in ids)
        print(f"{rule:>5} {samples[rule]:>8} {len(ids):>9} {len(biz):>4}  {sc[1]}/{sc[0]}/{sc[-1]}")


if __name__ == "__main__":
    main()
