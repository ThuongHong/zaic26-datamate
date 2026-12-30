"""Parser probe analysis (docs/experiments/2026-10-29-parser-probe.md §3-4). Usage: parse_analyze.py RUN_DIR... [--split dev|holdout]
Per arm: R0 (sample 1 executes -> answer) and R1 (>= 2 executed samples agree -> majority answer, else abstain), PA, coverage,
precision, forced accuracy (sample 1), per gold type, statuses, tokens, s/question, business-cluster bootstrap CI, exact McNemar
of sample-1 correctness P-main vs the other arms. --split holdout prints aggregates only. --pool-match: M1 spec diagnostic."""
import argparse
import collections
import json
from pathlib import Path

from p1_score import TRAIN, cluster_bootstrap, read
from r3_compare import mcnemar_exact

from datamate.parse.run import agree
from datamate.score import score_one

POOL_FILES = ["tests/fixtures/exec_dev_specs.jsonl", "docs/experiments/2026-10-29-c-oracle/specs.jsonl"]


def load_arms(run_dirs):
    arms = collections.defaultdict(lambda: collections.defaultdict(dict))  # arm -> id -> sample -> row
    for d in run_dirs:
        for r in read(Path(d) / "samples.jsonl"):
            if r["sample"] in arms[r["arm"]][r["id"]]:
                raise ValueError(f"duplicate row {r['arm']} {r['id']} {r['sample']}")
            arms[r["arm"]][r["id"]][r["sample"]] = r
    return arms


def majority(samples):
    ok = [s["answer"] for s in samples if s["status"] == "ok"]
    for i, a in enumerate(ok):
        if sum(agree(a, b) for j, b in enumerate(ok) if j != i) >= 1:
            return a
    return None


def question_rows(samples_by_id, gold):
    out = []
    for qid, ss in sorted(samples_by_id.items()):
        s1 = ss[1]
        g = gold[qid]
        pred1 = s1["answer"] if s1["status"] == "ok" else None
        pred_r1 = majority(list(ss.values()))
        ok = sum(s["status"] == "ok" for s in ss.values())
        out.append({"id": qid, "business_id": s1["business_id"], "gold_type": g["type"],
                    "r0": score_one(pred1, g), "r1": score_one(pred_r1, g),
                    "forced": int(pred1 is not None and score_one(pred1, g) == 1),
                    "n_samples": len(ss), "disagree": ok >= 2 and pred_r1 is None, "n_gen": sum(s["n_gen_tokens"] for s in ss.values()),
                    "sec": sum(s["elapsed"] for s in ss.values()), "statuses": [s["status"] for s in ss.values()]})
    return out


def rule_summary(rows, key):
    sc = [r[key] for r in rows]
    n, ans, ok = len(sc), sum(x != 0 for x in sc), sc.count(1)
    return {"n": n, "pa": sum(sc) / n, "pa_ci95": cluster_bootstrap(rows, lambda r: r[key]), "coverage": ans / n,
            "precision": ok / ans if ans else None, "correct": ok, "wrong": sc.count(-1), "abstain": sc.count(0)}


def summarize(rows):
    n = len(rows)
    by_type = {}
    for t in sorted({r["gold_type"] for r in rows}):
        g = [r for r in rows if r["gold_type"] == t]
        by_type[t] = {"n": len(g), **{k: {"correct": sum(r[k] == 1 for r in g), "wrong": sum(r[k] == -1 for r in g)} for k in ("r0", "r1")}}
    return {"n": n, "n_businesses": len({r["business_id"] for r in rows}), "R0": rule_summary(rows, "r0"),
            "R1": rule_summary(rows, "r1") if any(r["n_samples"] >= 2 for r in rows) else None,  # R1 needs >= 2 samples
            "forced_accuracy": sum(r["forced"] for r in rows) / n,
            "forced_accuracy_ci95": cluster_bootstrap(rows, lambda r: r["forced"]),
            "status": dict(collections.Counter(s for r in rows for s in r["statuses"])),
            "r1_disagreement": sum(r["disagree"] for r in rows), "by_gold_type": by_type,
            "gen_tokens_per_question": sum(r["n_gen"] for r in rows) / n, "sec_per_question": sum(r["sec"] for r in rows) / n}


def pool_match(arms):
    gold = {r["id"]: r["spec"] for f in POOL_FILES for r in read(f)}
    res = {}
    for name, by_id in arms.items():
        s1 = [ss[1] for ss in by_id.values()]
        exact = sum(s["spec"] is not None and json.dumps(s["spec"], sort_keys=True) == json.dumps(gold[s["id"]], sort_keys=True)
                    for s in s1)
        res[name] = {"n": len(s1), "valid_json": sum(s["status"] != "invalid_json" for s in s1) / len(s1),
                     "exact_spec_match": exact / len(s1), "status": dict(collections.Counter(s["status"] for s in s1)),
                     "sec_per_gen": sum(s["elapsed"] for s in s1) / len(s1)}
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dirs", nargs="+")
    ap.add_argument("--split", choices=["dev", "holdout"], default="dev")
    ap.add_argument("--answers", default=str(TRAIN / "answers.jsonl"))
    ap.add_argument("--splits-file", default="docs/splits.json")
    ap.add_argument("--base", default="P-main", help="arm the others are compared with (McNemar)")
    ap.add_argument("--pool-match", action="store_true")
    ap.add_argument("--rows", action="store_true", help="dev only: add per-question rows")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    arms = load_arms(a.run_dirs)
    if a.pool_match:
        res = pool_match(arms)
    else:
        if a.rows and a.split == "holdout":
            raise SystemExit("--rows is not allowed with --split holdout")
        biz = set(json.loads(Path(a.splits_file).read_text())[a.split])
        ids = {i for by_id in arms.values() for i in by_id}
        gold = {g["id"]: g for g in read(a.answers) if g["id"] in ids}
        if missing := ids - gold.keys():
            raise ValueError(f"{len(missing)} ids without gold")
        qrows = {name: question_rows(by_id, gold) for name, by_id in arms.items()}
        if outside := {r["business_id"] for rs in qrows.values() for r in rs} - biz:
            raise ValueError(f"businesses outside the {a.split} split: {sorted(outside)[:3]}")
        res = {"split": a.split, "arms": {name: summarize(rs) for name, rs in qrows.items()}, "mcnemar_sample1": {}}
        if a.base in qrows:
            base = {r["id"]: r["forced"] for r in qrows[a.base]}
            for name, rs in qrows.items():
                if name == a.base:
                    continue
                o = {r["id"]: r["forced"] for r in rs}
                if o.keys() != base.keys():
                    raise ValueError(f"{name} and {a.base} cover different questions")
                b, c = sum(base[i] and not o[i] for i in base), sum(o[i] and not base[i] for i in base)
                res["mcnemar_sample1"][f"{a.base} vs {name}"] = {"n": len(base), "base_only": b, "other_only": c,
                                                                  "p": mcnemar_exact(b, c)}
        if a.rows:
            res["rows"] = qrows
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
