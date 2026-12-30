import importlib.util
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("x1_analyze", ROOT / "scripts" / "x1_analyze.py")
x1 = importlib.util.module_from_spec(spec)
sys.modules["x1_analyze"] = x1
spec.loader.exec_module(x1)

N = lambda v: {"type": "number", "answer": v}
S = lambda v: {"type": "string", "answer": v}
ABS = {"type": "abstain"}


def test_cluster_equivalent_and_tiebreak():
    assert x1.cluster([N(3), N(3.0), S("Hà Nội"), S("hà nội")]) == [[0, 1], [2, 3]]
    bad = {"type": "number", "answer": "3"}  # wrong format: matches nothing, anchors nothing
    assert x1.cluster([bad, N(3), bad, N(3)]) == [[0], [1, 3], [2]]
    v = x1.votes([N(5), N(7), N(7), N(5)])  # tie 2-2 -> cluster of run 0
    assert v["maj"] == N(5) and v["share"] == 0.5 and v["nd"] == 2


def test_abstentions_count_in_share_but_not_clusters():
    v = x1.votes([N(1), None, ABS, N(1)])
    assert v["share"] == 0.5 and v["nd"] == 1
    assert x1.votes([None, ABS]) == {"share": 0.0, "nd": 0, "maj": None}


def q(biz, ok, share_runs=4):
    """k=4 question: ok runs give the right answer 1, others give 2 (wrong)."""
    sig = [{"turns": 1, "err": 0, "trunc": 0}] * 4
    return {"id": "x", "business_id": biz, "ref": N(1), "preds": [N(1)] * ok + [N(2)] * (4 - ok), "sig": sig}


def test_m2_lobo_uses_other_businesses_only():
    # majority wrong at share 0.5 for all of A (tau .3 loses there); B's questions are right at share 0.5 only if tau<=.5
    A = [q("A", 1) for _ in range(3)]            # 3 runs say 2 -> share .75 wrong -> best tau for A alone is >.75
    B = [q("B", 3) for _ in range(5)]            # share .75 right
    qs = A + B
    sc, tau = x1.m2_lobo(qs, [0, 1, 2, 3])
    # held-out A: tau learned on B (all right) -> smallest, A answers wrong (-1); not what A alone would pick
    assert tau["A"] == 0.30 and sc[:3].tolist() == [-1, -1, -1]
    # held-out B: tau learned on A -> must exceed .75 -> abstain
    assert tau["B"] > 0.75 and sc[3:].tolist() == [0] * 5


def test_vhat_golden_and_p_exceed():
    assert x1.vhat([1, 0, -1, 0], [1, 1, 0, 0]) == (0 + 1 + 1 + 0) / 4 / 2
    assert abs(x1.p_exceed(0.0)["p_abs_gt_0.03"]) == 0
    p = x1.p_exceed(0.25)
    assert abs(p["sd"] - 0.0316227766) < 1e-8 and 0.3 < p["p_abs_gt_0.03"] < 0.4


def test_signflip():
    assert x1.signflip_p(np.zeros(40)) == 1.0
    assert x1.signflip_p(np.ones(40)) < 0.001


def test_logreg_separable_finite():
    rng = np.random.default_rng(0)
    X = np.r_[rng.normal(3, .1, (20, 2)), rng.normal(-3, .1, (20, 2))]
    y = np.r_[np.ones(20), np.zeros(20)]
    p = x1.fit_logreg(X, y)(X)
    assert np.isfinite(p).all() and (p[:20] > 0.5).all() and (p[20:] < 0.5).all()


def test_auroc_ece():
    assert x1.auroc([.9, .8, .2, .1], [1, 1, 0, 0]) == 1.0
    assert x1.auroc([.5, .5], [1, 0]) == 0.5
    assert x1.ece([1.0, 1.0, 0.0], [1, 0, 0]) == 1 / 3
