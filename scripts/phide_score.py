"""P-hide scorer (docs/experiments/2026-11-03-hide-proxy.md §1-3): the submission rule (c_submit.build: R1 + A1 + guards, no reexec)
on parse runs over DEV questions, against train gold. Writes aggregates + per-question outcomes (DEV only, never HOLDOUT).
  PYTHONPATH=scripts:src python scripts/phide_score.py RUN_DIR... --ids IDS --out FILE [--hide HIDE] [--arm P-q35]"""
import argparse
import collections
import json
from pathlib import Path

import c_submit as C
from p1_score import cluster_bootstrap

from datamate import guard as G
from datamate.parse.run import read_jsonl
from datamate.score import score_one

SPLIT = Path("data/train")
CORE = {"revenue", "order_count"}  # exploratory split of §3 B1


def outcomes(runs, ids, arm="P-q35"):
    """-> (per-question rows {id, business_id, outcome: 1|-1|0, reason, a1}, sample status counts)."""
    qs = {q["id"]: q for q in read_jsonl(SPLIT / "questions.jsonl")}
    gold = {r["id"]: r for r in read_jsonl(SPLIT / "answers.jsonl")}
    questions = [qs[i] for i in ids]
    by = C.load_samples(runs, arm)
    if missing := [i for i in ids if i not in by]:
        raise SystemExit(f"{len(missing)} ids have no samples, e.g. {missing[:3]}")
    rulebook = G.parse_rulebook((SPLIT / "rulebook.md").read_text(encoding="utf-8"))
    norm = C.norm_flags(SPLIT, sorted({q["business_id"] for q in questions}), C.load_g3(runs))
    lines, log = C.build(questions, by, rulebook, norm=norm)
    rows = [{"id": q["id"], "business_id": q["business_id"], "outcome": score_one(line, gold[q["id"]]), "reason": lg["reason"], "a1": lg.get("a1", False)}
            for q, line, lg in zip(questions, lines, log, strict=True)]
    return rows, collections.Counter(r["status"] for i in ids for r in by[i])


def summary(rows):
    n = len(rows)
    c = collections.Counter(r["outcome"] for r in rows)
    return {"n": n, "correct": c[1], "wrong": c[-1], "abstain": c[0], "pa": (c[1] - c[-1]) / n, "w": c[-1] / n,
            "w_ci": cluster_bootstrap(rows, lambda r: r["outcome"] == -1), "precision": c[1] / max(1, c[1] + c[-1]),
            "wrong_via_a1": sum(r["outcome"] == -1 and r["a1"] for r in rows),
            "abstain_reasons": dict(collections.Counter((r["reason"] or "").split(":")[0] for r in rows if r["outcome"] == 0))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--ids", required=True)
    ap.add_argument("--hide", help="hide set, for the core/other split")
    ap.add_argument("--arm", default="P-q35")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    ids = json.loads(Path(a.ids).read_text())
    rows, status = outcomes(a.runs, ids, a.arm)
    res = {"all": summary(rows), "sample_status": dict(status)}
    if a.hide:
        hide = json.loads(Path(a.hide).read_text())
        for name, keep in (("core", lambda i: bool(set(hide[i]) & CORE)), ("other", lambda i: not set(hide[i]) & CORE)):
            if sub := [r for r in rows if keep(r["id"])]:
                res[name] = summary(sub)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1))
    Path(str(out).replace(".json", "_rows.jsonl")).write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(json.dumps(res["all"]))


if __name__ == "__main__":
    main()
