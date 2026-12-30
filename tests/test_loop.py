import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_fallback import CANON, QS

from datamate import loop as LP
from datamate.llm import StubLLM

LOOK = "<think>look</think>\n```python\nprint(len(tables['orders']))\n```"
ANSWER = "<think>ok</think>\n```python\nanswer = {'type': 'number', 'answer': int(len(tables['orders']))}\n```"


@pytest.fixture
def split(tmp_path):
    (tmp_path / "rulebook.md").write_text("# Rulebook\nSHARED RULES\n", encoding="utf-8")
    (tmp_path / "calendar.csv").write_text("date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n", encoding="utf-8")
    for b in ("bizA", "bizB"):
        (tmp_path / "data" / b).mkdir(parents=True)
        (tmp_path / "data" / b / "README.md").write_text(f"README of {b}\n", encoding="utf-8")
    return tmp_path


def by_step(*replies, log=None):
    """Reply number `turn` (the step) of every run; log gets (qid, step, seed)."""
    def fn(m, qid, turn):
        if log is not None:
            log.append((qid, turn))
        return replies[min(turn, len(replies) - 1)]
    return StubLLM(fn)


def journal(work, qid):
    return [json.loads(x) for x in (work / f"{qid}.jsonl").read_text(encoding="utf-8").splitlines()]


def test_inspect_then_answer_and_two_runs_agree(split, tmp_path):
    work = tmp_path / "loop"
    res = LP.solve(by_step(LOOK, ANSWER), QS[:1], CANON, split, work, deadline=1e18)
    n = len(CANON["bizA"]["tables"]["orders"])
    assert {k: res["q1"][k] for k in ("answer", "votes", "runs")} == {"answer": {"type": "number", "answer": n}, "votes": [2], "runs": 2}
    assert "len(tables['orders'])" in res["q1"]["code"]
    rows = journal(work, "q1")
    assert rows[0]["meta"]["version"] == LP.VERSION
    assert [(r["run"], r["step"], r["kind"]) for r in rows[1:] if r["run"] == 0] == [
        (0, 0, "model"), (0, 0, "exec"), (0, 1, "model"), (0, 1, "exec"), (0, 1, "final")]


def test_window_admits_the_next_question_only_when_one_leaves(split, tmp_path):
    calls = []
    res = LP.solve(by_step(LOOK, ANSWER, log=calls), QS[:2], CANON, split, tmp_path / "loop", deadline=1e18, window=1)
    order = [qid for qid, _ in calls]
    assert res["q1"]["runs"] == 2 and order.index("q2") > len(order) - 1 - order[::-1].index("q1")  # q2 starts after q1 ends
    calls = []
    LP.solve(by_step(LOOK, ANSWER, log=calls), QS[:2], CANON, split, tmp_path / "loop2", deadline=1e18)
    assert [qid for qid, _ in calls][:4] == ["q1", "q1", "q2", "q2"]  # no window: every question live from the first round


def test_answer_without_earlier_inspection_is_gated(split, tmp_path):
    work = tmp_path / "loop"
    res = LP.solve(by_step(ANSWER), QS[:1], CANON, split, work, deadline=1e18, max_runs=2)
    rows = journal(work, "q1")
    ex = [r for r in rows[1:] if r["run"] == 0 and r["kind"] == "exec"]
    assert ex[0]["status"] == "ok" and "final" in [r["kind"] for r in rows[1:]]
    # the first block assigned an answer without printing anything: gated, never accepted (nothing was printed later either)
    assert res["q1"]["answer"] is None and [r["status"] for r in rows if r.get("kind") == "final"] == ["max_steps", "max_steps"]


def test_disagreement_adds_runs_until_a_majority(split, tmp_path):
    seen = []
    n = len(CANON["bizA"]["tables"]["orders"])
    wrong = ANSWER.replace("int(len(tables['orders']))", "999")

    def fn(m, qid, turn):
        seen.append(turn)
        if turn == 0:
            return LOOK
        return wrong if seen.count(1) == 2 else ANSWER  # the second step-1 call (run 1) disagrees; runs 0 and 2 agree
    res = LP.solve(StubLLM(fn), QS[:1], CANON, split, tmp_path / "loop", deadline=1e18)
    assert res["q1"]["answer"] == {"type": "number", "answer": n} and res["q1"]["votes"] == [2, 1] and res["q1"]["runs"] == 3


