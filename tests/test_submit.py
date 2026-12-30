"""datamate.submit end to end on a tiny split with a StubLLM: submission line per question, logs, resume, optional G2 fallback."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_canon import FLAT, ROWS, mk

from datamate import guard as G
from datamate import submit
from datamate.llm import StubLLM

ROOT = Path(__file__).resolve().parent.parent
SPEC = {"type": "number", "measure": "revenue", "args": {}, "period": {"kind": "month", "month": "2026-01"}}
GOOD = "```json\n" + json.dumps(SPEC) + "\n```"
CFG = {"backend": "echo", "model": "stub", "arms": [{"name": "P-q35", "thinking": True, "fewshot": "template", "samples": 3, "rescue": [4, 7]}]}
QS = [{"id": f"q{i}", "business_id": f"b{i % 2}", "question": "doanh thu tháng 1 năm 2026", "as_of_date": "2026-01-31"} for i in range(4)]


@pytest.fixture(autouse=True)
def no_guards(monkeypatch):  # the toy rulebook has none of the train rules; guards have their own tests (test_guard, test_c_submit)
    monkeypatch.setattr(G, "guard", lambda spec, rb: [])
    monkeypatch.setattr(G, "term_guard", lambda q, rb: [])


@pytest.fixture
def split(tmp_path):
    s = tmp_path / "split"
    for b in ("b0", "b1"):
        (s / "data" / b).mkdir(parents=True)
        mk(s / "data" / b, FLAT, {"ban.csv": ROWS})
    (s / "rulebook.md").write_text("# T\n", encoding="utf-8")
    (s / "calendar.csv").write_text("date,weekday\n2026-01-01,3\n", encoding="utf-8")
    (s / "questions.jsonl").write_text("\n".join(json.dumps(q) for q in QS), encoding="utf-8")
    (tmp_path / "cfg.json").write_text(json.dumps(CFG), encoding="utf-8")
    return s


def args(tmp_path, split, stage, *extra):
    return [stage, "--split", str(split), "--out", str(tmp_path / "result"), "--config", str(tmp_path / "cfg.json"),
            "--assets", str(ROOT / "assets"), *extra]


def stub(monkeypatch, calls, boom_turn=None):
    def fn(messages, qid, turn):
        calls.append((qid, turn))
        if turn == boom_turn:
            raise RuntimeError("interrupted")
        return "no spec" if qid == "q2" else GOOD  # q2: never executes -> abstain
    monkeypatch.setattr("datamate.predict.make_llm", lambda cfg: StubLLM(fn))


def sub_lines(tmp_path):
    return [json.loads(x) for x in (tmp_path / "result" / "submission.jsonl").read_text(encoding="utf-8").splitlines()]


def test_pipeline_logs_and_resume(tmp_path, split, monkeypatch):
    calls = []
    stub(monkeypatch, calls, boom_turn=4)
    with pytest.raises(RuntimeError):
        submit.main(args(tmp_path, split, "parse"))
    assert [r["type"] for r in sub_lines(tmp_path)] == ["abstain"] * 4  # placeholder exists before any model work finishes
    calls.clear()
    stub(monkeypatch, calls)
    submit.main(args(tmp_path, split, "parse"))
    assert sorted(calls) == [("q2", t) for t in range(4, 8)]  # resumed: only the rescue samples were missing
    submit.main(args(tmp_path, split, "decide"))
    rows = sub_lines(tmp_path)
    assert [r["id"] for r in rows] == ["q0", "q1", "q2", "q3"] and rows[2] == {"id": "q2", "type": "abstain"}
    assert all(r["type"] != "abstain" for r in (rows[0], rows[1], rows[3]))
    for q in QS:
        log = json.loads((tmp_path / "result" / "logs" / f"{q['id']}.json").read_text(encoding="utf-8"))
        assert log["id"] == q["id"] and "answer" in log and "elapsed" in log
    assert json.loads((tmp_path / "result" / "logs" / "q2.json").read_text())["reason"] == "no_exec"
    again = (tmp_path / "result" / "submission.jsonl").read_text()
    submit.main(args(tmp_path, split, "decide"))
    assert (tmp_path / "result" / "submission.jsonl").read_text() == again


def g2_rows(qid, answers):
    return [{"id": qid, "sample": i + 1, "status": "ok", "answer": a} for i, a in enumerate(answers)]


def test_fallback_is_opt_in_and_a2_only(tmp_path, split, monkeypatch):
    stub(monkeypatch, [])
    submit.main(args(tmp_path, split, "parse"))
    submit.main(args(tmp_path, split, "decide"))
    default = (tmp_path / "result" / "submission.jsonl").read_text()
    g2 = tmp_path / "result" / "work" / "g2"
    g2.mkdir(parents=True)
    num = lambda x: {"type": "number", "answer": x}
    (g2 / "samples.jsonl").write_text("".join(json.dumps(r) + "\n" for r in g2_rows("q2", [num(5), num(5), num(9)]) + g2_rows("q0", [num(1), num(2), num(3)])))
    submit.main(args(tmp_path, split, "decide"))
    assert (tmp_path / "result" / "submission.jsonl").read_text() == default  # flag off: unchanged
    monkeypatch.setenv("DATAMATE_G2_FALLBACK", "1")
    submit.main(args(tmp_path, split, "decide"))
    rows = sub_lines(tmp_path)
    assert rows[2] == {"id": "q2", "type": "number", "answer": 5} and rows[0]["answer"] == json.loads(default.splitlines()[0])["answer"]


def test_fallback_stage_runs_g2_on_abstained_ids_with_lora(tmp_path, split, monkeypatch):
    stub(monkeypatch, [])
    submit.main(args(tmp_path, split, "parse"))
    submit.main(args(tmp_path, split, "decide"))
    seen = {}
    def fake_main(argv):
        d = dict(zip(argv[::2], argv[1::2], strict=False))
        seen["ids"] = json.loads(Path(d["--ids"]).read_text())
        seen["cfg"] = json.loads(Path(d["--config"]).read_text())
    monkeypatch.setattr("datamate.fallback2.main", fake_main)
    monkeypatch.setenv("DATAMATE_G2_LORA", "/ad")
    submit.main(args(tmp_path, split, "fallback"))
    assert seen["ids"] == ["q2"] and seen["cfg"]["lora"]["path"] == "/ad" and seen["cfg"]["module"] == "fallback2"


def test_predict_sh_with_echo_backend(tmp_path, split):
    env = os.environ | {"PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}", "PYTHONPATH": str(ROOT / "src"),
                        "DATA_DIR": str(split), "RESULT_DIR": str(tmp_path / "result"), "DATAMATE_CONFIG": str(tmp_path / "cfg.json")}
    subprocess.run([str(ROOT / "predict.sh")], env=env, check=True, cwd=ROOT)
    assert [r["type"] for r in sub_lines(tmp_path)] == ["abstain"] * 4  # echo backend never produces a spec
    assert len(list((tmp_path / "result" / "logs").glob("*.json"))) == 4


def test_fallback_never_emits_prose_for_list_request(tmp_path, split, monkeypatch):
    questions = [dict(q) for q in QS]
    questions[2]['question'] = 'Số hàng mới và cũ lần lượt là bao nhiêu?'
    (split / 'questions.jsonl').write_text('\n'.join(json.dumps(q, ensure_ascii=False) for q in questions), encoding='utf-8')
    stub(monkeypatch, [])
    submit.main(args(tmp_path, split, 'parse'))
    submit.main(args(tmp_path, split, 'decide'))
    g2 = tmp_path / 'result' / 'work' / 'g2'
    g2.mkdir(parents=True)
    answer = {'type': 'string', 'answer': 'Hàng mới: 3, hàng cũ: 10'}
    (g2 / 'samples.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in g2_rows('q2', [answer, answer])))
    monkeypatch.setenv('DATAMATE_G2_FALLBACK', '1')
    submit.main(args(tmp_path, split, 'decide'))
    assert sub_lines(tmp_path)[2]['type'] in ('list', 'abstain')


def test_agent_list_json_and_grounded_string():
    import pandas as pd
    canon = {'tables': {'items': pd.DataFrame({'item_name': ['Trà xanh']})}}
    question = 'Số hàng mới và cũ lần lượt là bao nhiêu?'
    assert submit._fallback_candidate({'type': 'string', 'answer': '[3, 10]'}, canon) == {'type': 'list', 'answer': [3, 10]}
    assert submit._fallback_candidate({'type': 'string', 'answer': 'Mới 3, cũ 10'}, canon) is None
    assert submit._fallback_candidate({'type': 'string', 'answer': 'Trà xanh'}, canon)['answer'] == 'Trà xanh'
    assert submit._fallback_candidate({'type': 'string', 'answer': 'Trà không có thật'}, canon) is None


def test_agent_does_not_claim_unanswerable_from_canonical_alone():
    assert submit._fallback_candidate({'type': 'unanswerable', 'reason': 'Không tìm thấy dữ liệu'}, {'tables': {}}) is None


def test_agent_prompt_requires_data_evidence_and_correct_types():
    from datamate import fallback2
    prompt = fallback2.system_prompt('Synthetic split rulebook')
    assert 'Synthetic split rulebook' in prompt
    assert 'inspect the actual schemas and data' in prompt
    assert 'demonstrably cannot support' in prompt
    assert 'list for multiple requested values' in prompt
    assert 'one exact name or code' in prompt


def test_agent_unanswerable_requires_complete_review_evidence(tmp_path):
    source = tmp_path / 'sales.csv'
    source.write_text('x\n1\n')
    ans = {'type': 'unanswerable', 'reason': 'Required field not recorded', 'evidence': {'checked_sources': ['sales.csv']}}
    rounds = [{'status': 'ok', 'answer': ans, 'code': 'answer = ...', 'accessed_sources': ['sales.csv']} for _ in range(2)]
    row = {'unanswerable_review': {'passed': True, 'initial_accessed_sources': ['sales.csv'], 'rounds': rounds}}
    assert submit._fallback_candidate(ans, {'tables': {}}, row, tmp_path) == ans
    assert submit._fallback_candidate(ans, {'tables': {}}, {'unanswerable_review': {'passed': True, 'rounds': rounds[:1]}}, tmp_path) is None
    (tmp_path / 'other.csv').write_text('x\n2\n')
    assert submit._fallback_candidate(ans, {'tables': {}}, row, tmp_path) is None


def test_verified_unanswerable_rescue_keeps_reason(tmp_path, split, monkeypatch):
    stub(monkeypatch, [])
    submit.main(args(tmp_path, split, 'parse'))
    submit.main(args(tmp_path, split, 'decide'))
    g2 = tmp_path / 'result' / 'work' / 'g2'; g2.mkdir(parents=True)
    answer = {'type': 'unanswerable', 'reason': 'The required field is not in the source', 'evidence': {'checked_sources': ['ban.csv']}}
    rounds = [{'status': 'ok', 'answer': answer, 'code': 'inspect source', 'accessed_sources': ['ban.csv']} for _ in range(2)]
    review = {'passed': True, 'initial_accessed_sources': ['ban.csv'], 'rounds': rounds}
    rows = [{**r, 'unanswerable_review': review} for r in g2_rows('q2', [answer, answer])]
    (g2 / 'samples.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
    monkeypatch.setenv('DATAMATE_G2_FALLBACK', '1')
    submit.main(args(tmp_path, split, 'decide'))
    assert sub_lines(tmp_path)[2] == {'id': 'q2', 'type': 'unanswerable', 'reason': 'The required field is not in the source'}
    log = json.loads((tmp_path / 'result' / 'logs' / 'q2.json').read_text())
    assert len(log['agent_samples']) == 2 and len(log['agent_samples'][0]['unanswerable_review']['rounds']) == 2


def test_loop_retries_and_passes_previous_attempts(tmp_path, split, monkeypatch):
    from types import SimpleNamespace
    from datamate import fallback2
    from datamate import predict
    import c_submit

    result = tmp_path / 'result'; result.mkdir()
    (result / 'submission.log.jsonl').write_text(json.dumps({'id': 'q2', 'status': 'abstain', 'reason': 'no_exec'}) + '\n')
    config = tmp_path / 'loop.json'; config.write_text(json.dumps({'backend': 'echo', 'model': 'stub'}))
    args = SimpleNamespace(split=str(split), out=str(result), config=str(config), g2_config=str(config))
    monkeypatch.setenv('DATAMATE_DEADLINE', '9999999999')
    monkeypatch.setenv('DATAMATE_G2_LOOP', '1')
    monkeypatch.setattr(c_submit, 'load_g3', lambda paths: {})
    monkeypatch.setattr('datamate.norm.canon.canonical', lambda *a, **k: {})
    monkeypatch.setattr(predict, 'make_llm', lambda cfg: object())
    calls = []
    def run(llm, questions, canon, root, path, meta, seed_offset, chunk, prior_by_id, on_batch):
        calls.append((seed_offset, [q['id'] for q in questions], prior_by_id))
        Path(path).write_text(json.dumps({'id': 'q2', 'sample': 1, 'status': 'error', 'error': 'cannot find evidence', 'answer': None, 'code': ''}) + '\n')
        on_batch({'q2'})
    def decide(a, changed_ids=None):
        if len(calls) >= 2:
            (result / 'submission.log.jsonl').write_text(json.dumps({'id': 'q2', 'status': 'answered', 'reason': None}) + '\n')
    monkeypatch.setattr(fallback2, 'run', run)
    monkeypatch.setattr(submit, 'stage_decide', decide)
    submit.stage_fallback_loop(args)
    assert len(calls) == 2 and calls[0][0] == 0 and calls[1][0] == 1
    assert calls[0][2]['q2'][0]['reason'] == 'no_exec'
    assert any(x.get('error') == 'cannot find evidence' for x in calls[1][2]['q2'])


def test_loop_stops_before_loading_model_when_deadline_passed(tmp_path, split, monkeypatch):
    from types import SimpleNamespace
    from datamate import predict
    result = tmp_path / 'result'; result.mkdir()
    config = tmp_path / 'loop.json'; config.write_text(json.dumps({'backend': 'echo', 'model': 'stub'}))
    args = SimpleNamespace(split=str(split), out=str(result), config=str(config), g2_config=str(config))
    monkeypatch.setenv('DATAMATE_DEADLINE', '1')
    monkeypatch.setattr(predict, 'make_llm', lambda cfg: pytest.fail('model should not load'))
    submit.stage_fallback_loop(args)


def test_loop_keeps_complete_samples_when_last_write_is_interrupted(tmp_path):
    root = tmp_path / 'work' / 'g2' / 'round_000000'; root.mkdir(parents=True)
    (root / 'samples.jsonl').write_bytes(b'{"id":"q1"}\n{"id":')
    assert submit._g2_samples(tmp_path) == [{'id': 'q1'}]
    (root / 'samples.jsonl').write_bytes(b'{"id":}\n{"id":"q2"}\n')
    with pytest.raises(ValueError):
        submit._g2_samples(tmp_path)


def test_parse_rejects_output_inside_split(tmp_path, split):
    from types import SimpleNamespace
    with pytest.raises(ValueError, match='outside'):
        submit.stage_parse(SimpleNamespace(split=str(split), out=str(split / 'result')))
    assert not (split / 'result').exists()


def test_full_loop_publishes_answer_and_stops(tmp_path, split, monkeypatch):
    import time
    from types import SimpleNamespace
    from datamate import predict
    stub(monkeypatch, [])
    submit.main(args(tmp_path, split, 'parse'))
    submit.main(args(tmp_path, split, 'decide'))
    cfg = tmp_path / 'loop_config.json'; cfg.write_text(json.dumps({'backend': 'echo', 'model': 'stub'}))
    a = SimpleNamespace(split=str(split), out=str(tmp_path / 'result'), config=str(cfg), g2_config=str(cfg))
    monkeypatch.setenv('DATAMATE_DEADLINE', str(time.time() + 60))
    monkeypatch.setenv('DATAMATE_G2_LOOP', '1')
    monkeypatch.setattr(predict, 'make_llm', lambda config: StubLLM(lambda m, q, t: "```python\nanswer = {'type':'number','answer':len(tables['orders'])}\n```"))
    submit.stage_fallback_loop(a)
    assert sub_lines(tmp_path)[2] == {'id': 'q2', 'type': 'number', 'answer': 4}
    assert len(list((tmp_path / 'result' / 'work' / 'g2').glob('round_*'))) == 1
    log = json.loads((tmp_path / 'result' / 'logs' / 'q2.json').read_text())
    assert len(log['agent_samples']) == 3


def test_loop_parse_publishes_before_interruption(tmp_path, split, monkeypatch):
    monkeypatch.setenv('DATAMATE_G2_LOOP', '1')
    monkeypatch.setenv('DATAMATE_G2_FALLBACK', '1')
    calls = []
    stub(monkeypatch, calls, boom_turn=4)
    argv = args(tmp_path, split, 'parse', '--g2-config', str(ROOT / 'configs' / 'stub.json'))
    argv[argv.index('--assets') + 1] = str(ROOT / 'assets' / 'loop')
    with pytest.raises(RuntimeError, match='interrupted'):
        submit.main(argv)
    lines = sub_lines(tmp_path)
    assert lines[0]['type'] != 'abstain'
    assert lines[2]['type'] == 'abstain'
    assert (tmp_path / 'result' / 'inference_manifest.json').exists()


def test_loop_assets_reject_outside_frozen_development(tmp_path):
    assets = tmp_path / 'assets'; assets.mkdir()
    (assets / 'pool_0.jsonl').write_text(json.dumps({'business_id': 'biz_103', 'spec': {'type': 'number'}}) + '\n')
    with pytest.raises(ValueError, match='ineligible'):
        submit._validate_loop_assets(assets)


def test_loop_rejects_literal_answer_without_data_evidence(monkeypatch):
    monkeypatch.setenv('DATAMATE_G2_LOOP', '1')
    answer = {'type': 'number', 'answer': 42}
    assert submit._fallback_candidate(answer, {'tables': {}}, {'code': 'answer = 42'}) is None
    assert submit._fallback_candidate(answer, {'tables': {}}, {'code': "answer = len(tables['orders'])"}) == answer
