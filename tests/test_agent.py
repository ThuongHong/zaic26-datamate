import json
import sqlite3

import pytest

from datamate import predict
from datamate.agent import solve, split_think
from datamate.llm import StubLLM
from datamate.prompt import preview, system_prompt, user_prompt
from datamate.sandbox import run_code

CFG = {"max_turns": 3}


@pytest.fixture
def split(tmp_path):
    s = tmp_path / "split"
    (s / "data" / "biz_1").mkdir(parents=True)
    (s / "data" / "biz_1" / "sales.csv").write_text("item,qty\na,3\nb,4\n", encoding="utf-8")
    (s / "data" / "biz_1" / "README.md").write_text("Shop one.", encoding="utf-8")
    (s / "rulebook.md").write_text("RULES", encoding="utf-8")
    (s / "calendar.csv").write_text("date,weekday\n2025-01-01,3\n", encoding="utf-8")
    (s / "answers.jsonl").mkdir()  # opening it raises IsADirectoryError
    qs = [{"id": f"q{i}", "business_id": "biz_1", "question": "tong so luong?", "as_of_date": "2025-01-02"}
          for i in range(3)]
    (s / "questions.jsonl").write_text("\n".join(json.dumps(q) for q in qs), encoding="utf-8")
    return s


def tasks_of(split, ids=None):
    return predict.build_tasks(split, ids)


def run(split, fn, cfg=CFG):
    done = []
    solve(tasks_of(split), StubLLM(fn), cfg, done.append)
    return {r["id"]: r for r in done}


ORACLE = "```python\nimport pandas as pd\nanswer = {'type': 'number', 'answer': int(pd.read_csv(DATA_DIR / 'sales.csv').qty.sum())}\n```"


def test_oracle_all_correct(split):
    res = run(split, lambda m, q, t: ORACLE)
    assert len(res) == 3
    assert all(r["status"] == "answered" and r["answer"] == {"type": "number", "answer": 7} for r in res.values())


def test_error_fed_back_then_fixed(split):
    seen = {}

    def fn(messages, qid, turn):
        seen[(qid, turn)] = messages
        return "```python\nraise ValueError('boom42')\n```" if turn == 0 else ORACLE

    res = run(split, fn)
    r = res["q0"]
    assert r["status"] == "answered" and len(r["turns"]) == 2 and r["answer"]["answer"] == 7
    assert r["turns"][0]["exec_status"] == "error" and "boom42" in seen[("q0", 1)][-1]["content"]


def test_never_answers_abstains(split):
    res = run(split, lambda m, q, t: "```python\nx = 1\n```")
    assert all(r["status"] == "max_turns" and r["answer"] == {"type": "abstain"} and len(r["turns"]) == 3
               for r in res.values())
    res = run(split, lambda m, q, t: "no code here")
    assert all(r["turns"][0]["exec_status"] == "no_block" for r in res.values())


def test_think_stripped_from_history(split):
    seen = {}

    def fn(messages, qid, turn):
        seen[(qid, turn)] = messages
        return "<think>secret plan</think>\nok\n```python\nprint('hi')\n```" if turn == 0 else ORACLE

    r = run(split, fn)["q0"]
    assert r["turns"][0]["thinking_chars"] == len("secret plan") + len("<think>")
    assert not any("secret plan" in m["content"] for m in seen[("q0", 1)])


def test_predict_cli_echo_never_reads_answers(split, tmp_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"backend": "echo", "max_turns": 2}))
    out = tmp_path / "out"
    predict.main(["--split", str(split), "--out", str(out), "--config", str(cfg)])
    lines = [json.loads(x) for x in (out / "submission.jsonl").read_text().splitlines()]
    assert sorted(x["id"] for x in lines) == ["q0", "q1", "q2"] and all(x["type"] == "unanswerable" for x in lines)
    log = json.loads((out / "logs" / "q0.json").read_text())
    assert log["status"] == "answered" and log["turns"][0]["code"]
    meta = json.loads((out / "run_meta.json").read_text())
    assert meta["prompt_version"] == "p1-v1" and meta["end"]


def test_sandbox_statuses(tmp_path):
    cal = tmp_path / "c.csv"
    args = (tmp_path, cal, "2025-01-02")
    kw = {"tmp_root": tmp_path}
    assert run_code("x = 1", *args, **kw)["status"] == "no_answer"
    r = run_code("answer = 3", *args, **kw)  # a bare scalar is wrapped (normalize_scalar_answer)
    assert r["status"] == "ok" and r["answer"] == {"type": "number", "answer": 3}
    assert run_code("answer = {'type': 'table', 'answer': [1]}", *args, **kw)["status"] == "bad_answer"
    assert run_code("answer = {'type': 'number', 'answer': float('nan')}", *args, **kw)["status"] == "bad_answer"
    assert run_code("while True: pass", *args, timeout=1, **kw)["status"] == "timeout"
    r = run_code("print('x' * 5000, end='')\nDATA_DIR = 1\nanswer = {'type': 'number', 'answer': 1}", *args, **kw)
    assert r["status"] == "ok" and r["answer"]["answer"] == 1 and len(r["stdout"]) < 2100 and "cut" in r["stdout"]


