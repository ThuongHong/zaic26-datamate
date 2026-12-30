"""U2 evaluation (docs/experiments/2026-10-30-full-pipeline.md §7.6), CPU only, gold used for scoring only.

Inputs: g2-v2 samples.jsonl (code path b), the DSL samples.jsonl (path a, one arm), train answers.jsonl, ids.json.
Reports path (b) alone R1, DSL-only R1, the combined selections S-a / S-b and exact McNemar of each vs DSL-only.
  DSL R1 answer kept unless code R1 (>= 2 of 3 executed agree) gives a different answer -> abstain.
  DSL abstains -> S-a: code R1 answer; S-b: code answer only if all 3 samples executed and agree."""
import argparse
import collections
import json
from pathlib import Path

from p1_score import read
from parse_analyze import majority, question_rows, rule_summary
from r3_compare import mcnemar_exact

from datamate.fallback import a2, a3
from datamate.parse.run import agree
from datamate.sandbox import validate_answer
from datamate.score import score_one


def select(dsl_rows, code_rows):
    """-> {"S-a": answer or None, "S-b": answer or None} for one question."""
    dsl, c2, c3 = majority(dsl_rows), a2(code_rows), a3(code_rows)
    if dsl is not None:
        kept = None if c2 is not None and not agree(c2, dsl) else dsl
        return {"S-a": kept, "S-b": kept}
    return {"S-a": c2, "S-b": c3}


def by_question(rows, arm=None):
    out = collections.defaultdict(dict)
    for r in rows:
        if arm is None or r.get("arm") == arm:
            out[r["id"]][r["sample"]] = r
    return out


def mcnemar(base, other, key):
    """Exact paired test on {id: score}: `key(score)` is the event (correct, or wrong)."""
    b = sum(key(base[i]) and not key(other[i]) for i in base)
    c = sum(key(other[i]) and not key(base[i]) for i in base)
    return {"n": len(base), "base_only": b, "other_only": c, "p": mcnemar_exact(b, c)}


def repair_counts(code):
    attempts = [a for ss in code.values() for r in ss.values() for a in r["attempts"]]
    by_n = collections.Counter()
    for ss in code.values():
        for r in ss.values():
            by_n[f"{r['n_attempts']}:{r['status']}"] += 1
    return {"rows_by_n_attempts_and_final_status": dict(sorted(by_n.items())),
            "attempt_error_classes": dict(collections.Counter(a["error_class"] for a in attempts if a["error_class"])),
            "attempt_status": dict(collections.Counter(a["status"] for a in attempts)),
            "recovered_after_retry": sum(r["status"] == "ok" and r["n_attempts"] > 1 for ss in code.values() for r in ss.values())}


def evaluate(code_rows, dsl_rows, gold, ids, arm):
    n_bad = 0
    for r in code_rows:  # rows written before validate_answer checked table rows: re-validate, count, never score them
        if r["status"] == "ok" and validate_answer(r["answer"]) is not None:
            r["status"], n_bad = "bad_answer", n_bad + 1
    code, dsl = by_question(code_rows), by_question(dsl_rows, arm)
    for name, d in (("g2-v2", code), ("dsl", dsl)):
        if missing := [i for i in ids if i not in d]:
            raise ValueError(f"{len(missing)} ids without {name} samples, e.g. {missing[:3]}")
    code, dsl = {i: code[i] for i in ids}, {i: dsl[i] for i in ids}
    for i in ids:
        if len(code[i]) != 3 or not 2 <= len(dsl[i]) <= 3:  # DSL sampling is adaptive: stops at 2 when they agree
            raise ValueError(f"{i}: expected 3 code / 2-3 DSL samples, got code {len(code[i])} / dsl {len(dsl[i])}")
    qb, qa = question_rows(code, gold), question_rows(dsl, gold)
    comb = [{"id": a["id"], "business_id": a["business_id"],
             **{f"{k}": score_one(v, gold[a["id"]]) for k, v in select(list(dsl[a["id"]].values()), list(code[a["id"]].values())).items()}}
            for a in qa]
    score = {"DSL-only": {r["id"]: r["r1"] for r in qa}, "S-a": {r["id"]: r["S-a"] for r in comb}, "S-b": {r["id"]: r["S-b"] for r in comb}}
    res = {"n": len(ids), "path_b_R1": rule_summary(qb, "r1"), "dsl_only_R1": rule_summary(qa, "r1"),
           "S-a": rule_summary(comb, "S-a"), "S-b": rule_summary(comb, "S-b"),
           "path_b_R1_a3": None, "mcnemar_vs_dsl_only": {}, "repair": repair_counts(code), "revalidated_bad_answer": n_bad}
    res["path_b_R1_a3"] = rule_summary([{"business_id": r["business_id"], "s": score_one(a3(list(code[r["id"]].values())), gold[r["id"]])} for r in qb], "s")
    for s in ("S-a", "S-b"):
        res["mcnemar_vs_dsl_only"][s] = {"correct": mcnemar(score["DSL-only"], score[s], lambda x: x == 1),
                                         "wrong": mcnemar(score["DSL-only"], score[s], lambda x: x == -1)}
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--g2v2", nargs="+", required=True, help="samples.jsonl of the g2-v2 run(s)")
    ap.add_argument("--dsl", nargs="+", required=True, help="samples.jsonl of the DSL parse run(s)")
    ap.add_argument("--arm", default="P-q35")
    ap.add_argument("--answers", required=True)
    ap.add_argument("--ids", required=True)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    ids = json.loads(Path(a.ids).read_text(encoding="utf-8"))
    gold = {g["id"]: g for g in read(a.answers) if g["id"] in set(ids)}
    if missing := [i for i in ids if i not in gold]:
        raise ValueError(f"{len(missing)} ids without gold")
    res = evaluate([r for f in a.g2v2 for r in read(f)], [r for f in a.dsl for r in read(f)], gold, ids, a.arm)
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
