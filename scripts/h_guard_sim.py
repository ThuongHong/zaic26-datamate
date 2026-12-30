"""Branch H lever B (docs/experiments/2026-11-01-harness-h.md §3): hide-one-rule simulation of the term guard + similarity guard.
  PYTHONPATH=scripts python scripts/h_guard_sim.py --out docs/experiments/2026-11-01-harness-h/b_sim.json
Positives of rule r = DEV questions whose agreeing spec (first executed sample agreeing with the R1 majority) cites r. Hiding r:
r leaves TRAIN, CITED, IMPLEMENTED and its row-only bigrams (in no other row) leave the known bigrams. A positive is caught by the
term guard only if r itself is returned. Similarity: max cosine of char 3-5-gram TF-IDF (smooth idf, L2) over DEV questions of other folds.
Thresholds: np.percentile (linear) of the real leave-fold-out max similarity of all DEV questions."""
import argparse
import json
import os
import random
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")  # laptop: keep BLAS threads low
import numpy as np
from p1_score import read
from parse_analyze import load_arms, majority

from datamate import guard as G
from datamate.parse.mask import _plain
from datamate.parse.run import agree

VARIANTS = ["B0", "B1", "B2", "B3"]
PCT = {"B2": 2, "B3": 5}


def agreeing_spec(samples):
    """c_submit.decide: first executed sample whose answer agrees with the R1 majority; None if R1 abstains."""
    ok = sorted((r for r in samples if r["status"] == "ok"), key=lambda r: r["sample"])
    ans = majority(ok)
    return None if ans is None else next(r["spec"] for r in ok if agree(r["answer"], ans))


def row_bigrams(row_label, row):
    return G.bigrams(row_label) | G.bigrams(row["text"])


def defaults():
    return {"known": G.TRAIN_BIGRAMS, "train": G.TRAIN, "cited": G.CITED, "implemented": G.IMPLEMENTED}


def hide(rb, sec, label, known, train, cited, implemented):
    """term_guard kwargs under which rulebook row (sec, label) is a new rule."""
    others = set().union(*(row_bigrams(lb, r) for s, v in rb.items() for lb, r in v["rows"].items() if (s, lb) != (sec, label)))
    return {"known": known - (row_bigrams(label, rb[sec]["rows"][label]) - others),
            "train": {k: v for k, v in train.items() if k != f"{sec}{G.SEP}{label}"}, "cited": cited - {(sec, label)},
            "implemented": {t for t in implemented if t[:2] != (sec, label)}}


def sim_matrix(texts):
    """Cosine TF-IDF matrix over char 3-5-grams of accent-stripped texts (n x n, float32)."""
    grams = []
    for t in map(_plain, texts):
        c = {}
        for k in (3, 4, 5):
            for i in range(len(t) - k + 1):
                c[t[i:i + k]] = c.get(t[i:i + k], 0) + 1
        grams.append(c)
    df = {}
    for c in grams:
        for g in c:
            df[g] = df.get(g, 0) + 1
    n = len(texts)
    idf = {g: np.log((1 + n) / (1 + d)) + 1 for g, d in df.items()}
    norm = np.array([np.sqrt(sum((v * idf[g]) ** 2 for g, v in c.items())) for c in grams])
    col = {g: j for j, g in enumerate(g for g, d in df.items() if d >= 2)}  # a gram in one text matches nothing else
    X = np.zeros((n, len(col)), dtype=np.float32)
    for i, c in enumerate(grams):
        for g, v in c.items():
            if g in col:
                X[i, col[g]] = v * idf[g] / norm[i]
    return X @ X.T


def max_sim(M, i, allowed):
    cand = M[i][allowed]
    if not cand.size:
        raise ValueError("empty similarity pool")
    return float(cand.max())


def boot(vals, key, n_boot=10000, seed=0):
    rng, out = random.Random(seed), []
    for _ in range(n_boot):
        out.append(key(rng.choices(vals, k=len(vals))))
    out.sort()
    return [out[int(0.025 * n_boot)], out[int(0.975 * n_boot) - 1]]


