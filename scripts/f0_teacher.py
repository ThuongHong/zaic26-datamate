"""F0 block T (docs/experiments/2026-11-01-f0-smoke.md §2): teacher bake-off on DEV, CPU only, gold used for scoring only.

Per arm: pass@3 (questions with >= 1 gold-correct sample), correct samples per question, per-sample precision,
R1 (>= 2 of 3 agree) correct/wrong/abstain, PA and precision, GPU s/question. Paired: exact McNemar on pass@3 and
a bootstrap 95 % CI of the pass@3 difference (other - base) over questions."""
import argparse
import collections
import json
import random
from pathlib import Path

from p1_score import read
from r3_compare import mcnemar_exact

from datamate.fallback import a2
from datamate.score import score_one

ROOT = Path(__file__).resolve().parents[1]


def arm_stats(rows, gold, ids):
    by_q = collections.defaultdict(list)
    for r in rows:
        by_q[r["id"]].append(r)
    if missing := [i for i in ids if len(by_q.get(i, [])) != 3]:
        raise ValueError(f"{len(missing)} questions without 3 samples, e.g. {missing[:3]}")
    ok = {i: [r["status"] == "ok" and score_one(r["answer"], gold[i]) == 1 for r in by_q[i]] for i in ids}
    executed = sum(r["status"] == "ok" for i in ids for r in by_q[i])
    r1 = collections.Counter()
    for i in ids:
        ans = a2([r for r in by_q[i] if r["status"] == "ok"])
        r1["abstain" if ans is None else "correct" if score_one(ans, gold[i]) == 1 else "wrong"] += 1
    n = len(ids)
    return {"n": n, "pass3": sum(any(v) for v in ok.values()), "correct_samples": sum(map(sum, ok.values())),
            "executed_samples": executed, "sample_precision": sum(map(sum, ok.values())) / max(1, executed),
            "r1": dict(r1), "r1_pa": (r1["correct"] - r1["wrong"]) / n,
            "r1_precision": r1["correct"] / max(1, r1["correct"] + r1["wrong"]),
            "s_per_question": sum(r["elapsed"] for i in ids for r in by_q[i]) / n,
            "model": by_q[ids[0]][0]["model"], "prompt_version": by_q[ids[0]][0]["prompt_version"]}, {i: any(v) for i, v in ok.items()}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", required=True, help="samples.jsonl of T0")
    ap.add_argument("--other", required=True, help="samples.jsonl of T1")
    ap.add_argument("--ids", default="docs/experiments/2026-10-30-full-pipeline/u2/ids-dev-v3-1.json")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    ids = json.loads((ROOT / a.ids).read_text())
    gold = {g["id"]: g for g in read(ROOT / "data/train/answers.jsonl")}
    sb, pb = arm_stats(read(a.base), gold, ids)
    so, po = arm_stats(read(a.other), gold, ids)
    b, c = sum(pb[i] and not po[i] for i in ids), sum(po[i] and not pb[i] for i in ids)
    rng = random.Random(0)
    diffs = sorted(sum(po[i] - pb[i] for i in s) / len(ids) for s in ([rng.choice(ids) for _ in ids] for _ in range(10000)))
    res = {"base": sb, "other": so, "pass3_diff": (so["pass3"] - sb["pass3"]) / len(ids),
           "pass3_diff_ci95": [diffs[249], diffs[9749]], "mcnemar": {"base_only": b, "other_only": c, "p": mcnemar_exact(b, c)}}
    Path(a.out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