def test_resume_reexecutes_a_reply_without_execution_and_skips_finished_steps(split, tmp_path):
    work = tmp_path / "loop"
    LP.solve(by_step(LOOK, ANSWER), QS[:1], CANON, split, work, deadline=1e18)
    rows = journal(work, "q1")
    # simulate a kill right after run 1's step-1 reply was journaled
    cut = next(i for i, r in enumerate(rows) if r.get("run") == 1 and r.get("kind") == "model" and r["step"] == 1) + 1
    keep = [r for r in rows[:cut]] + [r for r in rows[cut:] if r.get("run") == 0]
    (work / "q1.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep), encoding="utf-8")
    calls = []
    res = LP.solve(by_step(LOOK, ANSWER, log=calls), QS[:1], CANON, split, work, deadline=1e18)
    assert calls == []  # the pending reply is executed, no model call repeated
    assert res["q1"]["votes"] == [2]
    rows2 = journal(work, "q1")
    assert [r["kind"] for r in rows2[len(keep):]] == ["exec", "final"]


def test_journal_of_another_setup_is_refused(split, tmp_path):
    work = tmp_path / "loop"
    LP.solve(by_step(LOOK, ANSWER), QS[:1], CANON, split, work, deadline=1e18)
    with pytest.raises(ValueError, match="another loop setup"):
        LP.solve(by_step(LOOK, ANSWER), QS[:1], CANON, split, work, deadline=1e18, hide={"q1": ["revenue"]})


def test_past_deadline_runs_nothing(split, tmp_path):
    calls = []
    res = LP.solve(by_step(LOOK, ANSWER, log=calls), QS[:1], CANON, split, tmp_path / "loop", deadline=0)
    assert calls == [] and res["q1"]["answer"] is None


def test_system_prompt_has_step_rules_and_no_one_block_rule():
    s = LP.system_prompt("RB")
    assert "HOW THIS SESSION WORKS" in s and "at most 2 times" not in s and "RB" in s
    assert "SMALL-BUSINESS BOOKS" in s and s.index("SMALL-BUSINESS BOOKS") > s.index("RB")


def test_loop_decisions_fill_only_routed_questions(tmp_path):
    import collections

    from datamate.submit_c7 import _with_loop
    (tmp_path / "work" / "loop").mkdir(parents=True)
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "q1.json").write_text(json.dumps({"id": "q1", "elapsed_ms": 2000}), encoding="utf-8")
    dec = {"q1": {"answer": {"type": "number", "answer": 7}, "votes": [2], "runs": 2, "code": "answer = 7", "seconds": 3.0},
           "q2": {"answer": {"type": "number", "answer": 9}, "votes": [2], "runs": 2, "code": "x", "seconds": 1.0},
           "q3": {"answer": None, "votes": [1, 1], "runs": 6, "code": None, "seconds": 9.0}}
    (tmp_path / "work" / "loop" / "decisions.json").write_text(json.dumps(dec), encoding="utf-8")
    lines = [{"id": "q1", "type": "abstain"}, {"id": "q2", "type": "number", "answer": 5}, {"id": "q3", "type": "abstain"}]
    counts = collections.Counter(abstain=2, answer=1)
    out = _with_loop(tmp_path, lines, counts, {"q1": "abstain", "q3": "abstain"})
    assert out == [{"id": "q1", "type": "number", "answer": 7}, {"id": "q2", "type": "number", "answer": 5}, {"id": "q3", "type": "abstain"}]
    log = json.loads((tmp_path / "logs" / "q1.json").read_text(encoding="utf-8"))
    assert log["code"] == "answer = 7" and log["elapsed_ms"] == 5000 and log["loop"]["journal"] == "work/loop/q1.jsonl"
    assert counts == {"abstain": 1, "answer": 1, "loop_answer": 1}


@pytest.mark.parametrize("ans,target,want", [
    ({"type": "number", "answer": 92896.55}, None, {"type": "number", "answer": 92897}),
    ({"type": "number", "answer": 18.6}, None, {"type": "number", "answer": 18.6}),
    ({"type": "number", "answer": 12.0}, None, {"type": "number", "answer": 12}),
    ({"type": "string", "answer": "75 bình"}, "number", {"type": "number", "answer": 75}),
    ({"type": "string", "answer": "75 bình"}, "string", {"type": "string", "answer": "75 bình"}),
    ({"type": "string", "answer": "7 Up 330ml"}, "number", {"type": "string", "answer": "7 Up 330ml"}),
    ({"type": "percent", "answer": 2.4049}, None, {"type": "percent", "answer": 2.4}),
    ({"type": "percent", "answer": 1.005}, None, {"type": "percent", "answer": 1.01}),
])
def test_format_answer_follows_rulebook_section_9(ans, target, want):
    assert LP.format_answer(ans, target) == want
