import json
import unicodedata
from pathlib import Path

import pytest

from datamate.score import normalize_text, score_files, score_one

ANS = Path(__file__).resolve().parents[1] / "data/train/answers.jsonl"
QS = ANS.with_name("questions.jsonl")


def ref(type_, answer, alias=()):
    return {"id": "q", "type": type_, "answer": answer, "alias": list(alias)}


def pred(type_, answer, **kw):
    return {"id": "q", "type": type_, "answer": answer, **kw}


def test_normalize():
    assert normalize_text("STING-dâu  330ml!") == normalize_text("Sting dâu 330ml") == "sting dâu 330ml"
    assert normalize_text("Sting dầu") != normalize_text("Sting dâu")
    nfd = unicodedata.normalize("NFD", "Cà phê")
    assert normalize_text(nfd) == "cà phê"
    assert normalize_text(" a\t\nb ") == "a b"


def test_number():
    r = ref("number", 4820000)
    assert score_one(pred("number", 4820000), r) == 1
    assert score_one(pred("number", 4820000.0000001), r) == 1
    assert score_one(pred("number", 4820001), r) == -1
    assert score_one(pred("number", "4820000"), r) == -1
    assert score_one(pred("number", True), ref("number", 1)) == -1
    assert score_one(pred("percent", 4820000), r) == -1


def test_percent():
    r = ref("percent", -12.45)
    assert score_one(pred("percent", -12.454), r) == 1
    assert score_one(pred("percent", -12.456), r) == -1
    assert score_one(pred("percent", 12.45), r) == -1
    assert score_one(pred("percent", "-12.45"), r) == -1
    assert score_one(pred("percent", True), ref("percent", 1.0)) == -1


def test_string():
    r = ref("string", "Sting dâu 330ml", ["SP0042"])
    assert score_one(pred("string", "STING-dâu  330ml!"), r) == 1
    assert score_one(pred("string", "Sting dầu 330ml"), r) == -1
    assert score_one(pred("string", "sp0042"), r) == 1
    assert score_one(pred("string", unicodedata.normalize("NFD", "Sting dâu 330ml")), r) == 1
    assert score_one(pred("string", 5), r) == -1


def test_date_boolean():
    assert score_one(pred("date", "2026-05"), ref("date", "2026-05")) == 1
    assert score_one(pred("date", "2026-05-01"), ref("date", "2026-05")) == -1
    assert score_one(pred("boolean", True), ref("boolean", True)) == 1
    assert score_one(pred("boolean", False), ref("boolean", True)) == -1
    assert score_one(pred("boolean", 1), ref("boolean", True)) == -1


def test_list():
    r = ref("list", ["Cà phê sữa (M)", "Trà đào cam sả (M)"], [["SP0003"], ["SP0017"]])
    assert score_one(pred("list", ["ca phe", "x"]), r) == -1
    assert score_one(pred("list", ["Cà phê sữa M", "sp0017"]), r) == 1
    assert score_one(pred("list", ["sp0017", "SP0003"]), r) == -1
    assert score_one(pred("list", ["Cà phê sữa M"]), r) == -1
    assert score_one(pred("list", "Cà phê sữa M"), r) == -1
    one = ref("list", [5])
    assert score_one(pred("list", [5]), one) == 1
    assert score_one(pred("list", 5), one) == -1
    assert score_one(pred("list", ["5"]), one) == -1
    assert score_one(pred("list", [1, 2.5]), ref("list", [1, 2.5], [])) == 1


T = {"columns": ["khach_hang", "so_tien_no"], "rows": [["Lưu Hà An", 90000], ["B", 5]]}
TA = [["KH0056", "Luu Ha An"], []]


def test_table():
    r = ref("table", T, TA)
    ok = pred("table", {"columns": ["khach_hang", "so_tien_no"], "rows": [["kh0056", 90000], ["b", 5]]})
    assert score_one(ok, r) == 1
    swapped = pred("table", {"columns": ["so_tien_no", "khach_hang"], "rows": [[5, "B"], [90000, "Lưu Hà An"]]})
    assert score_one(swapped, r) == 1
    renamed = pred("table", {"columns": ["ten", "no"], "rows": [["B", 5], ["Lưu Hà An", 90000]]})
    assert score_one(renamed, r) == 1
    assert score_one(pred("table", {"columns": ["ten"], "rows": [["B"]]}), r) == -1
    wrong = pred("table", {"columns": ["khach_hang", "so_tien_no"], "rows": [["B", 5], ["Lưu Hà An", 1]]})
    assert score_one(wrong, r) == -1
    short = pred("table", {"columns": ["khach_hang", "so_tien_no"], "rows": [["B", 5]]})
    assert score_one(short, r) == -1
    assert score_one(pred("table", [["B", 5]]), r) == -1


