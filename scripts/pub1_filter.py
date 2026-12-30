"""Pub #1b single-run calibrator (docs/experiments/2026-10-29-pub1.md §2), exploratory.
Fit on DEV (S1 + B4b, pilot ids), leave-one-business-out PA; with --apply RUN, refit on all DEV rows and
write the ids of RUN to answer (p-hat > 0.5) to --out."""
import argparse
import json
from pathlib import Path

import numpy as np
from p1_score import TRAIN, cluster_bootstrap, read
from x1_analyze import fit_logreg, load_run

from datamate.score import score_one

DEV_RUNS = ["runs/p1-20261028-102027", "runs/p1-b4b-20261028-200425"]


def rows_of(run, ids):
    r = load_run(run, ids)
    return [{"run": run, "id": i, "pred": p, **s} for i, p, s in zip(ids, r["preds"], r["sig"])
            if p is not None and p["type"] != "abstain"]


def design(rows, types):
    return np.array([[*(x["pred"]["type"] == t for t in types), x["turns"], x["err"], x["trunc"]] for x in rows], float)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply")
    ap.add_argument("--out")
    a = ap.parse_args()
    ids = json.loads(Path("runs/p1/task_ids.json").read_text())
    refs = {r["id"]: r for r in read(TRAIN / "answers.jsonl")}
    biz = {q["id"]: q["business_id"] for q in read(TRAIN / "questions.jsonl")}
    dev = [x | {"business_id": biz[x["id"]], "s": score_one(x["pred"], refs[x["id"]])}
           for run in DEV_RUNS for x in rows_of(run, ids)]
    y = np.array([x["s"] == 1 for x in dev], float)
    types = sorted({x["pred"]["type"] for x in dev})
    score = np.zeros(len(dev))
    for b in sorted({x["business_id"] for x in dev}):
        tr = [i for i, x in enumerate(dev) if x["business_id"] != b]
        te = [i for i, x in enumerate(dev) if x["business_id"] == b]
        p = fit_logreg(design([dev[i] for i in tr], types), y[tr])(design([dev[i] for i in te], types))
        score[te] = [dev[i]["s"] if pi > 0.5 else 0 for i, pi in zip(te, p)]
    # every (run, question) pair is a row; pairs the run abstained on score 0
    got = {(x["run"], x["id"]): sc for x, sc in zip(dev, score)}
    allrows = [{"business_id": biz[i], "v": got.get((run, i), 0.0)} for run in DEV_RUNS for i in ids]
    pa = sum(r["v"] for r in allrows) / len(allrows)
    ci = cluster_bootstrap(allrows, lambda r: r["v"])
    res = {"label": "exploratory", "n_rows": len(allrows), "lobo_pa": pa, "lobo_pa_ci95": ci,
           "coverage": float((score != 0).sum() / len(allrows)), "submit_1b": bool(pa > 0 and ci[0] > 0),
           "types": types}
    print(json.dumps(res, indent=2))
    if a.apply:
        pub_ids = json.loads(Path(a.apply, "ids.json").read_text())
        pub = rows_of(a.apply, pub_ids)
        p = fit_logreg(design(dev, types), y)(design(pub, types))
        keep = [x["id"] for x, pi in zip(pub, p) if pi > 0.5]
        Path(a.out).write_text(json.dumps(keep))
        print(f"{len(keep)} of {len(pub)} answered public lines kept -> {a.out}")


if __name__ == "__main__":
    main()
