import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import oracle_score as osc


def test_run_one_statuses():
    assert osc.run_one({"spec": {"type": "unsupported", "reason": "x"}}, {}) == (None, "unsupported")
    assert osc.run_one({"spec": {"type": "number", "measure": "nope"}, "as_of_date": "2026-01-31"}, {})[1] == "spec_invalid"


def test_summarize_counts_and_band():
    rows = [{"business_id": f"b{i % 4}", "gold_type": "number", "status": "ok", "score": 1} for i in range(80)]
    rows += [{"business_id": "b0", "gold_type": "percent", "status": "ok", "score": -1}] * 5
    rows += [{"business_id": "b1", "gold_type": "number", "status": "unsupported", "score": 0}] * 15
    s = osc.summarize(rows)
    assert (s["correct"], s["wrong"], s["abstain"], s["band"]) == (80, 5, 15, ">=80")
    assert s["pa"] == 0.75 and s["by_gold_type"]["percent"] == {"n": 5, "correct": 0}
    lo, hi = s["accuracy_ci95_business_bootstrap"]
    assert lo <= 0.8 <= hi
