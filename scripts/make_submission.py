"""Full-split submission from a run on a subset: the run's lines where present, abstain for every other
question of the split (same order as questions.jsonl). Optional --answer-ids keeps only those answers."""
import argparse
import json
from pathlib import Path


def build(questions, run_lines, keep=None):
    by_id = {r["id"]: r for r in run_lines}
    out = []
    for q in questions:
        r = by_id.get(q["id"])
        out.append(r if r is not None and (keep is None or q["id"] in keep) else {"id": q["id"], "type": "abstain"})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir")
    ap.add_argument("--split", default="data/public_test/public_test")
    ap.add_argument("--out", required=True)
    ap.add_argument("--answer-ids", help="JSON list: answer only these ids (others abstain)")
    a = ap.parse_args()
    rd = lambda p: [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]
    qs = rd(Path(a.split) / "questions.jsonl")
    lines = rd(Path(a.run_dir) / "out" / "submission.jsonl")
    unknown = {r["id"] for r in lines} - {q["id"] for q in qs}
    if unknown:
        raise SystemExit(f"run has ids outside the split: {sorted(unknown)[:5]}")
    keep = set(json.loads(Path(a.answer_ids).read_text())) if a.answer_ids else None
    sub = build(qs, lines, keep)
    Path(a.out).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sub), encoding="utf-8")
    n_ans = sum(r["type"] != "abstain" for r in sub)
    print(f"{len(sub)} lines, {n_ans} answered, {len(lines)} from the run -> {a.out}")


if __name__ == "__main__":
    main()
