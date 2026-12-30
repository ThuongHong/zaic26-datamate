

def test_fake_helper_imports_are_stripped():
    from datamate.fallback2 import FAKE_IMPORT
    code = "import pandas as pd\nfrom helpers import metric, period\nfrom tables import orders\nimport datamate.codehelp\nx = metric()\n"
    assert FAKE_IMPORT.sub("", code).split("\n") == ["import pandas as pd", "", "", "", "x = metric()", ""]


def _run2(tmp_path, monkeypatch, deadline=None):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_fallback import CANON, META, QS

    from datamate import fallback2 as F2
    from datamate.llm import StubLLM
    sp = tmp_path  # same tiny split as test_fallback's fixture
    (sp / "rulebook.md").write_text("# Rulebook\nSHARED RULES\n", encoding="utf-8")
    (sp / "calendar.csv").write_text("date,weekday,lunar_day,lunar_month,lunar_year,lunar_leap,holiday\n", encoding="utf-8")
    for b in ("bizA", "bizB"):
        (sp / "data" / b).mkdir(parents=True)
        (sp / "data" / b / "README.md").write_text(f"README of {b}\n", encoding="utf-8")
    if deadline is not None:
        monkeypatch.setenv("DATAMATE_DEADLINE", str(deadline))
    good = "<think>t</think>\n```python\nanswer = {'type': 'number', 'answer': int(len(tables['orders']))}\n```"
    stub = lambda m, q, turn: "<think>bad</think>\n```python\nraise ValueError('boom')\n```" if turn == 0 else good
    out = tmp_path / "samples.jsonl"
    F2.run(StubLLM(stub), QS[:1], CANON, sp, out, META)
    return out


def test_trajectory_keeps_thinking_error_and_fix_turns(tmp_path, monkeypatch):
    from datamate.parse.run import read_jsonl
    out = _run2(tmp_path, monkeypatch)
    traj = read_jsonl(out.with_name("samples.traj.jsonl"))
    assert sorted(t["sample"] for t in traj) == [1, 2, 3]
    roles = [m["role"] for m in traj[0]["messages"]]
    assert roles == ["system", "user", "assistant", "user", "assistant"]
    assert "<think>bad</think>" in traj[0]["messages"][2]["content"] and "boom" in traj[0]["messages"][3]["content"]
    assert traj[0]["status"] == "ok" and traj[0]["id"] == "q1"


def test_deadline_in_the_past_writes_nothing(tmp_path, monkeypatch):
    out = _run2(tmp_path, monkeypatch, deadline=1.0)
    assert not out.exists()


def test_unanswerable_requires_repeated_executable_reviews(tmp_path):
    import json
    from pathlib import Path
    from test_fallback import CANON, META, QS
    from datamate import fallback2 as F2
    from datamate.llm import StubLLM

    (tmp_path / 'rulebook.md').write_text('# rulebook', encoding='utf-8')
    (tmp_path / 'calendar.csv').write_text('date,weekday\n', encoding='utf-8')
    biz = tmp_path / 'data' / 'bizA'
    biz.mkdir(parents=True)
    (biz / 'README.md').write_text('Synthetic shop', encoding='utf-8')
    (biz / 'sales.csv').write_text('sale\n1\n', encoding='utf-8')
    calls = []
    def answer(messages, qid, turn):
        calls.append((turn, messages[-1]['content']))
        return "```python\n(DATA_DIR / 'sales.csv').read_text()\nanswer = {'type': 'unanswerable', 'reason': 'The required attribute is not present in the released sales data', 'evidence': {'checked_sources': ['sales.csv']}}\n```"
    out = tmp_path / 'samples.jsonl'
    F2.run(StubLLM(answer), QS[:1], CANON, tmp_path, out, META, samples=1)
    row = json.loads(out.read_text())
    assert len(calls) == 3
    assert row['unanswerable_review']['passed'] is True
    assert len(row['unanswerable_review']['rounds']) == 2


def test_unanswerable_rejected_when_review_finds_answer(tmp_path):
    import json
    from test_fallback import CANON, META, QS
    from datamate import fallback2 as F2
    from datamate.llm import StubLLM
    (tmp_path / 'rulebook.md').write_text('# rulebook', encoding='utf-8')
    (tmp_path / 'calendar.csv').write_text('date,weekday\n', encoding='utf-8')
    biz = tmp_path / 'data' / 'bizA'; biz.mkdir(parents=True)
    (biz / 'README.md').write_text('Synthetic shop', encoding='utf-8')
    (biz / 'sales.csv').write_text('sale\n1\n', encoding='utf-8')
    def answer(messages, qid, turn):
        if turn:
            return "```python\nanswer = {'type':'number', 'answer':1}\n```"
        return "```python\n(DATA_DIR / 'sales.csv').read_text()\nanswer = {'type':'unanswerable', 'reason':'missing', 'evidence':{'checked_sources':['sales.csv']}}\n```"
    out = tmp_path / 'samples.jsonl'
    F2.run(StubLLM(answer), QS[:1], CANON, tmp_path, out, META, samples=1)
    row = json.loads(out.read_text())
    assert row['unanswerable_review']['passed'] is False


def test_unanswerable_source_claim_requires_actual_file_access(tmp_path):
    import json
    from test_fallback import CANON, META, QS
    from datamate import fallback2 as F2
    from datamate.llm import StubLLM
    (tmp_path / 'rulebook.md').write_text('# rulebook', encoding='utf-8')
    (tmp_path / 'calendar.csv').write_text('date,weekday\n', encoding='utf-8')
    biz = tmp_path / 'data' / 'bizA'; biz.mkdir(parents=True)
    (biz / 'README.md').write_text('Synthetic shop', encoding='utf-8')
    (biz / 'sales.csv').write_text('attribute\nfound\n', encoding='utf-8')
    reply = "```python\nanswer = {'type':'unanswerable', 'reason':'missing', 'evidence':{'checked_sources':['sales.csv']}}\n```"
    out = tmp_path / 'samples.jsonl'
    F2.run(StubLLM(lambda messages, qid, turn: reply), QS[:1], CANON, tmp_path, out, META, samples=1)
    row = json.loads(out.read_text())
    assert row['unanswerable_review']['passed'] is False
    assert row['unanswerable_review']['initial_accessed_sources'] == []


def test_retry_context_requests_reconsideration_and_unanswerable(tmp_path):
    from test_fallback import CANON, META, QS
    from datamate import fallback2 as F2
    from datamate.llm import StubLLM
    (tmp_path / 'rulebook.md').write_text('# rulebook', encoding='utf-8')
    (tmp_path / 'calendar.csv').write_text('date,weekday\n', encoding='utf-8')
    biz = tmp_path / 'data' / 'bizA'; biz.mkdir(parents=True)
    (biz / 'README.md').write_text('Synthetic shop', encoding='utf-8')
    captured = []
    def respond(messages, qid, turn):
        captured.append(messages[-1]['content'])
        return "```python\nanswer = {'type':'number', 'answer':1}\n```"
    F2.run(StubLLM(respond), QS[:1], CANON, tmp_path, tmp_path / 'samples.jsonl', META, samples=1,
           prior_by_id={'q1': [{'status': 'error', 'error': 'no evidence'}]})
    assert 'no evidence' in captured[0]
    assert 'Re-read the question' in captured[0]
    assert 'unanswerable evidence' in captured[0]
    assert 'solver is merely uncertain' in captured[0]
