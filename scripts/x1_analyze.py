"""X1 analysis (docs/experiments/2026-10-28-x1-votes-abstention.md): M0-M3 from k runs, LOBO CV, paired tests,
signal quality, split-half reproducibility -> --out JSON. Usage: x1_analyze.py RUN0 RUN1 ... (seed_offset order)."""
import argparse
import itertools
import json
import math
from pathlib import Path

import numpy as np
from p1_score import TRAIN, cluster_bootstrap, mean, read

from datamate.score import score_one

TAUS = [round(0.30 + 0.05 * i, 2) for i in range(15)]
SPLIT_N = 500
CHOICES = {
    "cluster": "greedy in run order; pred joins first cluster whose first member accepts it (score_one(pred, first)==1)",
    "tie_break": "largest cluster; ties -> first member with lowest run index",
    "tau_grid": "0.30..1.00 step 0.05; share >= tau answers; LOBO tau tie -> smallest",
    "m3": "numpy Newton, standardised features (train fold), L2 lambda=1 on non-intercept weights, 50 iters; answer iff p>0.5",
    "m3_type_onehot": "types seen in the train fold; unseen type in held-out fold -> all zeros",
    "missing_submission_line": "abstain",
    "abstained_pred": "missing line or type 'abstain'",
    "m3_no_answer": "no run answered -> M3 abstains, excluded from fitting",
    "sign_flip": "10000 random sign flips per question set, default_rng(0); p=(1+#{|perm|>=|obs|-1e-12})/(1+10000)",
    "ece": "10 equal-width bins on [0,1], weighted mean |frac_pos - mean_p|",
    "splits": "all splits of k runs into two halves of k/2 (halves containing run 0 vs not); k odd -> none",
    "run_m0_pa": "per-run PA = mean score_one(pred_i, ref) over ids, missing = abstain",
    "exploratory_k": "M1 over all subsets of size k' averaged",
    "p_exceed": "P(|dPA|>0.03) = 2(1-Phi(0.03/sd)), sd=sqrt(2*vhat/500)",
}


def answered(p):
    return isinstance(p, dict) and p.get("type") not in (None, "abstain")


def cluster(preds):
    """Clusters (lists of run indices) of answered preds, greedy in run order."""
    cl = []
    for i, p in enumerate(preds):
        if not answered(p):
            continue
        # a malformed answer (e.g. a number given as a string, rulebook §9: wrong format = wrong) matches
        # nothing and never serves as a cluster reference
        heads = [c for c in cl if score_one(preds[c[0]], preds[c[0]]) == 1] if score_one(p, p) == 1 else []
        for c in heads:
            if score_one(p, preds[c[0]]) == 1:
                c.append(i)
                break
        else:
            cl.append([i])
    return cl


def votes(preds):
    cl = cluster(preds)
    if not cl:
        return {"share": 0.0, "nd": 0, "maj": None}
    best = max(cl, key=lambda c: (len(c), -c[0]))
    return {"share": len(best) / len(preds), "nd": len(cl), "maj": preds[best[0]]}


def feats(q, runs):
    v = votes([q["preds"][r] for r in runs])
    sg = [q["sig"][r] for r in runs]
    v.update(turns=mean(s["turns"] for s in sg), err=mean(s["err"] for s in sg), trunc=mean(s["trunc"] for s in sg))
    v["type"] = v["maj"]["type"] if v["maj"] else None
    v["m1"] = score_one(v["maj"], q["ref"])
    return v


def m2_lobo(qs, runs, taus=TAUS):
    f = [feats(q, runs) for q in qs]
    sc = np.array([[x["m1"] if x["share"] >= t - 1e-9 else 0 for t in taus] for x in f], float)
    biz = np.array([q["business_id"] for q in qs])
    out, chosen = np.zeros(len(qs)), {}
    for b in sorted(set(biz)):
        tot = sc[biz != b].sum(0)
        j = int(np.argmax(tot))  # argmax takes the first = smallest tau on ties
        out[biz == b] = sc[biz == b, j]
        chosen[b] = taus[j]
    return out, chosen


def design(f, types):
    return np.array([[x["share"], x["nd"], *(x["type"] == t for t in types), x["turns"], x["err"], x["trunc"]]
                     for x in f], float)


def fit_logreg(X, y, lam=1.0, iters=50):
    """L2-penalised logistic regression (Newton); returns predict(X) -> probabilities."""
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1
    A = np.c_[np.ones(len(X)), (X - mu) / sd]
    w, pen = np.zeros(A.shape[1]), lam * np.eye(A.shape[1])
    pen[0, 0] = 0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(A @ w, -30, 30)))
        step = np.linalg.solve(A.T @ (A * (p * (1 - p))[:, None]) + pen, A.T @ (p - y) + pen @ w)
        w -= step
        if np.abs(step).max() < 1e-10:
            break
    return lambda Z: 1 / (1 + np.exp(-np.clip(np.c_[np.ones(len(Z)), (Z - mu) / sd] @ w, -30, 30)))


