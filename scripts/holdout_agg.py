"""HOLDOUT aggregate-only scoring (design doc §9). Prints and writes ONLY aggregates (PA, precision, coverage,
business-cluster bootstrap CI, abstain-reason counts); never a per-question line. Optionally writes the ids where
DSL R1 abstains (ids only) and merged g3 roles, as inputs for the G2 run."""
import argparse
import collections
import json
import random
from pathlib import Path

from p1_score import read

from datamate.score import score_one

SPLIT = Path("data/train")


def boot(scores, biz, n=2000, seed=0):
    """Business-cluster bootstrap 95% CI of mean score."""
    by = collections.defaultdict(list)
    for s, b in zip(scores, biz, strict=True):
        by[b].append(s)
    bs, rng, out = list(by), random.Random(seed), []
    for _ in range(n):
        pick = [x for b in rng.choices(bs, k=len(bs)) for x in by[b]]
        out.append(sum(pick) / len(pick))
    out.sort()
    return [out[int(0.025 * n)], out[int(0.975 * n)]]


def summary(scores, biz):
    n, c, w = len(scores), scores.count(1), scores.count(-1)
    return {"n": n, "correct": c, "wrong": w, "abstain": n - c - w, "pa": (c - w) / n, "pa_ci95": boot(scores, biz),
            "precision": c / max(1, c + w), "coverage": (c + w) / n}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--samples", nargs="+", required=True)
    ap.add_argument("--ids", nargs="+", required=True)
    ap.add_argument("--answers", default="data/train/answers.jsonl")
    ap.add_argument("--out", required=True)
    ap.add_argument("--abstain-ids")
    ap.add_argument("--g3-out")
    ap.add_argument("--decide", action="store_true", help="score the submission rule c_submit.decide (S9 norm flags + guards)")
    ap.add_argument("--reexec", action="store_true", help="with --decide: re-execute specs with the current normaliser")
    ap.add_argument("--override", nargs="*", default=[], help="samples files whose ids REPLACE the --samples rows (e.g. parse-v5 re-parse)")
    ap.add_argument("--subset", action="append", default=[], help="NAME=biz,biz: also report this business subset")
    a = ap.parse_args(argv)
    ids = [i for f in a.ids for i in json.loads(Path(f).read_text())]
    gold = {g["id"]: g for g in read(a.answers) if g["id"] in set(ids)}
    by = collections.defaultdict(list)
    for f in a.samples:
        for r in read(f):
            by[r["id"]].append(r)
    over = collections.defaultdict(list)
    for f in a.override:
        for r in read(f):
            over[r["id"]].append(r)
    by.update({i: rs for i, rs in over.items() if i in by})
    if missing := [i for i in ids if i not in by]:
        raise ValueError(f"{len(missing)} ids without samples")
    import c_submit as C
    if a.decide:
        from datamate import guard as G
        qs = {q["id"]: q for q in read(SPLIT / "questions.jsonl")}
        rb = G.parse_rulebook((SPLIT / "rulebook.md").read_text(encoding="utf-8"))
        g3 = {}
        for f in a.samples + a.override:  # later runs (override) win per business
            g3.update(json.loads((Path(f).parent / "g3_roles.json").read_text()))
        norm = C.norm_flags(SPLIT, sorted({qs[i]["business_id"] for i in ids}), g3)
        if a.reexec:  # re-run every spec with the CURRENT normaliser + executor (after loader fixes)
            from datamate.norm.canon import canonical
            from datamate.parse.extract import run_spec
            from datamate.parse.period_fix import repair
            for i in ids:
                b = qs[i]["business_id"]
                for r in by[i]:
                    if r["spec"] is not None:
                        r["spec"] = repair(r["spec"], qs[i]["question"], qs[i]["as_of_date"])
                        r["status"], r["answer"], r["error"] = run_spec(r["spec"], canonical(SPLIT / "data" / b, g3.get(b)), qs[i]["as_of_date"])
    scores, biz, reasons, abst, n_a1 = [], [], collections.Counter(), [], 0
    for i in ids:
        if a.decide:
            m, why, a1, _ = C.decide(by[i], qs[i], rb, norm=norm)
            if m is None:
                reasons["decide:" + why.split(":")[0]] += 1
        else:
            m, why, a1, _ = C.r1(by[i])
        n_a1 += a1
        scores.append(score_one(m, gold[i]))
        biz.append(gold[i].get("business_id") or by[i][0]["business_id"])
        if m is None:
            abst.append(i)
            reasons["+".join(sorted({r["status"] for r in by[i]}))] += 1
    res = {"decide" if a.decide else "dsl_only_R1": summary(scores, biz), "norm_flags_n": len(norm) if a.decide else None, "abstain_reasons": dict(reasons.most_common()),
           "n_override": len(set(over) & set(ids)), "n_a1": n_a1}
    for sub in a.subset:
        name, bs = sub.split("=")
        keep = [k for k, b in enumerate(biz) if b in bs.split(",")]
        res[f"subset:{name}"] = summary([scores[k] for k in keep], [biz[k] for k in keep])
    Path(a.out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
    if a.abstain_ids:
        Path(a.abstain_ids).write_text(json.dumps(sorted(abst)))  # ids only, after A1 and guards (decide)
    if a.g3_out:
        g3 = {}
        for f in a.samples:
            g3.update(json.loads((Path(f).parent / "g3_roles.json").read_text()))
        Path(a.g3_out).write_text(json.dumps(g3, ensure_ascii=False))


if __name__ == "__main__":
    main()
