"""scripts/holdout_agg.py --abstain-ids: sorted ids of questions whose FINAL (decide) answer is None, nothing else."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import c_submit as C
import holdout_agg as H

from datamate import guard as G


def test_abstain_ids_are_final_decisions_sorted_ids_only(tmp_path, monkeypatch):
    split = tmp_path / "split"
    split.mkdir()
    qs = [{"id": i, "business_id": "b1", "question": "q", "as_of_date": "2025-01-01"} for i in ("q3", "q1", "q2")]
    (split / "questions.jsonl").write_text("".join(json.dumps(q) + "\n" for q in qs))
    (split / "rulebook.md").write_text("# T\n")
    gold = tmp_path / "answers.jsonl"
    gold.write_text("".join(json.dumps({"id": q["id"], "type": "number", "answer": 5, "business_id": "b1"}) + "\n" for q in qs))
    run = tmp_path / "run"
    run.mkdir()
    ans = {"type": "number", "answer": 5}
    (run / "samples.jsonl").write_text("".join(json.dumps({"id": i, "sample": s, "arm": "P-main", "status": "ok", "answer": ans, "spec": {}, "error": "", "business_id": "b1"}) + "\n"
                                               for i in ("q3", "q1", "q2") for s in (1, 2, 3)))
    (run / "g3_roles.json").write_text("{}")
    ids = tmp_path / "ids.json"
    ids.write_text(json.dumps(["q3", "q1", "q2"]))
    monkeypatch.setattr(H, "SPLIT", split)
    monkeypatch.setattr(C, "norm_flags", lambda *a: {})
    monkeypatch.setattr(G, "parse_rulebook", lambda t: {})
    monkeypatch.setattr(C, "decide", lambda rows, q, rb, norm=None: (None, "term:x", False, False) if q["id"] != "q1" else (ans, None, False, False))
    out = tmp_path / "ab.json"
    H.main(["--samples", str(run / "samples.jsonl"), "--ids", str(ids), "--answers", str(gold), "--out", str(tmp_path / "agg.json"),
            "--abstain-ids", str(out), "--decide"])
    assert json.loads(out.read_text()) == ["q2", "q3"]
