from pathlib import Path

import pytest

from datamate import rulec
from datamate.guard import parse_rulebook


def test_no_cards_and_no_prompt_lines_on_the_train_rulebook():
    rb = Path(__file__).resolve().parents[1] / "data" / "train" / "rulebook.md"
    if not rb.exists():
        pytest.skip("train data not linked")
    assert rulec.cards(parse_rulebook(rb.read_text(encoding="utf-8"))) == []
    rulec.install({})
    assert rulec.vocab_lines() == ""


def test_accept_needs_two_agreeing_and_no_rival_pair():
    head = {"unit": "count", "output": "number", "flow": True}
    c = lambda v: {"head": head, "code": "", "outs": {"b": [v, v, 0.0, 0.0]}, "fail": None}
    assert rulec.accept([c(1.0), c(1.0), c(2.0)])["votes"] == [2, 1]
    assert rulec.accept([c(1.0), c(1.0), c(2.0), c(2.0)]) is None
    assert rulec.accept([c(1.0), c(2.0)]) is None


def test_check_rejects_a_flow_that_does_not_add_up_and_all_zero():
    head = {"unit": "count", "output": "number", "flow": True}
    assert rulec.check(head, {"b": [9.0, 2.0, 2.0, 1.0]}).startswith("b: a flow")
    assert rulec.check(head, {"b": [0.0, 0.0, 0.0, 0.0]}) == "all zero"
    assert rulec.check(head, {"b": [5.0, 3.0, 2.0, 1.0]}) is None
    assert rulec.check({**head, "flow": False}, {"b": [5.0, 3.0, 2.0, 1.0]}) is None


def test_parse_reply():
    t = 'x</think>\n{"kind": "measure", "output": "number", "unit": "money", "flow": true, "tables": ["orders"]}\n```python\ndef measure(start, end):\n    return 1\n```'
    head, code = rulec.parse_reply(t)
    assert head["unit"] == "money" and "def measure" in code
    assert rulec.parse_reply(t.replace('"measure", "output"', '"other", "output"')) is None


def test_not_applicable_is_a_missing_table_or_a_refusal_not_a_guessed_column():
    allt, shop = {"orders", "lines", "imports"}, {"orders", "lines"}
    assert rulec.na({"error": "KeyError: 'imports'"}, shop, allt)
    assert rulec.na({"error": "ExecError: no payments table"}, shop, allt)
    assert rulec.na({"bad": "None"}, shop, allt)
    assert not rulec.na({"error": "KeyError: 'cost'"}, shop, allt)
    assert not rulec.na({"error": "NameError: name 'x' is not defined"}, shop, allt)


def test_enough_evidence():
    two = {"outs": {"a": [1.0, 1.0, 0.0, 0.0], "b": [2.0, 2.0, 0.0, 0.0]}}
    assert rulec.enough(two, 5)
    assert not rulec.enough({"outs": {"a": [1.0, 1.0, 0.0, 0.0]}}, 5)
    assert rulec.enough({"outs": {"a": [1.0, 1.0, 0.0, 0.0]}}, 1)