def simulate(dev, rb, n_boot=10000, base=None):
    """dev: [{question, fold, correct, cites: set of (section, row) or None when R1 abstains}] -> result dict."""
    base = base or defaults()
    n = len(dev)
    M = sim_matrix([d["question"] for d in dev])
    folds = np.array([d["fold"] for d in dev])
    real = np.array([max_sim(M, i, folds != folds[i]) for i in range(n)])
    thr = {v: float(np.percentile(real, p)) for v, p in PCT.items()}
    correct = [i for i, d in enumerate(dev) if d["correct"]]
    flag = {v: 0 for v in VARIANTS}
    for i in correct:
        t0, t1 = bool(G.term_guard(dev[i]["question"], rb, **base)), bool(G.term_guard(dev[i]["question"], rb, need=1, **base))
        flag["B0"] += t0
        flag["B1"] += t1
        for v in PCT:
            flag[v] += bool(t0 or real[i] < thr[v])
    rules = sorted({c for d in dev for c in d["cites"] or () if c[1] is not None and c[1] in rb.get(c[0], {"rows": {}})["rows"]
                    and (c[0], None) not in base["cited"] and f"{c[0]}{G.SEP}{c[1]}" in base["train"]})
    per_rule = {}
    for r in rules:
        pos = [i for i, d in enumerate(dev) if r in (d["cites"] or ())]
        kw, ref = hide(rb, *r, **base), f"{r[0]}{G.SEP}{r[1]}"
        cites_r = np.array([r in (d["cites"] or ()) for d in dev])
        caught = {v: 0 for v in VARIANTS}
        for i in pos:
            q = dev[i]["question"]
            t0, t1 = ref in G.term_guard(q, rb, **kw), ref in G.term_guard(q, rb, need=1, **kw)
            s = max_sim(M, i, (folds != folds[i]) & ~cites_r)
            caught["B0"] += t0
            caught["B1"] += t1
            for v in PCT:
                caught[v] += bool(t0 or s < thr[v])
        per_rule[f"{r[0]}{G.SEP}{r[1]}"] = {"n_pos": len(pos), **{v: caught[v] for v in VARIANTS}}
    rows = list(per_rule.values())
    res = {"n_dev": n, "n_r1_correct": len(correct), "n_rules": len(rows), "thresholds": thr, "variants": {}}
    for v in VARIANTS:
        macro = lambda rs, v=v: sum(r[v] / r["n_pos"] for r in rs) / len(rs)
        micro = lambda rs, v=v: sum(r[v] for r in rs) / sum(r["n_pos"] for r in rs)
        caught_mean = sum(r[v] for r in rows) / len(rows)
        res["variants"][v] = {"recall_macro": macro(rows), "recall_macro_ci95": boot(rows, macro, n_boot),
                              "recall_micro": micro(rows), "recall_micro_ci95": boot(rows, micro, n_boot),
                              "flagged_correct": flag[v], "cost": flag[v] / len(correct), "caught_mean_per_rule": caught_mean,
                              "net_worst_case": caught_mean - flag[v],  # an uncaught positive is wrong with p = 1
                              "p_star": (1 + flag[v] / caught_mean) / 2 if caught_mean else None}  # caught*(2p-1) = flagged
    ok = [v for v in VARIANTS if res["variants"][v]["cost"] <= 0.01]
    res["selected"] = max(ok, key=lambda v: res["variants"][v]["recall_macro"]) if ok else "drop B"
    res["per_rule"] = per_rule
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rows", default="docs/experiments/2026-11-01-harness-h/dev_r1_rows.jsonl")
    ap.add_argument("--base", nargs="+", default=[f"runs/parse-20261030-{t}/out" for t in ("173032", "235329", "235346")])
    ap.add_argument("--split", default="data/train")
    ap.add_argument("--out", required=True)
    ap.add_argument("--n-boot", type=int, default=10000)
    a = ap.parse_args(argv)
    rows = read(a.rows)
    qs = {q["id"]: q["question"] for q in read(Path(a.split) / "questions.jsonl")}
    samples = load_arms(a.base)["P-q35"]
    dev = []
    for r in rows:
        spec = agreeing_spec(list(samples[r["id"]].values()))
        dev.append({"question": qs[r["id"]], "fold": r["fold"], "correct": r["r1"] == 1,
                    "cites": None if spec is None else set(G.refs(spec))})
    rb = G.parse_rulebook((Path(a.split) / "rulebook.md").read_text(encoding="utf-8"))
    res = {"inputs": {"rows": a.rows, "base": a.base, "split": a.split}, **simulate(dev, rb, a.n_boot)}
    Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"selected": res["selected"], "thresholds": res["thresholds"], "n_rules": res["n_rules"],
                      **{v: {k: s[k] for k in ("recall_macro", "recall_micro", "cost", "p_star")} for v, s in res["variants"].items()}}))


if __name__ == "__main__":
    main()
