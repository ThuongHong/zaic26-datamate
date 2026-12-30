"""Branch H lever A scorer (docs/experiments/2026-11-01-harness-h.md §2). Only R1 abstains can change; gold is used for scoring only.
  PYTHONPATH=scripts python scripts/h_levers.py --rows dev_r1_rows.jsonl --base RUN/out... [--a1 DIR] [--g2 samples.jsonl] --out FILE
A1 needs --a1 (DSL samples 4-7), A2/A3 need --g2, A4 needs both; variants whose input is not given are not scored."""
import argparse
import collections
import json
from pathlib import Path

from p1_score import cluster_bootstrap, read
from parse_analyze import load_arms

from datamate.fallback import _clusters, a2, a3
from datamate.fallback import a1 as a1_answer
from datamate.parse.run import agree
from datamate.score import score_one

ORDER = ["A1", "A2", "A3", "A4"]


def a4_answer(a1, g2):
    """A1's answer only if some G2 cluster of size >= 2 agrees with it."""
    return a1 if a1 is not None and any(len(c) >= 2 and agree(a1, c[0]["answer"]) for c in _clusters(g2)) else None


def need(by_id, qid, n, what):
    if len(by_id.get(qid, [])) != n:
        raise ValueError(f"{what}: {qid} has {len(by_id.get(qid, []))} rows, expected {n}")
    return by_id[qid]


def predictions(abstained, base, extra=None, g2=None):
    """{variant: {id: answer or None}} for the abstained ids. base/extra: id -> sample -> row; g2: id -> [rows]."""
    out = {v: {} for v in ORDER if (v in ("A2", "A3") and g2) or (v == "A1" and extra) or (v == "A4" and extra and g2)}
    extra = None if extra is None else {i: list(s.values()) for i, s in extra.items()}
    for qid in abstained:
        if extra is not None:
            ex = need(extra, qid, 4, "A1 extra samples")
            if {r["sample"] for r in ex} != {4, 5, 6, 7}:
                raise ValueError(f"A1 extra samples of {qid} are not 4..7")
            a1 = a1_answer(list(base[qid].values()) + ex)
            out["A1"][qid] = a1
        if g2 is not None:
            rows = need(g2, qid, 3, "G2 samples")
            ok = [r for r in rows if r["status"] == "ok"]
            out["A2"][qid], out["A3"][qid] = a2(ok), a3(rows) if len(ok) == 3 else None
            if extra is not None:
                out["A4"][qid] = a4_answer(a1, ok)
    return out


def summarise(rows, sc, reasons=("no_exec", "r1_disagree")):
    """rows: baseline rows; sc: id -> recovered score (+1/-1/0). dPA over all rows."""
    def part(rs):
        c, w = sum(sc[r["id"]] == 1 for r in rs), sum(sc[r["id"]] == -1 for r in rs)
        return {"recovered_correct": c, "recovered_wrong": w, "precision": c / (c + w) if c + w else None,
                "dpa": (c - w) / len(rows)}
    return {**part([r for r in rows if r["reason"]]), "by_reason": {x: part([r for r in rows if r["reason"] == x]) for x in reasons},
            "by_fold": {f: sum(sc[r["id"]] for r in rows if r["fold"] == f) / sum(r["fold"] == f for r in rows)
                        for f in sorted({r["fold"] for r in rows})}}


def analyse(rows, scores, n_boot=10000):
    """scores: {variant: {abstained id: +1/-1/0}}. Nested grouped CV over the folds in rows."""
    full = {v: {r["id"]: s.get(r["id"], 0) for r in rows} for v, s in scores.items()}  # answered rows: delta 0
    variants, folds = list(full), sorted({r["fold"] for r in rows})
    tot = lambda v, rs: sum(full[v][r["id"]] for r in rs)
    pick = lambda rs: max(variants, key=lambda v: tot(v, rs))  # ties -> first in order
    chosen = {f: pick([r for r in rows if r["fold"] != f]) for f in folds}
    held = {r["id"]: full[chosen[r["fold"]]][r["id"]] for r in rows}
    return {"n": len(rows), "variants": {v: {**summarise(rows, full[v]), "dpa_ci95": cluster_bootstrap(rows, lambda r, v=v: full[v][r["id"]], n_boot)}
                                         for v in variants},
            "nested_cv": {"chosen_per_fold": chosen, "dpa": sum(held.values()) / len(rows),
                          "dpa_ci95": cluster_bootstrap(rows, lambda r: held[r["id"]], n_boot),
                          "recovered_correct": sum(x == 1 for x in held.values()), "recovered_wrong": sum(x == -1 for x in held.values())},
            "chosen_all_folds": pick(rows)}


def group(rows):
    g = collections.defaultdict(list)
    for r in rows:
        g[r["id"]].append(r)
    return g


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rows", required=True)
    ap.add_argument("--base", nargs="+", required=True, help="DSL run dirs holding samples.jsonl (samples 1-3)")
    ap.add_argument("--a1", help="dir holding samples.jsonl with the A1 extra samples 4-7")
    ap.add_argument("--g2", help="samples.jsonl of datamate.fallback2")
    ap.add_argument("--answers", default="data/train/answers.jsonl")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = read(a.rows)
    gold = {g["id"]: g for g in read(a.answers)}
    abstained = [r["id"] for r in rows if r["reason"]]
    base = load_arms(a.base)["P-q35"]
    extra = load_arms([a.a1])["P-q35"] if a.a1 else None
    g2 = group(read(a.g2)) if a.g2 else None
    if not (extra or g2):
        raise SystemExit("give --a1 and/or --g2")
    pred = predictions(abstained, base, extra, g2)
    scores = {v: {i: score_one(p, gold[i]) for i, p in d.items()} for v, d in pred.items()}
    res = {"inputs": {"rows": a.rows, "base": a.base, "a1": a.a1, "g2": a.g2}, **analyse(rows, scores)}
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({v: {k: s[k] for k in ("recovered_correct", "recovered_wrong", "precision", "dpa")} for v, s in res["variants"].items()}
                     | {"nested_dpa": res["nested_cv"]["dpa"], "chosen": res["chosen_all_folds"]}))


if __name__ == "__main__":
    main()