def m3_lobo(qs, runs):
    """Scores and p-hat (nan where no run answered) of M3, leave-one-business-out."""
    f = [feats(q, runs) for q in qs]
    ok = np.array([x["maj"] is not None for x in f])
    y = np.array([x["m1"] == 1 for x in f], float)
    biz = np.array([q["business_id"] for q in qs])
    phat, score = np.full(len(qs), np.nan), np.zeros(len(qs))
    for b in sorted(set(biz)):
        tr = [i for i in np.flatnonzero(ok & (biz != b))]
        te = [i for i in np.flatnonzero(ok & (biz == b))]
        if not te:
            continue
        if not tr:
            raise SystemExit(f"M3: no training questions with an answer when holding out {b}")
        types = sorted({f[i]["type"] for i in tr})
        pred = fit_logreg(design([f[i] for i in tr], types), y[tr])
        phat[te] = pred(design([f[i] for i in te], types))
        for i, p in zip(te, phat[te]):
            score[i] = f[i]["m1"] if p > 0.5 else 0
    return score, phat


def signflip_p(d, n_perm=10_000, seed=0):
    d = np.asarray(d, float)
    obs = abs(d.mean())
    signs = np.random.default_rng(seed).choice([-1.0, 1.0], size=(n_perm, len(d)))
    return (1 + int((np.abs(signs @ d / len(d)) >= obs - 1e-12).sum())) / (1 + n_perm)


def vhat(s, s2):
    return float(np.mean((np.asarray(s, float) - np.asarray(s2, float)) ** 2) / 2)


def p_exceed(v):
    sd = math.sqrt(2 * v / SPLIT_N)
    return {"vhat": v, "sd": sd, "p_abs_gt_0.03": 2 * (1 - 0.5 * (1 + math.erf(0.03 / sd / math.sqrt(2)))) if sd else 0.0}


def auroc(score, y):
    score, y = np.asarray(score, float), np.asarray(y, bool)
    pos, neg = score[y], score[~y]
    if not len(pos) or not len(neg):
        raise SystemExit("AUROC undefined: only one class among answered questions")
    return float(((pos[:, None] > neg[None]).sum() + 0.5 * (pos[:, None] == neg[None]).sum()) / (len(pos) * len(neg)))


def ece(p, y, bins=10):
    p, y = np.asarray(p, float), np.asarray(y, float)
    b = np.minimum((p * bins).astype(int), bins - 1)
    return float(sum((b == k).sum() / len(p) * abs(y[b == k].mean() - p[b == k].mean()) for k in set(b)))


def summarize(qs, scores):
    rows = [{"business_id": q["business_id"], "s": s} for q, s in zip(qs, scores)]
    ans = [s != 0 for s in scores]
    return {"pa": mean(scores), "pa_ci95": cluster_bootstrap(rows, lambda r: r["s"]), "coverage": mean(ans),
            "precision": mean(s == 1 for s in scores if s != 0) if any(ans) else None}


def compare(qs, a, b):
    d = np.asarray(a, float) - np.asarray(b, float)
    rows = [{"business_id": q["business_id"], "d": x} for q, x in zip(qs, d)]
    return {"mean_diff": float(d.mean()), "ci95": cluster_bootstrap(rows, lambda r: r["d"]), "perm_p": signflip_p(d)}


