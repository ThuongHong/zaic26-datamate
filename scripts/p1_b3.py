"""P1 B3/X3 analysis of runs/<dir>: failure buckets, accuracy/PA if max_turns were lower, time and
tokens per question, and cards of up to 40 wrong answers for manual tags -> <dir>/b3.json, b3_cards.md."""
import argparse
import collections
import json
import random
from pathlib import Path

from p1_score import TRAIN, mean, read

from datamate.score import score_one

TAGS = "loader | column | value | rule | period | unit | ranking | answer format | other"


def bucket(log, pred, ref, score):
    if score == 1:
        return "correct"
    if log["status"] in ("overflow", "max_turns"):
        return log["status"]
    if pred is None or pred["type"] == "abstain":
        return "abstain_other"
    if ref["type"] == "unanswerable":
        return "answered_unanswerable"
    if pred["type"] == "unanswerable":
        return "false_unanswerable"
    return "wrong_type" if pred["type"] != ref["type"] else "wrong_value"


def turn_curve(rows, max_turns):
    """Accuracy and PA if answers set after turn T were abstentions instead (T = 1..max_turns)."""
    out = {}
    for T in range(1, max_turns + 1):
        sc = [r["score"] if r["answer_turn"] is not None and r["answer_turn"] < T else 0 for r in rows]
        out[T] = {"accuracy": mean(s == 1 for s in sc), "pa": mean(sc)}
    return out


def card(r, q, ref, pred, log):
    code_turns = [t for t in log["turns"] if t.get("code")][-2:]  # the last turn often only copies a literal
    body = [line for t in code_turns for line in (
        f"turn {t['turn']} ({t.get('exec_status')}):", "```python", t["code"][:1500], "```",
        "stdout: " + ((t.get("stdout") or "") + (t.get("stderr") or ""))[:600].replace("\n", " ⏎ "))]
    return "\n".join([
        f"### {r['id']} · {q['business_id']} · {ref['type']} · {r['bucket']} · turns {len(log['turns'])}",
        f"Q: {q['question']}  (as_of {q['as_of_date']})",
        f"gold: {json.dumps(ref.get('answer'), ensure_ascii=False)[:300]}",
        f"pred: {json.dumps(pred, ensure_ascii=False)[:300]}",
        *body, f"tags: ({TAGS})", ""])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir")
    ap.add_argument("--n-cards", type=int, default=40)
    a = ap.parse_args()
    run = Path(a.run_dir)
    ids_file = run / "ids.json" if (run / "ids.json").exists() else Path("runs/p1/task_ids.json")
    ids = json.loads(ids_file.read_text())
    cfg = json.loads((run / "out" / "run_meta.json").read_text())["config"]
    refs = {r["id"]: r for r in read(TRAIN / "answers.jsonl")}
    qs = {q["id"]: q for q in read(TRAIN / "questions.jsonl")}
    subs = {r["id"]: r for r in read(run / "out" / "submission.jsonl")}
    logs = {i: json.loads((run / "out" / "logs" / f"{i}.json").read_text()) for i in ids}
    rows = []
    for i in ids:
        lg, pred, ref = logs[i], subs.get(i), refs[i]
        sc = score_one(pred, ref)
        rows.append({"id": i, "business_id": qs[i]["business_id"], "type": ref["type"], "score": sc,
                     "bucket": bucket(lg, pred, ref, sc),
                     "answer_turn": len(lg["turns"]) - 1 if lg["status"] == "answered" else None,
                     "truncated": any(t.get("finish_reason") == "length" for t in lg["turns"]),
                     "elapsed": lg["elapsed"], "gen": sum(t.get("n_gen_tokens") or 0 for t in lg["turns"]),
                     "prompt": sum(t.get("n_prompt_tokens") or 0 for t in lg["turns"]), "turns": len(lg["turns"])})
    buckets = collections.Counter(r["bucket"] for r in rows)
    s = {"n": len(rows), "buckets": dict(buckets.most_common()),
         "buckets_by_type": {t: dict(collections.Counter(r["bucket"] for r in rows if r["type"] == t))
                             for t in sorted({r["type"] for r in rows})},
         "truncated_share": mean(r["truncated"] for r in rows),
         "answer_turn_correct": dict(sorted(collections.Counter(r["answer_turn"] for r in rows if r["score"] == 1).items())),
         "answer_turn_wrong": dict(sorted(collections.Counter(r["answer_turn"] for r in rows if r["score"] == -1).items())),
         "turn_curve": turn_curve(rows, cfg["max_turns"]),
         "wall_s_max_elapsed": max(r["elapsed"] for r in rows),
         "per_question": {"gen_tokens": mean(r["gen"] for r in rows), "prompt_tokens": mean(r["prompt"] for r in rows),
                          "turns": mean(r["turns"] for r in rows)}}
    (run / "b3.json").write_text(json.dumps(s, ensure_ascii=False, indent=2))
    print(json.dumps(s, ensure_ascii=False, indent=2))
    wrong = [r for r in rows if r["score"] == -1]
    by_biz = collections.defaultdict(list)
    for r in random.Random(2026).sample(wrong, len(wrong)):
        by_biz[r["business_id"]].append(r)
    picked = []
    while len(picked) < min(a.n_cards, len(wrong)):  # round-robin over businesses
        for b in sorted(by_biz):
            if by_biz[b] and len(picked) < a.n_cards:
                picked.append(by_biz[b].pop())
    (run / "b3_cards.md").write_text(
        f"# B3 cards: {len(picked)} of {len(wrong)} wrong answers (seed 2026, round-robin by business)\n\n"
        + "\n".join(card(r, qs[r["id"]], refs[r["id"]], subs.get(r["id"]), logs[r["id"]]) for r in picked),
        encoding="utf-8")


if __name__ == "__main__":
    main()
