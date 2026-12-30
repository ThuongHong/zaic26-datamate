"""scripts/f1_sft.py on synthetic trajectories: rebuild of failed turns, dedupe, caps, fold violation."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import f1_sft as S

from datamate.fallback2 import feedback

GOLD = {f"q{i}": {"id": f"q{i}", "type": "number", "answer": 5} for i in range(4)}
OK = {"type": "number", "answer": 5}
FOLDS = {"b0": 0, "b4": 4}


def code(c):
    return f"<think>t # {c}</think>\nreason\n```python\n{c}\n```"


def fb(c, status="error"):
    return {"role": "user", "content": feedback(c, {"status": status, "detail": "", "stderr": "boom"})}


def traj(qid, final, fails=(), status="ok", answer=OK, sample=1):
    m = [{"role": "system", "content": "S"}, {"role": "user", "content": "Q"}]
    for c in fails:  # None = a turn without a code block
        m += [{"role": "assistant", "content": "<think>x</think>no block" if c is None else code(c)}, fb(c or "", "no_block" if c is None else "error")]
    return {"id": qid, "sample": sample, "seed_offset": 0, "status": status, "answer": answer, "messages": m + [{"role": "assistant", "content": code(final)}]}


def write(tmp, name, trajs, biz="b0"):
    d = tmp / name / "out"
    d.mkdir(parents=True)
    (d / "samples.traj.jsonl").write_text("".join(json.dumps(t) + "\n" for t in trajs))
    (d / "samples.jsonl").write_text("".join(json.dumps({"id": t["id"], "sample": t["sample"], "business_id": biz}) + "\n" for t in trajs))
    return str(tmp / name)


def test_rebuild_feeds_failed_turns_as_inference_did():
    t = traj("q0", "answer = 1", fails=["x = (", None])
    prompt, comp = S.rebuild(t["messages"])
    assert [m["content"] for m in prompt if m["role"] == "assistant"] == ["```python\nx = (\n```", "(no code block)"]
    assert comp == code("answer = 1") and prompt[-1]["role"] == "user"


def test_build_dedupe_caps_and_drops(tmp_path):
    ts = [traj("q0", "answer = 5  # c1", sample=1), traj("q0", "answer = 5", sample=2), traj("q0", "a = 5\nanswer = a", fails=["x = ("], sample=3),
          traj("q0", "answer = 4+1", sample=4), traj("q0", "b = 5\nanswer = b", sample=5),
          traj("q0", "answer = 5", status="error", answer=None, sample=6), traj("q0", "answer = 9", answer={"type": "number", "answer": 9}, sample=7),
          traj("q1", "answer = 5"), traj("q2", "answer = 5")]
    run = write(tmp_path, "r", ts)
    rows, drop = S.build([run], GOLD, FOLDS, {"q1": ["revenue"]})
    assert [r["key"] for r in rows if r["id"] == "q0"].count("q0|") == 3 and {r["key"] for r in rows} == {"q0|", "q1|revenue", "q2|"}
    assert drop == {"dup_code": 1, "per_key_cap": 1, "status_error": 1, "wrong": 1}
    capped, drop = S.build([run], GOLD, FOLDS, {}, max_rows=4)
    assert len(capped) == 4 and drop["global_cap"] == 1 and {r["id"] for r in capped} == {"q0", "q1", "q2"}  # round-robin keeps every key first
    assert S.build([run], GOLD, FOLDS, {}, max_rows=4)[0] == capped
    st = S.stats(rows, drop)
    assert st["rows"] == 5 and st["rows_per_key"] == {1: 2, 3: 1} and st["frac_le_8192"] == 1.0


def test_fold_violation_raises(tmp_path):
    run = write(tmp_path, "r", [traj("q0", "answer = 5")], biz="b4")
    with pytest.raises(ValueError, match="folds 0-3"):
        S.build([run], GOLD, FOLDS, {})


def test_helper_bypass_is_dropped(tmp_path):
    ts = [traj("q0", "import datamate.exec.run as R\nanswer = R._leaf()"), traj("q1", "from datamate import codehelp\nanswer = 5"),
          traj("q2", "x = codehelp._S\nanswer = 5"), traj("q3", "answer = metric('revenue')")]
    rows, drop = S.build([write(tmp_path, "r", ts)], GOLD, FOLDS, {})
    assert drop == {"helper_bypass": 3} and [r["id"] for r in rows] == ["q3"]