def test_table_needs_real_matching():
    # greedy: pred row "a" takes ref row 0 (alias "a"), leaving "x" with nothing; valid: a->row1, x->row0
    r = ref("table", {"columns": ["n", "v"], "rows": [["p", 1], ["q", 1]]}, [["a", "x"], ["a"]])
    p = pred("table", {"columns": ["n", "v"], "rows": [["a", 1], ["x", 1]]})
    assert score_one(p, r) == 1


def test_unanswerable_and_abstain():
    u = ref("unanswerable", None)
    assert score_one(pred("unanswerable", None), u) == 1
    assert score_one(pred("number", 3), u) == -1
    assert score_one(pred("unanswerable", None), ref("number", 3)) == -1
    assert score_one({"id": "q", "type": "abstain"}, u) == 0
    assert score_one(None, u) == 0
    assert score_one(pred("number", 3, reason=7), ref("number", 3)) == 0
    assert score_one(pred("number", 3, reason="ok"), ref("number", 3)) == 1


def write(path, rows):
    path.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in rows) + "\n")


def test_score_files_small(tmp_path):
    refs = [ref("number", 1) | {"id": "a"}, ref("number", 2) | {"id": "b"}, ref("number", 3) | {"id": "c"}]
    write(tmp_path / "ans.jsonl", refs)
    write(tmp_path / "q.jsonl", [{"id": i, "business_id": "biz1" if i != "c" else "biz2"} for i in "abc"])
    write(tmp_path / "sub.jsonl", [
        pred("number", 1) | {"id": "a"},
        pred("number", 9) | {"id": "a"},  # duplicate, ignored
        pred("number", 9) | {"id": "b"},
        "not json",
        pred("number", 1) | {"id": "zzz"},
    ])
    s = score_files(tmp_path / "sub.jsonl", tmp_path / "ans.jsonl", tmp_path / "q.jsonl")
    assert (s["n"], s["correct"], s["wrong"], s["abstain"]) == (3, 1, 1, 1)
    assert s["pa"] == 0.0 and s["accuracy"] == pytest.approx(1 / 3)
    assert s["unknown_ids"] == 1 and s["duplicate_ids"] == 1
    assert s["per_question"] == {"a": 1, "b": -1, "c": 0}
    assert s["by_type"]["number"]["n"] == 3
    assert s["by_business"]["biz1"]["pa"] == 0.0


@pytest.mark.skipif(not ANS.exists(), reason="real data absent")
def test_golden(tmp_path):
    rows = [json.loads(line) for line in ANS.read_text().splitlines() if line.strip()]
    sub = [{"id": r["id"], "type": r["type"]} if r["type"] == "unanswerable"
           else {"id": r["id"], "type": r["type"], "answer": r["answer"]} for r in rows]
    write(tmp_path / "sub.jsonl", sub)
    s = score_files(tmp_path / "sub.jsonl", ANS, QS)
    assert s["n"] == 3000 and s["pa"] == 1.0
    write(tmp_path / "abs.jsonl", [{"id": r["id"], "type": "abstain"} for r in rows])
    assert score_files(tmp_path / "abs.jsonl", ANS)["pa"] == 0.0


def test_number_vs_malformed_reference_is_wrong_not_crash():
    # agree() scores one model sample against another; the "reference" may be malformed
    assert score_one({"type": "number", "answer": 5}, {"type": "number", "answer": [5]}) == -1


@pytest.mark.parametrize("t,ref", [("percent", {"x": 1}), ("list", 3)])
def test_percent_and_list_vs_malformed_reference_are_wrong_not_crash(t, ref):
    pred = 5.0 if t == "percent" else [5]
    assert score_one({"type": t, "answer": pred}, {"type": t, "answer": ref}) == -1


def test_normalize_missing_and_numbers():
    assert normalize_text(float("nan")) == "" and normalize_text(None) == ""
    assert normalize_text(1500) == "1500" and normalize_text(2.5) == "2 5"
