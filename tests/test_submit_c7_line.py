"""submission line: an answer not of its declared type abstains (spec 7.1 formats)."""
from datamate.submit_c7 import _line


def test_well_formed_answers_pass():
    for ans in ({"type": "number", "answer": 0}, {"type": "percent", "answer": -12.45}, {"type": "date", "answer": "2026-08-15"},
                {"type": "date", "answer": "2025-09"}, {"type": "boolean", "answer": False}, {"type": "list", "answer": []},
                {"type": "string", "answer": "Bạc xỉu"},
                {"type": "table", "answer": {"columns": ["a", "b"], "rows": [["x", 1]]}}):
        assert _line("q", ans) == {"id": "q", **ans}


def test_malformed_answers_abstain():
    for ans in ({"type": "number", "answer": []}, {"type": "number", "answer": True}, {"type": "number", "answer": float("nan")},
                {"type": "percent", "answer": "12%"}, {"type": "date", "answer": "15/08/2026"}, {"type": "boolean", "answer": "true"},
                {"type": "string", "answer": ""}, {"type": "list", "answer": "a"}, {"type": "table", "answer": [["x"]]},
                {"type": "table", "answer": {"columns": ["a"], "rows": [["x", 1]]}}, {"type": "money", "answer": 1}):
        assert _line("q", ans) == {"id": "q", "type": "abstain"}


def test_unanswerable_and_abstain_unchanged():
    assert _line("q", {"type": "unanswerable", "reason": "r"}) == {"id": "q", "type": "unanswerable", "reason": "r"}
    assert _line("q", None) == {"id": "q", "type": "abstain"}
