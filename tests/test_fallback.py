"""G2 fallback agent: shared prefix, pass-through list, StubLLM end-to-end (sandbox sees `tables`), resume, A2/A3, seeds."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_exec import make_canon

from datamate import fallback as F
from datamate.llm import StubLLM
from datamate.parse.run import read_jsonl

META = {"model": "stub", "revision": None}
CODE = "```python\nn = int(len(tables['orders']))\nprint(sorted(tables))\nanswer = {'type': 'number', 'answer': n + (1 if %s else 0)}\n```"
PROBLEMS_B = [{"problem": "unclassified table", "file": "extra.xlsx", "sheet": "Sheet9", "roles": [], "columns": ["Mã", "Ghi chú lạ"]},
              {"problem": "unmapped README description", "file": "a.csv", "sheet": None, "column": "Zzz", "description": "cột lạ", "fallback_role": None},
              {"problem": "parse failure", "kind": "orders", "column": "x", "n": 1, "n_nonempty": 2, "examples": []}]


def canon_for(problems):
    c = make_canon()
    return {"tables": c["tables"], "readme": c["readme"], "problems": problems, "profile": {"data_end": "2026-03-31", "tables": {}}}


@pytest.fixture
def split(tmp_path):
    (tmp_path / "rulebook.md").write_text("# Rulebook\nSHARED RULES\n", encoding="utf-8")
    (tmp_path / "calendar.csv").write_text("date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n", encoding="utf-8")
    for b in ("bizA", "bizB"):
        d = tmp_path / "data" / b
        d.mkdir(parents=True)
        (d / "README.md").write_text(f"README of {b}\n", encoding="utf-8")
    return tmp_path


QS = [{"id": "q1", "business_id": "bizA", "question": "Có bao nhiêu đơn?", "as_of_date": "2026-03-18"},
      {"id": "q2", "business_id": "bizB", "question": "Đếm đơn", "as_of_date": "2026-03-18"}]
CANON = {"bizA": canon_for([]), "bizB": canon_for(PROBLEMS_B)}


def test_prefix_identical_across_businesses(split):
    sysm = F.system_prompt((split / "rulebook.md").read_text(encoding="utf-8"))
    ms = [F.messages(sysm, F.business_block(split / "data" / b, CANON[b]), "q", "2026-03-18") for b in ("bizA", "bizB")]
    assert ms[0][0]["content"].encode() == ms[1][0]["content"].encode()
    assert "SHARED RULES" in sysm and "tables" in sysm and "README of" not in sysm
    assert ms[0][1]["content"] != ms[1][1]["content"] and ms[0][1]["content"].startswith("=== BUSINESS README ===\nREADME of bizA")
    assert ms[0][1]["content"].endswith("Câu hỏi: q")


def test_passthrough_lists_unclassified_table_and_unmapped_column(split):
    block = F.business_block(split / "data" / "bizB", CANON["bizB"])
    pt = block.split("=== PASS-THROUGH")[1]
    assert "extra.xlsx" in pt and "Sheet9" in pt and "Ghi chú lạ" in pt and "cột lạ" in pt and "parse failure" not in pt
    assert "(none)" in F.business_block(split / "data" / "bizA", CANON["bizA"]).split("=== PASS-THROUGH")[1]
    dt = CANON["bizB"]["tables"]["orders"]["order_id"].dtype
    assert "- orders (9 rows): " in block and f"order_id {dt}" in block


def run_stub(split, out, fn=None, seed_offset=0, questions=QS):
    calls = []

    def stub(messages, qid, turn):
        calls.append((qid, turn))
        return fn(messages, qid, turn) if fn else "<think>x</think>\n" + CODE % ("False" if turn < 3 else "True")

    F.run(StubLLM(stub), questions, CANON, split, out, META, seed_offset=seed_offset)
    return calls


def test_end_to_end_three_rows_per_question_and_sandbox_sees_tables(split, tmp_path):
    out = tmp_path / "samples.jsonl"
    run_stub(split, out)
    rows = read_jsonl(out)
    assert sorted((r["id"], r["sample"]) for r in rows) == [(q, s) for q in ("q1", "q2") for s in (1, 2, 3)]
    r = rows[0]
    assert r["status"] == "ok" and r["answer"] == {"type": "number", "answer": 9} and r["prompt_version"] == "g2-v1"
    assert [x["answer"]["answer"] for x in rows[:3]] == [9, 9, 10]
    assert {"seed_offset", "model", "revision", "n_gen_tokens", "elapsed", "code", "error", "finish", "turns"} <= set(r)
    assert "tables['orders']" in r["code"]


def test_failures_are_recorded_not_hidden(split, tmp_path):
    out = tmp_path / "s.jsonl"
    bad = ["no code here", "```python\nraise ValueError('boom')\n```", "```python\nx = 1\n```"]
    run_stub(split, out, fn=lambda m, q, t: bad[t - 1], questions=QS[:1])
    st = [r["status"] for r in read_jsonl(out)]
    assert st == ["no_block", "error", "no_answer"]
    assert "boom" in read_jsonl(out)[1]["error"]


def test_resume_skips_done_samples(split, tmp_path):
    out = tmp_path / "s.jsonl"
    assert len(run_stub(split, out)) == 6
    assert run_stub(split, out) == []  # all done: no generation, no new rows
    assert len(read_jsonl(out)) == 6
    lines = out.read_text(encoding="utf-8").splitlines()
    out.write_text("\n".join(x for x in lines if json.loads(x)["sample"] != 2) + "\n", encoding="utf-8")
    assert sorted(run_stub(split, out)) == [("q1", 2), ("q2", 2)]
    assert len(read_jsonl(out)) == 6
    with pytest.raises(ValueError):
        run_stub(split, out, seed_offset=1)


def row(s, status, v=None):
    return {"sample": s, "status": status, "answer": None if v is None else {"type": "number", "answer": v}}


def test_a2_a3():
    n = lambda v: {"type": "number", "answer": v}
    assert F.a2([row(1, "ok", 5), row(2, "ok", 5), row(3, "ok", 7)]) == n(5)
    assert F.a3([row(1, "ok", 5), row(2, "ok", 5), row(3, "ok", 7)]) is None
    assert F.a3([row(1, "ok", 5), row(2, "ok", 5), row(3, "ok", 5)]) == n(5)
    assert F.a2([row(1, "ok", 5), row(2, "error"), row(3, "ok", 6)]) is None
    assert F.a2([row(1, "error"), row(2, "ok", 6), row(3, "ok", 6)]) == n(6)
    assert F.a3([row(1, "ok", 5), row(2, "ok", 5), row(3, "timeout")]) is None
    assert F.a2([row(1, "ok", 1), row(2, "ok", 2), row(3, "ok", 3)]) is None


def test_seeds_differ_by_offset_and_sample(split, tmp_path):
    s = {F.seed_for("q1", smp, off) for smp in (1, 2, 3) for off in (0, 1)}
    assert len(s) == 6 and F.seed_for("q1", 1, 0) == F.seed_for("q1", 1, 0) and F.seed_for("q2", 1, 0) != F.seed_for("q1", 1, 0)
    seeds = {}
    for off in (0, 1):
        seeds[off] = []

        class Rec(StubLLM):
            def generate(self, reqs, off=off):
                seeds[off] += [(r.qid, r.turn, r.seed) for r in reqs]
                return super().generate(reqs)

        F.run(Rec(lambda m, q, t: "x"), QS[:1], CANON, split, tmp_path / f"s{off}.jsonl", META, seed_offset=off)
    assert len(seeds[0]) == 3 and [x[2] for x in seeds[0]] != [x[2] for x in seeds[1]]
    assert [x[2] for x in seeds[0]] == [F.seed_for("q1", s, 0) for s in (1, 2, 3)]
