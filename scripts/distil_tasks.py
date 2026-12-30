"""F1 stage 2 task builder (docs/experiments/2026-11-02-distil.md §2): R1-correct DEV questions whose agreeing DSL spec cites measures;
the helpers for those measures are hidden in the G2 task. Train = folds 0-3, eval = fold 4 (disjoint businesses).
  PYTHONPATH=scripts python scripts/distil_tasks.py [--n 300] [--n-eval 120]"""
import argparse
import collections
import json
import random
from pathlib import Path

from h_guard_sim import agreeing_spec
from p1_score import read
from parse_analyze import load_arms

from datamate.exec.spec import measures

H = Path("docs/experiments/2026-11-01-harness-h")
OUT = Path("docs/experiments/2026-11-02-distil")


def eligible(rows, specs, folds):
    """-> [(id, fold, hide-set, first measure)] for r1 == 1 rows in `folds` whose agreeing spec cites >= 1 measure."""
    out = []
    for r in rows:
        ms = measures(specs[r["id"]]) if r["r1"] == 1 and r["fold"] in folds and specs.get(r["id"]) else []
        if ms:
            out.append((r["id"], r["fold"], sorted(set(ms)), ms[0]))
    return out


def stratified(items, n, seed=0):
    """Group by first measure, shuffle in group (items sorted by id first), round-robin over sorted groups, up to n."""
    groups = collections.defaultdict(list)
    for it in sorted(items):
        groups[it[3]].append(it)
    rng = random.Random(seed)
    for g in sorted(groups):
        rng.shuffle(groups[g])
    out = []
    while len(out) < n and any(groups.values()):
        for g in sorted(groups):
            if groups[g] and len(out) < n:
                out.append(groups[g].pop())
    return out


def build(rows, specs, n=300, n_eval=120):
    tr = stratified(eligible(rows, specs, {0, 1, 2, 3}), n)
    ev = stratified(eligible(rows, specs, {4}), n_eval)
    biz = {r["id"]: r["business_id"] for r in rows}
    if {biz[t[0]] for t in tr} & {biz[t[0]] for t in ev}:
        raise ValueError("train and eval share a business")
    return tr, ev


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rows", default=str(H / "dev_r1_rows.jsonl"))
    ap.add_argument("--base", nargs="+", default=[f"runs/parse-20261030-{t}/out" for t in ("173032", "235329", "235346")])
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--n-eval", type=int, default=120)
    a = ap.parse_args(argv)
    rows = read(a.rows)
    samples = load_arms(a.base)["P-q35"]
    specs = {r["id"]: agreeing_spec(list(samples[r["id"]].values())) for r in rows if r["r1"] == 1}
    tr, ev = build(rows, specs, a.n, a.n_eval)
    out = Path(a.out)
    dump = lambda name, x: (out / name).write_text(json.dumps(x, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    ids = [t[0] for t in tr]
    for k, s in zip("abc", (ids[0::3], ids[1::3], ids[2::3]), strict=True):
        dump(f"ids-s2-{k}.json", s)
    dump("hide-s2.json", {t[0]: t[2] for t in tr})
    dump("ids-eval-hidden.json", [t[0] for t in ev])
    dump("hide-eval.json", {t[0]: t[2] for t in ev})
    cnt = lambda ts: {"n": len(ts), "first_measure": dict(sorted(collections.Counter(t[3] for t in ts).items())),
                      "hidden_measure": dict(sorted(collections.Counter(m for t in ts for m in t[2]).items())),
                      "fold": dict(sorted(collections.Counter(t[1] for t in ts).items()))}
    dump("s2_tasks.json", {"train": cnt(tr), "eval": cnt(ev), "inputs": {"rows": a.rows, "base": a.base, "n": a.n, "n_eval": a.n_eval}})
    print(json.dumps({"train": cnt(tr), "eval": cnt(ev)}))


if __name__ == "__main__":
    main()
