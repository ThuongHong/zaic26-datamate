"""Parser probe M0: masking, retrieval, extraction, adaptive sampling, R0/R1 scoring, resume, holdout aggregates, smoke."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import parse_analyze as pa
from test_exec import make_canon

from datamate.llm import StubLLM
from datamate.parse.extract import extract_spec, run_spec
from datamate.parse.mask import mask, retrieve
from datamate.parse.prompt import VERSION, build, system_prompt
from datamate.parse.run import need_third, run_arm, seed_for
from datamate.parse.values import candidates

MAR = {"type": "number", "measure": "revenue", "args": {}, "period": {"kind": "month", "month": "2026-03"}}
FEB = {**MAR, "period": {"kind": "month", "month": "2026-02"}}
AS_OF = "2026-03-18"


def fence(spec):
    return "<think>hmm {not json}</think>\n```json\n" + json.dumps(spec) + "\n```"


def test_mask():
    assert mask('Doanh thu "Nghêu hấp sả" ngày 05/03/2026 là 1.500.000đ?') == "doanh thu <name> ngay <date> la <num>d?"
    assert mask("Đơn hàng tháng 3") == "don hang thang <num>"


POOL = [{"id": f"p{i}", "business_id": b, "question": q, "as_of_date": AS_OF, "spec": MAR} for i, (b, q) in enumerate([
    ("bA", "doanh thu tháng 3 là bao nhiêu"), ("bB", "doanh thu tháng 4 là bao nhiêu"), ("bB", "doanh thu tháng 5 là bao nhiêu"),
    ("bC", "số đơn bị hủy hôm nay"), ("bC", "tổng nợ còn lại của khách")])]


def test_retrieve_excludes_own_business_and_breaks_ties_by_id():
    for mode in ("template", "random"):
        for b in ("bA", "bB", "bC"):
            got = retrieve("doanh thu tháng 6 là bao nhiêu", "q1", b, POOL, mode)
            assert len(got) == 2 and all(p["business_id"] != b for p in got)
    got = retrieve("doanh thu tháng 6 là bao nhiêu", "q1", "bC", POOL)
    assert [p["id"] for p in got] == ["p1", "p0"]  # identical masked text: ties -> id order, best last
    assert retrieve("x", "q1", "bA", POOL, "random") == retrieve("x", "q1", "bA", POOL, "random")
    with pytest.raises(ValueError):
        retrieve("x", "q1", "bA", POOL[:2], "template")


def test_prompt_has_all_parts():
    m = build("DSL TEXT", True, {"date_range": None}, POOL[:2], "câu hỏi?", AS_OF)
    assert "DSL TEXT" in m[0]["content"] and "Reason first" in m[0]["content"]
    assert "Do not write any reasoning" in build("D", False, {}, POOL[:2], "q", AS_OF)[0]["content"]
    u = m[1]["content"]
    assert u.count("### Example") == 2 and "Question: câu hỏi?" in u and "date_range" in u and VERSION == "parse-v21"


def test_extract_statuses():
    assert extract_spec(fence(MAR)) == (MAR, "ok")
    two = "```json\n" + json.dumps(FEB) + "\n```\ntext\n```json\n" + json.dumps(MAR) + "\n```"
    assert extract_spec(two)[0] == MAR
    assert extract_spec('so {"a": 1} and {"type": "number"}')[0] == {"type": "number"}  # balanced-brace fallback
    assert extract_spec("<think>```json\n{}\n```")[1] == "invalid_json"  # unfinished thinking
    assert extract_spec("```json\n{bad\n```")[1] == "invalid_json"
    assert extract_spec("no json here")[1] == "invalid_json"
    assert extract_spec("```json\n[1]\n```")[1] == "invalid_json"
    assert extract_spec("</think>" + json.dumps(MAR))[0] == MAR  # Qwen3.5: opening tag is in the prompt


def test_run_spec_statuses():
    c = make_canon()
    assert run_spec(MAR, c, AS_OF) == ("ok", {"type": "number", "answer": 149000}, "")
    assert run_spec({"type": "unsupported", "reason": "r"}, c, AS_OF)[0] == "unsupported"
    assert run_spec({"type": "number", "measure": "nope"}, c, AS_OF)[0] == "spec_invalid"
    assert run_spec({**MAR, "by": "item", "pick": {"k": 0}}, c, AS_OF)[0] in ("spec_invalid", "exec_error")
    assert run_spec({"type": "unsupported", "reason": "r"}, None, AS_OF)[2] == "r"


def A(v):
    return {"status": "ok", "answer": {"type": "number", "answer": v}}


def test_need_third():
    bad = {"status": "invalid_json", "answer": None}
    assert not need_third([A(1), A(1)])
    assert need_third([A(1), A(2)])
    assert need_third([A(1), bad])
    assert not need_third([bad, bad])


QS = [{"id": f"q{i}", "business_id": b, "question": "doanh thu tháng 3", "as_of_date": AS_OF}
      for i, b in enumerate(["bA", "bA", "bB"])]
CANON = {b: {**make_canon(), "profile": {"b": b}} for b in ("bA", "bB")}
ARM3 = {"name": "P-main", "thinking": True, "fewshot": "template", "samples": 3}
META = {"model": "stub", "revision": None}


def stub(calls, plan):
    def fn(messages, qid, turn):
        calls.append((qid, turn))
        return fence(plan(qid, turn))
    return StubLLM(fn)


def disagree_q1(qid, turn):
    return FEB if (qid == "q1" and turn == 2) else MAR


def test_adaptive_third_sample_only_on_disagreement_and_resume(tmp_path):
    out, calls = tmp_path / "samples.jsonl", []
    run_arm(stub(calls, disagree_q1), ARM3, QS, CANON, POOL, "DSL", out, META, chunk=2)
    assert sorted(calls) == sorted([(q["id"], s) for q in QS for s in (1, 2)] + [("q1", 3)])
    rows = pa.read(out)
    assert len(rows) == 7 and {r["prompt_version"] for r in rows} == {VERSION} and all(r["raw"] for r in rows)
    calls.clear()  # resume: nothing left to do
    run_arm(stub(calls, disagree_q1), ARM3, QS, CANON, POOL, "DSL", out, META)
    assert calls == [] and len(pa.read(out)) == 7
    out.write_text("\n".join(json.dumps(r) for r in rows if r["sample"] != 2 or r["id"] != "q2") + "\n")
    run_arm(stub(calls, disagree_q1), ARM3, QS, CANON, POOL, "DSL", out, META)
    assert calls == [("q2", 2)] and len(pa.read(out)) == 7  # only the missing sample is generated
    assert seed_for("q1", 1) != seed_for("q1", 2) and seed_for("q1", 1) == seed_for("q1", 1)


def test_draws_repeat_the_adaptive_procedure_with_offset_samples(tmp_path):
    out, calls = tmp_path / "samples.jsonl", []
    run_arm(stub(calls, disagree_q1), ARM3, QS, CANON, POOL, "DSL", out, META, chunk=2)  # draw 1 already on disk
    calls.clear()
    run_arm(stub(calls, disagree_q1), {**ARM3, "draws": 2}, QS, CANON, POOL, "DSL", out, META, chunk=2)
    assert sorted(calls) == sorted((q["id"], s) for q in QS for s in (101, 102))  # q1 agrees in draw 2: no 103
    assert len(pa.read(out)) == 13 and seed_for("q1", 101) != seed_for("q1", 1)


def test_extra_samples_only_and_resumable(tmp_path):
    out, calls = tmp_path / "samples.jsonl", []
    arm = {**ARM3, "extra": [4, 7]}
    run_arm(stub(calls, lambda q, t: MAR), arm, QS, CANON, POOL, "DSL", out, META, chunk=2)
    assert sorted(calls) == sorted((q["id"], s) for q in QS for s in range(4, 8))
    assert {r["sample"] for r in pa.read(out)} == {4, 5, 6, 7}
    calls.clear()
    run_arm(stub(calls, lambda q, t: MAR), arm, QS, CANON, POOL, "DSL", out, META)
    assert calls == []


def test_smoke_single_sample_executes(tmp_path):
    out = tmp_path / "s.jsonl"
    run_arm(stub([], lambda q, t: MAR), {**ARM3, "samples": 1, "thinking": False}, QS, CANON, POOL, "DSL", out, META)
    rows = pa.read(out)
    assert [r["answer"] for r in rows] == [{"type": "number", "answer": 149000}] * 3 and {r["status"] for r in rows} == {"ok"}


def gold_for(v):
    return {"type": "number", "answer": v}


def S(qid, biz, sample, spec_ans, status="ok"):
    return {"id": qid, "business_id": biz, "sample": sample, "status": status, "n_gen_tokens": 10, "elapsed": 1.0,
            "answer": {"type": "number", "answer": spec_ans} if status == "ok" else None}


def test_r0_r1_golden():
    gold = {f"q{i}": gold_for(100) for i in range(5)}
    by_id = {  # q0 all right; q1 s1 wrong, s2+s3 right; q2 s1 right, s2 wrong, s3 other; q3 s1 invalid, s2 right; q4 s1 wrong, s2 wrong same
        "q0": {1: S("q0", "bA", 1, 100), 2: S("q0", "bA", 2, 100)},
        "q1": {1: S("q1", "bA", 1, 7), 2: S("q1", "bA", 2, 100), 3: S("q1", "bA", 3, 100)},
        "q2": {1: S("q2", "bB", 1, 100), 2: S("q2", "bB", 2, 5), 3: S("q2", "bB", 3, 9)},
        "q3": {1: S("q3", "bB", 1, 0, "invalid_json"), 2: S("q3", "bB", 2, 100)},
        "q4": {1: S("q4", "bB", 1, 8), 2: S("q4", "bB", 2, 8)}}
    rows = pa.question_rows(by_id, gold)
    assert [r["r0"] for r in rows] == [1, -1, 1, 0, -1]
    assert [r["r1"] for r in rows] == [1, 1, 0, 0, -1]
    assert [r["forced"] for r in rows] == [1, 0, 1, 0, 0] and [r["disagree"] for r in rows] == [False, False, True, False, False]
    s = pa.summarize(rows)
    assert (s["R0"]["pa"], s["R1"]["pa"], s["R1"]["coverage"], s["R1"]["precision"]) == (0.0, 0.2, 0.6, 2 / 3)
    assert s["forced_accuracy"] == 0.4 and s["status"]["invalid_json"] == 1 and s["r1_disagreement"] == 1


def test_analyze_cli_dev_and_holdout_hide_questions(tmp_path, capsys):
    run = tmp_path / "run"
    run.mkdir()
    run_arm(stub([], disagree_q1), ARM3, QS, CANON, POOL, "DSL", run / "samples.jsonl", META)
    run_arm(stub([], lambda q, t: FEB), {**ARM3, "name": "P-direct", "samples": 1}, QS, CANON, POOL, "DSL", run / "samples.jsonl", META)
    (tmp_path / "ans.jsonl").write_text("".join(json.dumps({"id": q["id"], **gold_for(149000)}) + "\n" for q in QS))
    (tmp_path / "splits.json").write_text(json.dumps({"dev": ["bA", "bB"], "holdout": ["bA", "bB"]}))
    base = [str(run), "--answers", str(tmp_path / "ans.jsonl"), "--splits-file", str(tmp_path / "splits.json")]
    pa.main(base + ["--split", "holdout"])
    text = capsys.readouterr().out
    assert not any(q["id"] in text for q in QS) and '"rows"' not in text
    res = json.loads(text)
    assert res["arms"]["P-main"]["R1"]["pa"] == 1.0 and res["arms"]["P-direct"]["R0"]["pa"] == -1.0
    assert res["mcnemar_sample1"]["P-main vs P-direct"]["base_only"] == 3
    with pytest.raises(SystemExit):
        pa.main(base + ["--split", "holdout", "--rows"])
    pa.main(base + ["--rows"])
    assert "q1" in capsys.readouterr().out
    (tmp_path / "splits.json").write_text(json.dumps({"dev": ["bA"], "holdout": []}))
    with pytest.raises(ValueError, match="outside"):
        pa.main(base)


def test_candidates_unaccented_question():
    import pandas as pd
    canon = {"tables": {"items": pd.DataFrame({"item_name": ["Dầu gội Clear 630g", "Dầu gội Clear 900g", "Sữa tắm Dove"]})}}
    got = candidates("thang 9 ban dau goi clear 630g dc bao nhieu", canon)
    assert got["item"][0] == "Dầu gội Clear 630g" and "Dầu gội Clear 900g" in got["item"] and "Sữa tắm Dove" not in got["item"]
    assert set(got) == {"item"}
    assert candidates("zzz", canon) == {}


def test_prompt_candidates_section_and_rules():
    assert "Data names matching" not in build("D", False, {}, POOL[:2], "q", AS_OF)[1]["content"]
    u = build("D", False, {}, POOL[:2], "q", AS_OF, {"item": ["Sữa"]})[1]["content"]
    assert 'item: ["Sữa"]' in u and u.index("## Business profile") < u.index("Data names") < u.index("## Examples")
    sp = system_prompt("D", True)
    assert "=== RULES ===" in sp and "Resolve relative dates" not in sp and '{"output": "count"}' in sp


def test_mask_unchanged_and_r1_null_for_single_sample():
    assert mask("Đơn hàng tháng 3") == "don hang thang <num>"
    rows = pa.question_rows({"q0": {1: S("q0", "bA", 1, 100)}}, {"q0": gold_for(100)})
    s = pa.summarize(rows)
    assert s["R1"] is None and s["R0"]["pa"] == 1.0


def test_synthetic_pool_loads_validates_and_retrieves():
    """Rulebook-synth exemplars have no business_id: they must load, validate, and never be excluded by business."""
    from datamate.exec.spec import validate
    from datamate.parse.run import load_pool
    f = Path(__file__).parent / "fixtures" / "rulebook_synth_specs.jsonl"
    pool = load_pool([f], [])
    assert len(pool) == 18 and all(p["business_id"] is None for p in pool)
    for p in pool:
        validate(p["spec"])
    got = retrieve("giờ cao điểm tháng 6/2026 là mấy giờ", "q1", "biz_1", pool)
    assert len(got) == 2 and got[-1]["id"].startswith("synth_peak")


def test_extract_spec_custom_think_markers():  # Gemma 4 thought channel
    from datamate.parse.extract import extract_spec
    txt = '<|channel>thought {"type": "string"} <channel|>```json\n{"type": "unanswerable"}\n```'
    assert extract_spec(txt, False, ["<|channel>thought", "<channel|>"])[0] == {"type": "unanswerable"}


def test_rescue_only_abstained_and_resumable(tmp_path):
    out, calls = tmp_path / "samples.jsonl", []
    arm = {**ARM3, "rescue": [4, 7]}
    jan = {**MAR, "period": {"kind": "month", "month": "2026-01"}}
    plan = lambda q, t: {1: MAR, 2: FEB, 3: jan}.get(t, MAR) if q == "q1" else MAR  # q1 never gets two agreeing samples
    run_arm(stub(calls, plan), arm, QS, CANON, POOL, "DSL", out, META, chunk=2)
    assert sorted(c for c in calls if c[1] > 3) == [("q1", s) for s in range(4, 8)]
    assert len(pa.read(out)) == 6 + 1 + 4
    calls.clear()
    run_arm(stub(calls, plan), arm, QS, CANON, POOL, "DSL", out, META)
    assert calls == []


def test_rescue_feedback_only_on_its_samples(tmp_path):
    """Samples in rescue_feedback see what earlier attempts did; the other rescue samples keep the plain prompt."""
    from datamate.llm import StubLLM
    seen = {}
    jan = {**MAR, "period": {"kind": "month", "month": "2026-01"}}
    plan = {1: MAR, 2: FEB, 3: jan}

    def fn(messages, qid, turn):
        seen[(qid, turn)] = messages[-1]["content"]
        return "```json\n" + json.dumps(plan.get(turn, MAR) if qid == "q1" else MAR) + "\n```"

    arm = {**ARM3, "rescue": [4, 7], "rescue_feedback": [6, 7]}
    run_arm(StubLLM(fn), arm, QS, CANON, POOL, "DSL", tmp_path / "s.jsonl", META, chunk=2)
    assert "Earlier attempts" not in seen[("q1", 3)] and "Earlier attempts" not in seen[("q1", 5)]
    assert "Earlier attempts" in seen[("q1", 6)] and "2026-01" in seen[("q1", 6)] and "Attempt 4" not in seen[("q1", 6)]
    rows = [r for r in pa.read(tmp_path / "s.jsonl") if r["id"] == "q1"]
    assert {r["sample"] for r in rows if r.get("feedback")} == {6, 7}


def test_reparse_only_all_failed_with_addendum_and_resumable(tmp_path):
    """D1: samples 8-9 only for questions with no ok sample in 1..7; the addendum rides in their system message only; resume skips stored samples."""
    from datamate.llm import StubLLM
    seen = {}
    dead = json.dumps({"type": "unsupported", "reason": "no measure"})

    def fn(messages, qid, turn):
        seen[(qid, turn)] = messages
        return "```json\n" + (dead if qid == "q1" and turn <= 7 else json.dumps(MAR)) + "\n```"

    arm = {**ARM3, "rescue": [4, 7], "reparse": [8, 9]}
    out = tmp_path / "s.jsonl"
    run_arm(StubLLM(fn), arm, QS, CANON, POOL, "DSL", out, META, chunk=2, addendum="ADDENDUM-TEXT")
    assert sorted(k for k in seen if k[1] > 7) == [("q1", 8), ("q1", 9)]
    assert all("ADDENDUM-TEXT" in seen[("q1", t)][0]["content"] for t in (8, 9))
    assert not any("ADDENDUM-TEXT" in m["content"] for k, ms in seen.items() if k[1] <= 7 for m in ms)
    assert seen[("q1", 2)][0]["content"] == seen[("q2", 1)][0]["content"]  # samples 1-7: byte-identical system prompt
    assert "Earlier attempts" in seen[("q1", 8)][-1]["content"] and "Earlier attempts" not in seen[("q1", 7)][-1]["content"]
    rows = pa.read(out)
    assert {(r["id"], r["sample"]) for r in rows if r.get("reparse")} == {("q1", 8), ("q1", 9)} and all(r["prompt_version"] == VERSION for r in rows)
    seed = tmp_path / "seed.jsonl"  # a kernel seeded with samples 1-7 only produces 8-9
    seed.write_text("".join(json.dumps(r) + "\n" for r in rows if r["sample"] <= 7))
    seen.clear()
    run_arm(StubLLM(fn), arm, QS, CANON, POOL, "DSL", seed, META, addendum="ADDENDUM-TEXT")
    assert sorted(seen) == [("q1", 8), ("q1", 9)]
    with pytest.raises(ValueError, match="reparse"):
        run_arm(StubLLM(fn), {**ARM3, "reparse": [5, 6]}, QS, CANON, POOL, "DSL", tmp_path / "x.jsonl", META)


def test_feedback_block_names_each_failure():
    from datamate.parse.prompt import feedback
    b = feedback([{"sample": 1, "status": "exec_error", "spec": MAR, "error": "item 'x' not found in data", "answer": None},
                  {"sample": 2, "status": "unsupported", "spec": {"type": "unsupported", "reason": "no measure"}, "error": "", "answer": None},
                  {"sample": 3, "status": "invalid_json", "spec": None, "error": "", "answer": None}])
    assert "item 'x' not found" in b and "no measure" in b and "no valid JSON" in b and "Attempt 3" in b


# --- P-hide (docs/experiments/2026-11-03-hide-proxy.md M0) ---
def test_hide_prompt_pool_and_executor(tmp_path):
    from datamate import guard as G
    from datamate.parse.vocab import hide_dsl, vocabulary
    rb = Path(__file__).resolve().parent.parent / "data/train/rulebook.md"
    parsed = G.parse_rulebook(rb.read_text(encoding="utf-8")) if rb.exists() else None
    dsl = Path(__file__).resolve().parent.parent / "docs/research/c_dsl.md"
    dsl = dsl.read_text(encoding="utf-8")
    h = hide_dsl(dsl, ["qty", "debt_added", "stock"])
    assert "| qty |" not in h and "| debt_collected |" in h and "debt_added" not in h.split("## Measures")[1].split("\n\n")[0]
    assert "| stock_big |" in h and "| stock /" not in h and "| revenue |" in h
    assert hide_dsl(dsl, ["debt_added", "debt_collected"]).count("debt_collected") < dsl.count("debt_collected")
    assert hide_dsl(dsl, ()) is dsl
    if parsed:
        v0, v1 = vocabulary(parsed), vocabulary(parsed, hide=["qty", "revenue"])
        assert "- qty:" in v0 and "- revenue:" in v0
        assert "- qty:" not in v1 and "- revenue:" not in v1 and " qty" not in v1.split("Not available")[-1] and " revenue" not in v1.split("Not available")[-1]
    # run_arm: q1 hides revenue; pool entries using it are dropped, others keep, prompt never names it
    pool = [{**p, "spec": {**MAR, "measure": "qty"} if i % 2 else MAR} for i, p in enumerate(POOL)]
    seen = {}
    llm = StubLLM(lambda m, qid, turn: seen.setdefault(qid, m[1]["content"]) and fence(MAR))
    voc = lambda hh=(): "VOC " + ",".join(sorted({"revenue", "qty"} - set(hh)))
    out = tmp_path / "s.jsonl"
    run_arm(llm, {**ARM3, "samples": 1}, QS, CANON, pool, dsl, out, META, vocab=voc, hide={"q1": ["revenue"]})
    rows = {r["id"]: r for r in map(json.loads, out.read_text().splitlines())}
    assert rows["q1"]["status"] == "spec_invalid" and rows["q1"]["hidden"] == ["revenue"]
    assert rows["q0"]["status"] == "ok" and "hidden" not in rows["q0"]
    assert '"measure": "revenue"' not in seen["q1"] and '"measure": "qty"' in seen["q1"]
    assert '"measure": "revenue"' in seen["q0"]
    # no hide entry -> byte-identical prompts to the pre-hide builder
    seen2 = {}
    llm2 = StubLLM(lambda m, qid, turn: seen2.setdefault(qid, m) and fence(MAR))
    run_arm(llm2, {**ARM3, "samples": 1}, QS, CANON, pool, dsl, tmp_path / "t.jsonl", META, vocab="VOC all")
    from datamate.parse.mask import retrieve as rt
    for q in QS:
        want = build(dsl, True, CANON[q["business_id"]]["profile"], rt(q["question"], q["id"], q["business_id"], pool, "template"),
                     q["question"], q["as_of_date"], candidates(q["question"], CANON[q["business_id"]]), vocab="VOC all")
        assert seen2[q["id"]] == want
    assert run_spec(MAR, make_canon(), AS_OF, ["revenue"])[0] == "spec_invalid"
    assert run_spec({**MAR, "compare": {"measure": "qty"}}, make_canon(), AS_OF, ["qty"])[0] == "spec_invalid"
    assert run_spec(MAR, make_canon(), AS_OF, ["qty"])[0] == "ok"


def test_normalize_dict_where():
    from datamate.parse.extract import extract_spec, normalize_spec
    from datamate.exec.spec import validate

    spec1 = {"type": "number", "measure": "revenue", "where": {"field": "shift", "op": "eq", "value": "morning"}}
    norm1 = normalize_spec(spec1)
    assert isinstance(norm1["where"], list)
    validate(spec1)

    spec2 = {"type": "percent", "measure": "revenue", "where": {"field": "shift", "op": "eq", "value": "morning"},
             "compare": {"kind": "pct_vs", "where": {"field": "shift", "op": "eq", "value": "afternoon"}}}
    norm2 = normalize_spec(spec2)
    assert isinstance(norm2["compare"]["where"], list)
    validate(spec2)

    text = '```json\n{"type": "number", "measure": "qty", "where": {"field": "item", "op": "eq", "value": "A"}}\n```'
    extracted, status = extract_spec(text)
    assert status == "ok" and isinstance(extracted["where"], list)


def test_normalize_spec_relative_month_and_short_where():
    from datamate.parse.extract import normalize_spec
    s = normalize_spec({"type": "percent", "measure": "order_count", "period": {"kind": "month", "month": "this_month"},
                        "compare": {"kind": "pct_vs", "where": [{"shift": "afternoon"}]}})
    assert s["period"] == {"kind": "this_month"}
    assert s["compare"]["where"] == [{"field": "shift", "op": "eq", "value": "afternoon"}]
    keep = normalize_spec({"type": "number", "measure": "revenue", "period": {"kind": "month", "month": "2025-04"},
                           "where": [{"bogus": 1}]})
    assert keep["period"] == {"kind": "month", "month": "2025-04"} and keep["where"] == [{"bogus": 1}]


def test_cut_off_reply_falls_back_to_the_last_drafted_spec():
    from datamate.parse.extract import extract_spec
    draft = ('think... ```json\n{"type": "number", "measure": "qty"}\n``` hmm, maybe ```json\n'
             '{"type": "number", "measure": "revenue"}\n``` wait, let me rec')
    spec, status = extract_spec(draft, truncated=True)
    assert status == "ok" and spec["measure"] == "revenue"
    assert extract_spec("think... no draft yet, let me", truncated=True) == (None, "invalid_json")
    assert extract_spec(draft, truncated=False)[0]["measure"] == "revenue"  # finished replies: unchanged (last block wins)


def test_until_today_is_a_state_not_the_orders_of_today():
    from datamate.parse.question_contract import extract_contract as E
    from datamate.parse.extract import normalize_spec
    assert E("Các đơn đặt tháng 3/2026, tới hôm nay đã chở đi bao nhiêu thùng?", "2026-04-01", {}).temporal_payload == {"kind": "month", "month": "2026-03"}
    assert E("Tính đến hôm nay, có bao nhiêu đơn bán chịu?", "2026-04-01", {}).temporal_kind is None
    assert E("Hôm nay bán được bao nhiêu đơn?", "2026-04-01", {}).temporal_kind == "today"
    assert normalize_spec({"type": "number", "measure": "order_count", "period": "all"})["period"] == {"kind": "all"}


def test_a_time_used_as_a_filter_value_is_not_forced_onto_the_period():
    from test_exec import make_canon
    from datamate.parse.guard_checkpoint import validate_and_repair_candidate as ev
    from datamate.parse.question_contract import extract_contract as E
    q = "Tính tới hnay, có mấy đơn bán chịu mà ngày phải trả còn sau hôm nay?"
    assert E(q, "2026-03-19", {}).temporal_kind is None
    q2 = "Tính đến hôm nay, có mấy đơn ghi ngày phải trả trong tháng 3/2026?"
    c = E(q2, "2026-03-19", {})
    assert c.temporal_payload == {"kind": "month", "month": "2026-03"}
    spec = {"type": "number", "measure": "order_count", "where": [{"field": "status", "op": "eq", "value": "2026-03"}], "period": {"kind": "all"}}
    _, fixed, _, events = ev(spec, None, c, make_canon(), q2, "2026-03-19")
    assert fixed["period"] == {"kind": "all"} and "temporal_month_aligned" not in events


def test_rewrite_is_shown_next_to_the_question_only_when_given():
    from datamate.parse.prompt import user_prompt
    from datamate.parse.rewrite import clean
    base = user_prompt({}, [], "dthu hqua bnhiu", "2026-01-02")
    assert "restated" not in base
    assert "Question: dthu hqua bnhiu" in user_prompt({}, [], "dthu hqua bnhiu", "2026-01-02", rewrite="Doanh thu hôm qua là bao nhiêu?")
    assert "restated in standard Vietnamese" in user_prompt({}, [], "dthu hqua bnhiu", "2026-01-02", rewrite="Doanh thu hôm qua là bao nhiêu?")
    assert clean("<think>x</think>\nCâu hỏi viết lại: \"Doanh thu hôm qua là bao nhiêu?\"") == "Doanh thu hôm qua là bao nhiêu?"
