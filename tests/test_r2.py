"""scripts/r2_masked_exec.py aggregation on synthetic scores."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import r2_masked_exec as R


def test_summarize():
    rows = [{"id": "a", "business_id": "b1", "ref": 1, "masked": 1}, {"id": "b", "business_id": "b1", "ref": 1, "masked": -1},
            {"id": "c", "business_id": "b2", "ref": 1, "masked": 0}, {"id": "d", "business_id": "b2", "ref": -1, "masked": 0}]
    s = R.summarize(rows)
    assert s["overall"]["ref"] == {"n": 4, "correct": 3, "wrong": 1, "abstain": 0, "pa": 0.5, "precision": 0.75, "coverage": 1.0}
    assert s["overall"]["masked"]["abstain"] == 2 and s["overall"]["masked"]["pa"] == 0.0
    assert s["by_business"]["b2"]["masked"]["precision"] is None
    assert s["transitions"]["correct->wrong"] == 1 and s["transitions"]["correct->abstain"] == 1
    assert sum(s["transitions"].values()) == 4 and s["correct_to_wrong"] == ["b"]
