import collections
import json

from datamate import route as RT


def qs(biz, n, start=0):
    return [{"id": f"{biz}_{i}", "business_id": biz} for i in range(start, start + n)]


def test_unfamiliar_business_from_c7_unanswerable_rate():
    q = qs("a", 10) + qs("b", 10)
    lines = [{"id": x["id"], "type": "number", "answer": 1} for x in q]
    for i in range(4):  # 40 % unanswerable in b, 10 % in a (a train business reaches 10.9 % with abstentions)
        lines[10 + i] = {"id": f"b_{i}", "type": "unanswerable", "reason": "x"}
    lines[0] = {"id": "a_0", "type": "unanswerable", "reason": "x"}
    fam = RT.familiarity(lines, q, {x["id"] for x in q})
    assert not fam["a"]["unfamiliar"] and fam["b"]["unfamiliar"] and fam["b"]["unanswerable"] == 0.4
    assert not RT.familiarity(lines, q, {"b_0", "b_1", "b_2"})["b"]["unfamiliar"]  # too few parsed questions: no verdict


def test_queue_order_and_sources():
    q = qs("a", 3) + qs("b", 6)
    lines = [{"id": x["id"], "type": "number", "answer": 1} for x in q]
    lines[1] = {"id": "a_1", "type": "abstain"}
    for i in (1, 4):
        lines[3 + i] = {"id": f"b_{i}", "type": "unanswerable", "reason": "x"}
    specs = {"a_2": {"type": "number", "measure": "raw", "args": {}}}
    fam = RT.familiarity(lines, q, {x["id"] for x in q}, specs)
    queue = RT.to_loop(lines, q, fam, specs)
    assert [x["id"] for x in queue] == ["a_1", "b_1", "b_4", "b_0", "b_2", "b_3", "b_5", "a_2"]
    assert collections.Counter(x["why"] for x in queue) == {"abstain": 1, "unanswerable": 2, "unfamiliar": 4, "raw": 1}
    assert RT.source(None, "unanswerable") == "abstain" and RT.source(None, "unfamiliar") == "c7"
    assert RT.source(None, "unanswerable", loop_ran=False) == "c7"
    assert RT.source({"answer": None}, "raw") == "c7"
    assert RT.source({"answer": {"type": "number", "answer": 2}}, "unfamiliar") == "loop"


def test_unfamiliar_c7_unanswerable_is_withheld_until_the_loop_decides(tmp_path):
    from datamate.submit_c7 import _with_loop
    (tmp_path / "work" / "loop").mkdir(parents=True)
    (tmp_path / "logs").mkdir()
    lines = [{"id": "q1", "type": "number", "answer": 5}, {"id": "q2", "type": "unanswerable", "reason": "x"}]
    counts = collections.Counter(answer=1, unanswerable=1)
    why = {"q1": "unfamiliar", "q2": "unanswerable"}
    out = _with_loop(tmp_path, [dict(x) for x in lines], counts, why)
    assert out == [lines[0], {"id": "q2", "type": "abstain"}]
    assert json.loads((tmp_path / "logs" / "q2.json").read_text())["c7_answer"] == lines[1]
    (tmp_path / "work" / "loop" / "decisions.json").write_text(json.dumps({"q1": {"answer": {"type": "number", "answer": 4}},
                                                                           "q2": {"answer": {"type": "number", "answer": 3}}}))
    out = _with_loop(tmp_path, [dict(x) for x in lines], collections.Counter(), why)
    assert out == [{"id": "q1", "type": "number", "answer": 4}, {"id": "q2", "type": "number", "answer": 3}]
