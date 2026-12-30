# ruff: noqa: F811  (the imported `split` fixture is used as a test argument)
"""G2 v2 helper library: each helper equals the executor on the same input; repair loop; prompt generated from code."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_exec import AS_OF, FEB, MAR, make_canon
from test_fallback import CANON, META, QS, split  # noqa: F401

from datamate import codehelp as C
from datamate import fallback2 as F2
from datamate.exec.run import execute
from datamate.llm import StubLLM
from datamate.parse.run import read_jsonl


@pytest.fixture(scope="module")
def canon():
    c = make_canon()
    C.setup(c, AS_OF, None)
    return c


@pytest.mark.parametrize("name,period,where,args", [
    ("revenue", MAR, None, {}), ("order_count", FEB, None, {}), ("qty", MAR, [{"field": "item", "op": "eq", "value": "Item A"}], {}),
    ("cancel_rate", FEB, None, {}), ("gross_profit", MAR, None, {})])
def test_metric_equals_execute_scalar(canon, name, period, where, args):
    spec = {"type": "number", "measure": name, "args": args, "period": period, "where": where or []}
    assert C.metric(name, period, where, **args) == execute(spec, canon, AS_OF)["answer"]


def test_metric_by_equals_execute_table(canon):
    spec = {"type": "table", "measure": "revenue", "args": {}, "period": MAR, "by": "item", "pick": {"output": "table", "k": 99}}
    rows = execute(spec, canon, AS_OF)["answer"]["rows"]
    got = C.metric("revenue", MAR, by="item")
    assert [[k, int(C.round_half_up(v))] for k, v in C.rank(got, 99)] == rows


def test_metric_rejects_bad_name(canon):
    with pytest.raises(Exception, match="unknown measure"):
        C.metric("nope", MAR)


def test_rank_tie_rule_key_ascending_and_asc_order():
    assert C.rank({"b": 5, "a": 5, "c": 9}, 3) == [("c", 9), ("a", 5), ("b", 5)]
    assert C.rank({"b": 5, "a": 5, "c": 9}, 1, "asc") == [("a", 5)]


def test_valid_orders_counts_only_completed_shipping_up_to_as_of(canon):
    assert sorted(C.valid_orders()["order_id"]) == ["o1", "o3", "o5", "o6", "o7", "o9"]
    assert sorted(C.valid_orders(FEB)["order_id"]) == ["o1"]


def test_period_and_fmt_answer(canon):
    assert C.period(MAR)[0].isoformat() == "2026-03-01"
    assert C.fmt_answer(3.0, "number") == {"type": "number", "answer": 3}
    assert C.fmt_answer(2.345, "percent") == {"type": "percent", "answer": 2.35}
    assert C.round_half_up(2.5) == 3 and C.round_half_up(0.125, 2) == 0.13
    with pytest.raises(ValueError):
        C.fmt_answer(1, "int")


def test_helper_doc_lists_every_helper_and_measure():
    d = C.helper_doc()
    assert all(f"`{f.__name__}(" in d for f in C.HELPERS) and "  - gross_profit" in d and "price_effect: date, n" in d and "tet(year)" in d


# ---- G2 v2 agent ----
GOOD = "```python\nr = metric('order_count', {'kind': 'month', 'month': '2026-03'})\nanswer = fmt_answer(r + len(valid_orders()) * 0, 'number')\n```"
BAD = "```python\nraise ValueError('boom')\n```"


def run_v2(split, tmp_path, fn, questions=QS[:1]):
    calls = []

    def stub(messages, qid, turn):
        calls.append((qid, turn, messages))
        return "<think>x</think>\n" + fn(turn)

    out = tmp_path / "samples.jsonl"
    F2.run(StubLLM(stub), questions, CANON, split, out, META, samples=1)
    return calls, read_jsonl(out)


def test_first_attempt_success_no_reask_and_sandbox_has_helpers(split, tmp_path):
    calls, rows = run_v2(split, tmp_path, lambda t: GOOD)
    assert [c[1] for c in calls] == [0]
    r = rows[0]
    assert r["status"] == "ok" and r["n_attempts"] == 1 and r["answer"] == {"type": "number", "answer": 5} and r["prompt_version"] == "g2-v5-evidence-review"
    assert r["attempts"][0]["status"] == "ok" and r["attempts"][0]["error_class"] is None
    assert {"model", "revision", "temperature", "seed_offset", "sampling"} <= set(r)
    sysm = calls[0][2][0]["content"]
    assert "HELPER LIBRARY" in sysm and "`rank(" in sysm and "SHARED RULES" in sysm and "at most 2 times" in sysm


def test_repair_reasks_with_traceback_and_previous_code(split, tmp_path):
    calls, rows = run_v2(split, tmp_path, lambda t: BAD if t == 0 else GOOD)
    assert [c[1] for c in calls] == [0, 1]
    m = calls[1][2]
    assert "raise ValueError('boom')" in m[-2]["content"] and "ValueError: boom" in m[-1]["content"] and "Traceback" in m[-1]["content"]
    r = rows[0]
    assert r["status"] == "ok" and r["n_attempts"] == 2 and r["attempts"][0]["error_class"] == "ValueError"


def test_repair_stops_after_two_retries(split, tmp_path):
    calls, rows = run_v2(split, tmp_path, lambda t: BAD)
    assert [c[1] for c in calls] == [0, 1, 2]
    assert rows[0]["status"] == "error" and rows[0]["n_attempts"] == 3 and rows[0]["answer"] is None


def test_no_answer_is_repaired(split, tmp_path):
    calls, rows = run_v2(split, tmp_path, lambda t: "```python\nx = 1\n```" if t == 0 else GOOD)
    assert "did not assign `answer`" in calls[1][2][-1]["content"] and rows[0]["attempts"][0]["error_class"] == "no_answer"


# ---- rule-hidden switch ----
def test_hidden_metric_fails_like_unknown_measure(canon):
    from datamate.exec.spec import SpecError
    with pytest.raises(SpecError) as unk:
        C.validate({"type": "number", "measure": "nope"})
    C.install({"AS_OF": AS_OF, "CALENDAR_PATH": None, "HIDDEN": ["revenue"]}, canon)
    try:
        with pytest.raises(SpecError) as e:
            C.metric("revenue", MAR)
        assert str(e.value) == str(unk.value).replace("'nope'", "'revenue'")
        assert C.metric("order_count", FEB) is not None
    finally:
        C.install({"AS_OF": AS_OF, "CALENDAR_PATH": None}, canon)
    assert C.metric("revenue", MAR) is not None


def test_helper_doc_omits_hidden_and_default_is_unchanged():
    assert "  - revenue" not in C.helper_doc(["revenue"]) and "  - order_count" in C.helper_doc(["revenue"])
    assert C.helper_doc(()) == C.helper_doc() and "  - revenue" in C.helper_doc()


def test_no_hide_prompt_equals_system_prompt_and_hide_changes_only_that_question(split, tmp_path):
    calls, _ = run_v2(split, tmp_path, lambda t: GOOD)
    assert calls[0][2][0]["content"] == F2.system_prompt("# Rulebook\nSHARED RULES\n")
    out = tmp_path / "h.jsonl"
    seen = {}
    stub = lambda m, q, t: (seen.setdefault((q, t), m[0]["content"]), "<think>x</think>\n" + GOOD)[1]
    F2.run(StubLLM(stub), QS[:1], CANON, split, out, META, samples=1, hide={QS[0]["id"]: ["order_count"]})
    assert "  - order_count" not in seen[QS[0]["id"], 0] and "  - revenue" in seen[QS[0]["id"], 0]
    r = read_jsonl(out)[0]
    assert r["hidden"] == ["order_count"] and r["status"] == "error" and r["attempts"][0]["error_class"] == "datamate.exec.spec.SpecError"
    assert read_jsonl(out.with_name("h.traj.jsonl"))[0]["hidden"] == ["order_count"]


def test_resume_refuses_rows_with_other_hide_map(split, tmp_path):
    out = tmp_path / "samples.jsonl"
    F2.run(StubLLM(lambda m, q, t: "<think>x</think>\n" + GOOD), QS[:1], CANON, split, out, META, samples=1, hide={QS[0]["id"]: ["revenue"]})
    with pytest.raises(ValueError, match="hide map"):
        F2.run(StubLLM(lambda m, q, t: GOOD), QS[:1], CANON, split, out, META, samples=1)
