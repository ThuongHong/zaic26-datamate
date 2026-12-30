from test_exec import make_canon

from datamate.parse.question_contract import extract_contract
from datamate.parse.semantic_guard import validated_vote

Q, AS_OF = "Tháng 3/2026 doanh thu bao nhiêu?", "2026-03-19"
REV = {"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2026-03"}}
QTY = {"type": "number", "measure": "qty", "period": {"kind": "month", "month": "2026-03"}}


def vote(*cands):
    c = make_canon()
    rows = [{"sample": i + 1, "spec": spec, "status": "ok", "answer": None, **({"draft": True} if draft else {})}
            for i, (spec, draft) in enumerate(cands)]
    return validated_vote(rows, extract_contract(Q, AS_OF, c), c, Q, AS_OF)


def test_drafts_never_outvote_finished_replies():
    ans, meta = vote((REV, False), (QTY, True), (QTY, True))
    assert meta["decision"] == "valid_majority" and meta["winning_votes"] == 1
    assert [a["selection"] for a in meta["candidates"]] == ["selected", "execution_rejected", "execution_rejected"]


def test_drafts_alone_need_two_agreeing_votes():
    assert vote((REV, True))[1]["decision"] == "draft_single_vote"
    ans, meta = vote((REV, True), (REV, True))
    assert meta["decision"] == "valid_majority" and meta["winning_votes"] == 2 and ans["type"] == "number"


def test_draft_backs_a_finished_answer_as_half_vote():
    # 1-1 tie between finished replies; a draft agreeing with the later one breaks it (half vote), not the sample order
    ans, meta = vote((QTY, False), (REV, False), (REV, True))
    assert meta["decision"] == "valid_majority" and ans == vote((REV, False))[0]
    assert [a["selection"] for a in meta["candidates"]] == ["lost_vote", "selected", "selected"]


def test_half_votes_never_beat_a_finished_majority():
    ans, meta = vote((QTY, False), (QTY, False), (REV, False), (REV, True), (REV, True))
    assert ans == vote((QTY, False))[0]