def test_sqlite_preview_and_prompts(tmp_path):
    d = tmp_path / "biz"
    d.mkdir()
    (d / "README.md").write_text("hello")
    con = sqlite3.connect(d / "shop.sqlite")
    con.execute("create table orders (id integer, name text)")
    con.executemany("insert into orders values (?, ?)", [(i, f"n{i}") for i in range(9)])
    con.commit()
    con.close()
    (d / "big.csv").write_text("a\n" + "x" * 500 + "\n" * 1, encoding="utf-8")
    p = preview(d)
    assert "### table orders (rows: 9)" in p and "id INTEGER" in p and p.count("\n0,n0") == 1 and "n5" not in p
    capped = preview(d, cap=50)
    assert "(data rows: 1)" in capped and "x" * 500 not in capped
    assert "RULES" in system_prompt("RULES") and "unanswerable" in system_prompt("RULES")
    assert user_prompt(d, "q?", "2025-01-01").endswith("Câu hỏi: q?")


def test_split_think_markers_and_truncation():
    assert split_think("<|channel>thought\nplan<channel|>reply", "<|channel>thought", "<channel|>") == (
        "reply", len("<|channel>thought\nplan"))
    assert split_think("plan only, start marker was in the prompt", truncated=True)[0] == ""
    assert split_think("plain reply") == ("plain reply", 0)


def test_seed_offset_shifts_every_request_seed(split):
    seen = {}

    class Spy(StubLLM):
        def generate(self, reqs):
            seen.setdefault(self.tag, []).extend(r.seed for r in reqs)
            return super().generate(reqs)

    for off in (0, 1):
        llm = Spy(lambda m, q, t: ORACLE)
        llm.tag = off
        solve(tasks_of(split), llm, {**CFG, "seed_offset": off}, lambda r: None)
    assert [b - a for a, b in zip(seen[0], seen[1], strict=True)] == [100] * len(seen[0])


GATE = {"max_turns": 4, "require_observation": True}
PRINT_ORACLE = "```python\nprint('cols')\n" + ORACLE[len("```python\n"):]


def test_gate_accepts_answer_after_observation(split):
    res = run(split, lambda m, q, t: PRINT_ORACLE, GATE)
    r = res["q0"]
    assert r["status"] == "answered" and len(r["turns"]) == 2 and r["answer"]["answer"] == 7
    assert r["turns"][0]["exec_status"] == "gated" and r["turns"][0]["stdout"].strip() == "cols"
    assert r["turns"][1]["exec_status"] == "ok"


def test_gate_error_traceback_is_not_observation(split):
    seq = ["```python\nraise ValueError('boom')\n```", ORACLE, ORACLE, "```python\nprint('seen')\n```", ORACLE]
    seen = {}

    def fn(messages, qid, turn):
        seen[turn] = messages
        return seq[turn]

    r = run(split, fn, {"max_turns": 5, "require_observation": True})["q0"]
    assert [t["exec_status"] for t in r["turns"]] == ["error", "gated", "gated", "no_answer", "ok"]
    assert "Answer not accepted yet" in seen[2][-1]["content"] and r["status"] == "answered"


def test_gate_applies_to_unanswerable(split):
    code = "```python\nprint('x')\nanswer = {'type': 'unanswerable'}\n```"
    r = run(split, lambda m, q, t: code, GATE)["q0"]
    assert r["turns"][0]["exec_status"] == "gated" and r["status"] == "answered" and len(r["turns"]) == 2


def test_gate_max_turns_when_never_observes(split):
    r = run(split, lambda m, q, t: ORACLE, {"max_turns": 2, "require_observation": True})["q0"]
    assert r["status"] == "max_turns" and [t["exec_status"] for t in r["turns"]] == ["gated", "gated"]


def test_gate_off_accepts_turn0(split):
    r = run(split, lambda m, q, t: PRINT_ORACLE)["q0"]
    assert r["status"] == "answered" and len(r["turns"]) == 1


def test_prompt_v2_adds_rules_v1_unchanged():
    v1, v2 = system_prompt("R"), system_prompt("R", "p1-v2")
    assert v1 == system_prompt("R", "p1-v1") and "never assumed" not in v1 and "must not set `answer`" not in v1
    assert "must not set `answer`" in v2 and "never assumed" in v2 and "unanswerable" in v2
    with pytest.raises(ValueError):
        system_prompt("R", "nope")
