"""scripts/c_submit.py on tiny hand-made rows: R1 vote, each abstain reason, order, validation."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import c_submit as C

from datamate import guard as G

RB = G.parse_rulebook("# T\n\n## 3. Xếp hạng\n| Luật | Mặc định |\n|---|---|\n| Khách sộp nhất | tiền nhiều |\n")
SPEC = {"type": "number", "measure": "revenue", "period": {"kind": "today"}}


def Q(i, text="doanh thu hôm nay", biz="b1"):
    return {"id": i, "business_id": biz, "question": text, "as_of_date": "2025-01-01"}


def S(i, n, ans, status="ok", spec=SPEC):
    return {"id": i, "sample": n, "arm": "P-main", "status": status, "answer": ans, "spec": spec, "error": ""}


def num(x):
    return {"type": "number", "answer": x}


@pytest.fixture(autouse=True)
def no_g0_by_default(monkeypatch):
    monkeypatch.setattr(C.G, "guard", lambda spec, rb: ["S :: r"] if spec.get("bad") else [])


def run(questions, rows, broken=()):
    by = {}
    for r in rows:
        by.setdefault(r["id"], []).append(r)
    return C.build(questions, by, RB, set(broken))


def test_vote_reasons_order():
    qs = [Q("q1"), Q("q2"), Q("q3"), Q("q4"), Q("q5", biz="bad"), Q("q6", "Khách sộp nhất tháng 9?"), Q("q7"), Q("q8")]
    rows = [S("q1", 1, num(5)), S("q1", 2, num(5)), S("q1", 3, num(9)),
            S("q2", 1, num(1)), S("q2", 2, num(2)),
            S("q3", 1, None, "exec_error"),
            S("q5", 1, num(5)), S("q5", 2, num(5)),
            S("q6", 1, num(5)), S("q6", 2, num(5)),
            S("q7", 1, num(5), spec={**SPEC, "bad": 1}), S("q7", 2, num(5), spec={**SPEC, "bad": 1}),
            S("q8", 1, {"type": "unanswerable", "answer": "x"}), S("q8", 2, {"type": "unanswerable", "answer": "x"})]
    lines, log = run(qs, rows, broken=["bad"])
    assert [x["id"] for x in lines] == [q["id"] for q in qs]
    assert lines[0] == {"id": "q1", "type": "number", "answer": 5}
    assert [x["reason"] for x in log] == [None, "r1_disagree", "no_exec", "no_exec", "broken_biz",
                                          "term:3. Xếp hạng :: Khách sộp nhất", "g0:S :: r", None]
    assert lines[7] == {"id": "q8", "type": "unanswerable"}


def test_invalid_answer_raises(monkeypatch):
    monkeypatch.setattr(C, "validate_answer", lambda a: "boom")
    rows = [S("q1", 1, num(3)), S("q1", 2, num(3))]
    with pytest.raises(ValueError, match="invalid executor answer"):
        run([Q("q1")], rows)


def test_norm_flags_abstain():  # S9
    qs = [Q("q1", biz="part"), Q("q2", biz="miss"), Q("q3", biz="miss"), Q("q4")]
    un = {"type": "unanswerable", "answer": "x"}
    rows = [S("q1", 1, num(5)), S("q1", 2, num(5)), S("q2", 1, un), S("q2", 2, un),
            S("q3", 1, num(7)), S("q3", 2, num(7)), S("q4", 1, un), S("q4", 2, un)]
    by = {}
    for r in rows:
        by.setdefault(r["id"], []).append(r)
    lines, log = C.build(qs, by, RB, set(), {"part": "partial", "miss": "missing"})
    assert [x["reason"] for x in log] == ["norm_partial", "norm_unans", None, None]
    assert lines[2] == {"id": "q3", "type": "number", "answer": 7}


def test_confirm_cross_model():  # W3: answer only when the independent model's first executed sample agrees
    qs = [Q("q1"), Q("q2"), Q("q3"), Q("q4")]
    rows = [S(q, n, num(5)) for q in ("q1", "q2", "q3", "q4") for n in (1, 2)]
    by = {}
    for r in rows:
        by.setdefault(r["id"], []).append(r)
    lines, log = C.build(qs, by, RB, set(), None, {"q1": num(5), "q2": num(6), "q3": None})
    assert [x["reason"] for x in log] == [None, "x_disagree", "x_missing", "x_missing"]
    assert lines[0] == {"id": "q1", "type": "number", "answer": 5}


def a1_run(rows, text="doanh thu hôm nay"):
    by = {}
    for r in rows:
        by.setdefault(r["id"], []).append(r)
    return C.build([Q("q", text)], by, RB)


def ex(vals, **kw):
    return [S("q", 4 + k, num(v), **kw) for k, v in enumerate(vals)]


def test_a1_rescues_only_r1_abstains():
    # answered question: extras change nothing (even ones that would outvote R1)
    lines, log = a1_run([S("q", 1, num(5)), S("q", 2, num(5)), S("q", 3, num(9))] + ex([9, 9, 9, 9]))
    assert lines[0]["answer"] == 5 and log[0] == {"id": "q", "status": "answered", "reason": None, "a1": False, "d1": False}
    # r1_disagree and no_exec are rescued
    lines, log = a1_run([S("q", 1, num(5)), S("q", 2, num(6))] + ex([7, 7, 8, 9]))
    assert lines[0]["answer"] == 7 and log[0]["a1"] is True
    lines, log = a1_run([S("q", 1, None, "exec_error")] + ex([7, 7, 8, 9]))
    assert lines[0]["answer"] == 7 and log[0]["a1"] is True


def test_a1_tie_and_incomplete_extras_abstain():
    base = [S("q", 1, num(5)), S("q", 2, num(6))]
    assert a1_run(base + ex([5, 6, 6, 5]))[1][0]["reason"] == "r1_disagree"  # 2-2 tie
    assert a1_run(base + ex([6, 6, 6]))[1][0]["reason"] == "r1_disagree"  # 3 extras: deadline cut
    assert a1_run([S("q", 1, None, "exec_error")] + ex([6, 6, 6]))[1][0]["reason"] == "no_exec"
    assert a1_run([S("q", 1, None, "exec_error")] + ex([5, 6, 7, 8]))[1][0]["reason"] == "no_exec"


def test_a1_answer_still_guarded():
    base = [S("q", 1, num(5)), S("q", 2, num(6))]
    assert a1_run(base + ex([7, 7, 8, 9], spec={**SPEC, "bad": 1}))[1][0]["reason"] == "g0:S :: r"
    assert a1_run(base + ex([7, 7, 8, 9]), "Khách sộp nhất tháng 9?")[1][0]["reason"].startswith("term:")
    # g0 inspects the lowest-numbered ok sample that agrees with the A1 answer
    rows = [S("q", 1, num(7), spec={**SPEC, "bad": 1}), S("q", 2, num(6))] + ex([7, 7, 8, 9])
    assert a1_run(rows)[1][0]["reason"] == "g0:S :: r"


def test_unans_rules_and_subjective():
    U = {"type": "unanswerable", "answer": "x"}
    name = {"type": "unanswerable", "reason": "Item 'X' not found in data"}
    field = {"type": "unanswerable", "reason": "no gender information"}
    qs = [Q("a"), Q("b"), Q("c"), Q("d"), Q("e", "ai nhiệt tình nhất", biz="r"), Q("f", "ai nhiệt tình nhất"), Q("g")]
    rows = [S("a", n, U, spec=name) for n in (1, 2)] + [S("b", n, U, spec=field) for n in (1, 2)] + [S("c", n, U) for n in (1, 2)] \
        + [S("d", n, U) for n in (1, 2)] + [S("g", n, num(1)) for n in (1, 2)]
    by = {}
    for r in rows:
        by.setdefault(r["id"], []).append(r)
    cov = {"b1": {"cov": False, "rated": False}, "r": {"cov": False, "rated": True}}
    _, log = C.build(qs[:2] + [qs[4], qs[5]], by, RB, cov=cov)
    assert [x["reason"] for x in log] == ["unans_name", None, "no_exec", None]
    _, log = C.build([qs[6]], by, RB, cov={"b1": {"cov": True}})
    assert log[0]["reason"] is None  # rule B ignores executor answers that are not unanswerable
    spec = {"type": "number", "measure": "revenue"}
    by["c"] = [S("c", n, U, spec=spec) for n in (1, 2)]
    _, log = C.build([qs[2]], by, RB, cov={"b1": {"cov": True}})
    assert log[0]["reason"] == "unans_cov"
    _, log = C.build([qs[2]], by, RB, cov={"b1": {"cov": False}})
    assert log[0]["reason"] is None


def test_d1_reparse_vote_only_when_r1_and_a1_abstain():
    dead = [S("q", n, None, "unsupported") for n in range(1, 8)]
    rp = lambda *v: [S("q", 8 + k, num(x)) for k, x in enumerate(v)]
    lines, log = a1_run(dead + rp(7, 7, 8))
    assert lines[0]["answer"] == 7 and log[0] == {"id": "q", "status": "answered", "reason": None, "a1": False, "d1": True}
    assert a1_run(dead + rp(7, 8, 9))[1][0]["reason"] == "no_exec"  # no two agree: abstain keeps the original reason
    assert a1_run(dead)[1][0]["reason"] == "no_exec"
    # A1 looks at samples <= 7 only: 8-10 do not break its [4..7] check nor join its vote
    base = [S("q", 1, num(5)), S("q", 2, num(6))]
    lines, log = a1_run(base + ex([7, 7, 8, 9]) + rp(9, 9, 9))
    assert lines[0]["answer"] == 7 and log[0]["a1"] is True and log[0]["d1"] is False
    lines, log = a1_run(base + ex([5, 6, 6, 5]) + rp(9, 9, 9))  # 2-2 tie in 1-7: A1 abstains, D1 answers
    assert lines[0]["answer"] == 9 and log[0]["d1"] is True
    # R1 answered: re-parse rows change nothing
    assert a1_run([S("q", 1, num(5)), S("q", 2, num(5))] + rp(9, 9))[0][0]["answer"] == 5


def test_d1_answer_is_guarded():
    bad = {**SPEC, "bad": 1}
    dead = [S("q", n, None, "unsupported") for n in range(1, 8)]
    rows = dead + [S("q", 8, num(7), spec=bad), S("q", 9, num(7), spec=bad)]
    _, log = a1_run(rows)
    assert log[0]["reason"] == "g0:S :: r"

