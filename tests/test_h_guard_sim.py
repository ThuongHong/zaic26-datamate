"""Branch H lever B: hide-one-rule simulation on a synthetic rulebook, default-equivalence of the term_guard overrides."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import h_guard_sim as H

from datamate import guard as G

MD = """# T

## 1. Alpha
| Luật | Mặc định |
|---|---|
| Phí giao hàng | Tính **phí giao hàng** theo km |
| Hoa hồng | Nhân viên nhận hoa hồng |
| Trả hàng | Khách trả lại |
"""
A = "1. Alpha"
RB = G.parse_rulebook(MD)
ROWS = [(A, "Phí giao hàng"), (A, "Hoa hồng"), (A, "Trả hàng")]
BASE = {"known": G.bigrams(MD), "train": {f"{s}{G.SEP}{lb}": "h" for s, lb in ROWS}, "cited": set(ROWS), "implemented": set()}


def D(q, fold, cite, correct=True):
    return {"question": q, "fold": fold, "correct": correct, "cites": {cite}}


DEV = [D("Phí giao hàng đơn A là bao nhiêu?", 0, ROWS[0]), D("Tính phí giao tháng 3 là bao nhiêu?", 1, ROWS[0]),
       D("Hoa hồng nhân viên tháng 3?", 0, ROWS[1]), D("Doanh thu tháng 3 bao nhiêu?", 1, ROWS[2])]


def test_nothing_hidden_is_silent_and_hiding_flags_the_term():
    for q in DEV:
        assert G.term_guard(q["question"], RB, **BASE) == []
    kw = H.hide(RB, A, "Phí giao hàng", **BASE)
    ref = f"{A}{G.SEP}Phí giao hàng"
    assert G.term_guard(DEV[0]["question"], RB, **kw) == [ref]
    assert G.term_guard(DEV[1]["question"], RB, **kw) == []  # one of the two bigrams
    assert G.term_guard(DEV[1]["question"], RB, need=1, **kw) == [ref]
    assert "phi giao" in BASE["known"] and "phi giao" not in kw["known"] and "hoa hong" in kw["known"]


def test_overrides_default_to_current_behaviour():
    qs = ["Tổng tiền vốn của các lô hết hạn trong 30 ngày tới?", "Doanh thu tháng 9 là bao nhiêu?", "Khách sộp nhất tháng 9?"]
    path = Path(__file__).resolve().parent.parent / "data/train/rulebook.md"
    if not path.exists():
        pytest.skip("train rulebook absent")
    rb = G.parse_rulebook(path.read_text(encoding="utf-8"))
    for q in qs:
        assert G.term_guard(q, rb) == G.term_guard(q, rb, **H.defaults())


def test_simulate_recall_cost_and_thresholds():
    res = H.simulate(DEV, RB, n_boot=100, base=BASE)
    assert res["n_rules"] == 3 and res["n_r1_correct"] == 4
    assert res["per_rule"][f"{A}{G.SEP}Phí giao hàng"]["B0"] == 1 and res["per_rule"][f"{A}{G.SEP}Phí giao hàng"]["B1"] == 2
    v = res["variants"]
    assert v["B0"]["cost"] == 0 and v["B1"]["cost"] == 0
    assert v["B1"]["recall_macro"] > v["B0"]["recall_macro"]
    M = H.sim_matrix([d["question"] for d in DEV])
    folds = np.array([d["fold"] for d in DEV])
    real = [H.max_sim(M, i, folds != folds[i]) for i in range(4)]
    assert res["thresholds"] == {"B2": np.percentile(real, 2), "B3": np.percentile(real, 5)}
    assert v["B2"]["cost"] == 1 / 4  # the least similar question falls under the 2nd percentile
    assert res["selected"] == max((x for x in H.VARIANTS if v[x]["cost"] <= 0.01), key=lambda x: v[x]["recall_macro"])


def test_low_similarity_variants_over_budget_are_not_selected():
    res = H.simulate(DEV, RB, n_boot=50, base=BASE)
    assert res["variants"]["B3"]["cost"] > 0.01 and res["selected"] not in {"B2", "B3"}


def test_sim_matrix_identical_texts_and_accent_insensitive():
    M = H.sim_matrix(["Doanh thu tháng 3", "doanh thu thang 3", "Tồn kho cuối ngày"])
    assert M[0, 1] == pytest.approx(1, abs=1e-5) and M[0, 2] < 0.5
