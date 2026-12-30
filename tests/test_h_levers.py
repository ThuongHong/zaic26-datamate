"""Branch H lever A scorer: cluster rule, A4 agreement, nested CV, missing rows."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import h_levers as H


def S(sample, v, status="ok"):
    return {"sample": sample, "status": status, "answer": {"type": "number", "answer": v} if status == "ok" else None}


def num(v):
    return {"type": "number", "answer": v}


def test_a1_cluster_rule():
    assert H.a1_answer([S(1, 5), S(2, 5), S(3, 7)]) == num(5)
    assert H.a1_answer([S(1, 5), S(2, 5), S(3, 7), S(4, 7)]) is None  # tie 2-2
    assert H.a1_answer([S(1, 5), S(2, 6), S(3, 7)]) is None  # all size 1
    assert H.a1_answer([S(1, 5), S(2, 0, "invalid_json"), S(3, 7)]) is None
    assert H.a1_answer([S(1, 5), S(2, 5), S(3, 7), S(4, 7), S(5, 7)]) == num(7)


def test_a4_needs_g2_cluster_agreeing():
    assert H.a4_answer(num(5), [S(1, 5), S(2, 5), S(3, 9)]) == num(5)
    assert H.a4_answer(num(5), [S(1, 5), S(2, 8), S(3, 9)]) is None  # size-1 cluster
    assert H.a4_answer(num(5), [S(1, 9), S(2, 9), S(3, 5)]) is None  # G2 majority disagrees
    assert H.a4_answer(None, [S(1, 9), S(2, 9)]) is None


def test_predictions_missing_rows_raise():
    base = {"q1": {1: S(1, 5), 2: S(2, 5)}}
    ex = {"q1": {s: S(s, 5) for s in (4, 5, 6, 7)}}
    assert H.predictions(["q1"], base, ex)["A1"]["q1"] == num(5)
    with pytest.raises(ValueError, match="A1 extra"):
        H.predictions(["q1"], base, {"q1": {4: S(4, 5)}})
    with pytest.raises(ValueError, match="G2"):
        H.predictions(["q1"], base, None, {})
    with pytest.raises(ValueError, match="G2"):
        H.predictions(["q1"], base, None, {"q1": [S(1, 5), S(2, 5)]})
    p = H.predictions(["q1"], base, ex, {"q1": [S(1, 5), S(2, 5), S(3, 9)]})
    assert p["A2"]["q1"] == num(5) and p["A3"]["q1"] is None and p["A4"]["q1"] == num(5)
    assert list(H.predictions(["q1"], base, None, {"q1": [S(i, 5) for i in (1, 2, 3)]})) == ["A2", "A3"]  # A1/A4 not scored


def R(i, fold, biz, reason=None):
    return {"id": i, "fold": fold, "business_id": biz, "reason": reason, "r1": 0 if reason else 1}


def test_analyse_nested_cv_and_reasons():
    # fold 0: A1 +1 on a0, A2 -1 on b0; fold 1: A1 +1 on a1, A2 -1 on b1; fold 2: A2 +1, A1 -1 -> inner picks A1 for fold 2
    rows = [R("a0", 0, "x", "no_exec"), R("b0", 0, "x", "r1_disagree"), R("a1", 1, "y", "no_exec"), R("c", 1, "y"),
            R("a2", 2, "z", "no_exec"), R("d", 2, "z"), R("e", 3, "w"), R("f", 4, "v")]
    sc = {"A1": {"a0": 1, "b0": 1, "a1": 1, "a2": -1}, "A2": {"a0": -1, "b0": -1, "a1": -1, "a2": 1}}
    res = H.analyse(rows, sc, n_boot=200)
    assert res["variants"]["A1"]["recovered_correct"] == 3 and res["variants"]["A1"]["recovered_wrong"] == 1
    assert res["variants"]["A1"]["precision"] == 0.75 and res["variants"]["A1"]["dpa"] == 2 / 8
    assert res["variants"]["A1"]["by_reason"]["r1_disagree"]["recovered_correct"] == 1
    assert res["variants"]["A1"]["by_fold"][0] == 1.0
    assert res["chosen_all_folds"] == "A1" and set(res["nested_cv"]["chosen_per_fold"].values()) == {"A1"}
    assert res["nested_cv"]["dpa"] == 2 / 8 and len(res["nested_cv"]["dpa_ci95"]) == 2
