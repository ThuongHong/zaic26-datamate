import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from make_submission import build


def test_build_fills_abstain_in_split_order():
    qs = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    run = [{"id": "c", "type": "number", "answer": 1}, {"id": "a", "type": "unanswerable"}]
    assert build(qs, run) == [run[1], {"id": "b", "type": "abstain"}, run[0]]
    assert build(qs, run, keep={"c"}) == [{"id": "a", "type": "abstain"}, {"id": "b", "type": "abstain"}, run[0]]
