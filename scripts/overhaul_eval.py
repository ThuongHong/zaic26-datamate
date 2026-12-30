"""Overhaul loop (docs/experiments/2026-11-04-overhaul.md): re-execute stored parser samples with the current normaliser + executor,
apply the submission rule. dev: scored against train gold. public: answered / abstain counts by reason; with --ref FILE also scored
against that file (diagnosis only: never committed, never an input of the pipeline, few-shot, tuning or training).
  PYTHONPATH=scripts:src python scripts/overhaul_eval.py public --out DIR [--ref FILE] [--extra RUN...]
  PYTHONPATH=scripts:src python scripts/overhaul_eval.py dev --out DIR"""
import argparse
import collections
import json
from pathlib import Path

import c_submit as C

from datamate import guard as G
from datamate.parse.run import read_jsonl
from datamate.score import score_one

PD = "docs/experiments/2026-10-31-public"
SETS = {
    "public": ("data/public_test/public_test", [f"{PD}/run-{i}" for i in (1, 2, 3)], [f"{PD}/run-v5"]),
    "dev": ("data/train", [f"runs/parse-20261030-{x}" for x in ("235329", "235346", "235404")], []),
}


def evaluate(split, runs, override, ref, extra=(), max_sample=None):
    split = Path(split)
    by = C.load_samples(runs, "P-q35")
    by.update(C.load_samples(override, "P-q35"))
    questions = read_jsonl(split / "questions.jsonl")
    for qid, rs in C.load_samples(list(extra), "P-q35").items():
        have = {r["sample"] for r in by[qid]}
        by[qid] += [r for r in rs if r["sample"] not in have]  # a re-parse run seeded with samples 1-7 repeats them
    if max_sample:
        by = {qid: [r for r in rs if r["sample"] <= max_sample] for qid, rs in by.items()}
    questions = [q for q in questions if ref is None or q["id"] in ref]
    C.reexec(by, questions, split, list(runs) + list(override))
    rulebook = G.parse_rulebook((split / "rulebook.md").read_text(encoding="utf-8"))
    norm = C.norm_flags(split, sorted({q["business_id"] for q in questions}), C.load_g3(list(runs) + list(override)))
    cov = C.coverage_flags(split, sorted({q["business_id"] for q in questions}), C.load_g3(list(runs) + list(override)))
    lines, log = C.build(questions, by, rulebook, norm=norm, cov=cov)
    rows = [{"id": q["id"], "b": q["business_id"], "s": score_one(line, ref[q["id"]]) if ref else None, "reason": lg["reason"], "line": line}
            for q, line, lg in zip(questions, lines, log, strict=True)]
    return rows


def summary(rows):
    per = collections.defaultdict(collections.Counter)
    for r in rows:
        per["ALL"][r["s"]] += 1
        per[r["b"]][r["s"]] += 1
    n = collections.Counter(r["b"] for r in rows)
    n["ALL"] = len(rows)
    return {k: {"c": v[1], "w": v[-1], "a": v[0], "pa": round((v[1] - v[-1]) / n[k], 4)} for k, v in sorted(per.items())}


def coverage(rows):
    """Public: per business, answered count and abstain reasons (no scoring)."""
    per = collections.defaultdict(collections.Counter)
    for r in rows:
        for k in ("ALL", r["b"]):
            per[k]["answered" if r["reason"] is None else r["reason"]] += 1
    return {k: dict(v) for k, v in sorted(per.items())}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("set", choices=SETS)
    ap.add_argument("--ref", help="public only: diagnostic answer file (user decision 11-06: diagnosis only)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--extra", nargs="*", default=[])
    ap.add_argument("--runs", nargs="*", help="run dirs replacing the set's stored runs")
    ap.add_argument("--override", nargs="*", help="run dirs whose ids replace the samples of --runs")
    ap.add_argument("--max-sample", type=int, help="drop rescue samples above this number")
    a = ap.parse_args(argv)
    split, runs, override = SETS[a.set]
    runs, override = a.runs or runs, a.override if a.override is not None else override
    ref = {r["id"]: r for r in read_jsonl(a.ref)} if a.ref and a.set == "public" else None
    if a.set == "dev":
        ref = {r["id"]: r for r in read_jsonl(Path(split) / "answers.jsonl")}
        dev = set(json.loads(Path("docs/splits.json").read_text())["dev"])
        qb = {q["id"]: q["business_id"] for q in read_jsonl(Path(split) / "questions.jsonl")}
        ref = {i: r for i, r in ref.items() if qb[i] in dev}
    rows = evaluate(split, runs, override, ref, a.extra, a.max_sample)
    res = {"score": summary(rows), "coverage": coverage(rows)} if ref and a.set == "public" else summary(rows) if ref else coverage(rows)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{a.set}.json").write_text(json.dumps(res, indent=1))
    (out / f"{a.set}_rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(json.dumps(res, indent=0).replace("\n", " ")[:2500])


if __name__ == "__main__":
    main()