def halves(k):
    return [(a, tuple(i for i in range(k) if i not in a)) for a in itertools.combinations(range(k), k // 2) if 0 in a] \
        if k % 2 == 0 else []


def load_run(run, ids):
    run = Path(run)
    subs = {r["id"]: r for r in read(run / "out" / "submission.jsonl")}
    meta = json.loads((run / "out" / "run_meta.json").read_text())
    lost = [i for i in ids if not (run / "out" / "logs" / f"{i}.json").exists()]
    if lost:
        raise SystemExit(f"{run}: {len(lost)} ids without log file, e.g. {lost[:3]}")
    logs = {i: json.loads((run / "out" / "logs" / f"{i}.json").read_text()) for i in ids}
    leaks = [i for i, lg in logs.items() for t in lg["turns"]
             if any(s in (t.get("code") or "") for s in ("answers.jsonl", "/kaggle/input"))]
    if leaks:
        raise SystemExit(f"{run}: generated code touches answers or the raw input mount: {sorted(set(leaks))[:10]}")
    sig = {}
    for i, lg in logs.items():
        ts = lg["turns"]
        sig[i] = {"turns": len(ts), "err": int(any(t.get("code") and t.get("exec_status") != "ok" for t in ts)),
                  "trunc": int(any(t.get("finish_reason") == "length" for t in ts) or lg["status"] in ("overflow", "max_turns"))}
    return {"preds": [subs.get(i) for i in ids], "sig": [sig[i] for i in ids], "missing": sum(i not in subs for i in ids),
            "seed_offset": (meta.get("config") or {}).get("seed_offset", 0)}


def analyze(qs, k):
    allr = list(range(k))
    m0 = np.array([score_one(q["preds"][0], q["ref"]) for q in qs], float)
    f = [feats(q, allr) for q in qs]
    m1 = np.array([x["m1"] for x in f], float)
    m2, tau = m2_lobo(qs, allr)
    m3, phat = m3_lobo(qs, allr)
    meth = {"M0": m0, "M1": m1, "M2": m2, "M3": m3}
    out = {"methods": {n: summarize(qs, s) for n, s in meth.items()},
           "comparisons": {"M2-M0": compare(qs, m2, m0), "M3-M0": compare(qs, m3, m0)}}
    out["methods"]["M2"]["lobo_tau"] = tau
    pa = {n: out["methods"][n]["pa"] for n in meth}
    has = np.array([x["maj"] is not None for x in f])
    y = (m1 == 1)[has]
    share = np.array([x["share"] for x in f])[has]
    sig = {"vote_share": {"auroc": auroc(share, y), "ece": ece(share, y)},
           "m3_phat": {"auroc": auroc(phat[has], y), "ece": ece(phat[has], y)}, "n_answered_m1": int(has.sum())}
    best = max(("M2", "M3"), key=lambda n: pa[n])
    gain = pa[best] - pa["M0"]
    ci = out["comparisons"][f"{best}-M0"]["ci95"]
    m3ci = out["methods"]["M3"]["pa_ci95"]
    out["verdicts"] = {"best_of_M2_M3": best, "best_gain": gain,
                       "success": bool(gain >= 0.05 and (ci[0] > 0 or ci[1] < 0)),
                       "fallback": bool(pa["M3"] > 0 and m3ci[0] > 0),
                       "kill": bool(sig["vote_share"]["auroc"] < 0.65 and gain < 0.03)}
    out["signal"] = sig
    sp = []
    for a, b in halves(k):
        va, vb = (list(h) for h in (a, b))
        r = {"split": [va, vb]}
        for n, fn in (("M2", lambda h: m2_lobo(qs, h)[0]), ("M3", lambda h: m3_lobo(qs, h)[0])):
            r[n] = p_exceed(vhat(fn(va), fn(vb)))
        sp.append(r)
    runs_s = [[score_one(q["preds"][i], q["ref"]) for q in qs] for i in allr]
    v0 = mean(vhat(runs_s[i], runs_s[j]) for i, j in itertools.combinations(allr, 2))
    out["reproducibility"] = {"splits": sp, "M0_single_run": p_exceed(v0),
                              "mean": {n: {"vhat": mean(s[n]["vhat"] for s in sp), "p_abs_gt_0.03": mean(s[n]["p_abs_gt_0.03"] for s in sp)}
                                       for n in ("M2", "M3")} if sp else "k odd: no even split"}
    exp = {}
    for kk in range(1, k + 1):
        subs = list(itertools.combinations(allr, kk))
        m = [np.array([feats(q, s)["m1"] for q in qs], float) for s in subs]
        exp[kk] = {"m1_pa": mean(x.mean() for x in m), "m1_accuracy": mean((x == 1).mean() for x in m)}
    orc = mean(any(score_one(p, q["ref"]) == 1 for p in q["preds"]) for q in qs)
    out["exploratory"] = {"label": "exploratory", "by_k": exp, "oracle_at_k": orc,
                          "oracle_minus_m1_accuracy": orc - exp[k]["m1_accuracy"]}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", default="runs/x1/x1.json")
    ap.add_argument("--ids", default=None, help="json list of ids (default runs/p1/task_ids.json[::2])")
    a = ap.parse_args()
    if len(a.runs) < 2:
        raise SystemExit("need at least 2 run dirs")
    ids = json.loads(Path(a.ids or "runs/p1/task_ids.json").read_text())
    ids = ids if a.ids else ids[::2]
    refs = {r["id"]: r for r in read(TRAIN / "answers.jsonl")}
    bz = {q["id"]: q["business_id"] for q in read(TRAIN / "questions.jsonl")}
    rs = [load_run(r, ids) for r in a.runs]
    k = len(rs)
    qs = [{"id": i, "business_id": bz[i], "ref": refs[i], "preds": [r["preds"][n] for r in rs],
           "sig": [r["sig"][n] for r in rs]} for n, i in enumerate(ids)]
    res = analyze(qs, k)
    res |= {"n": len(ids), "k": k, "run_dirs": a.runs, "choices": CHOICES,
            "runs": [{"dir": d, "seed_offset": r["seed_offset"], "missing_submission_lines": r["missing"],
                      "m0_pa": mean(score_one(p, refs[i]) for i, p in zip(ids, r["preds"]))} for d, r in zip(a.runs, rs)]}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=2, default=float))
    for n, m in res["methods"].items():
        print(f"{n}: PA {m['pa']:+.3f} CI [{m['pa_ci95'][0]:+.3f},{m['pa_ci95'][1]:+.3f}] cov {m['coverage']:.2f} prec {m['precision']}")
    for n, c in res["comparisons"].items():
        print(f"{n}: diff {c['mean_diff']:+.3f} CI [{c['ci95'][0]:+.3f},{c['ci95'][1]:+.3f}] p {c['perm_p']:.4f}")
    print("verdicts", res["verdicts"], "\nsignal", res["signal"])


if __name__ == "__main__":
    main()
