"""Self-distillation SFT data for the parser (user decision 2026-11-12): train split only, the parser's own samples whose
spec executes to the train answer. Public is never used here (it is the held-out check).

usage: sft_build.py RUN_DIR REPLAY.jsonl OUT.jsonl [--split data/train] [--max-per-question 1]
RUN_DIR: a parse run on the train split (samples.jsonl, g3_roles.json, config.json); REPLAY: its replay with the current code
(r6_parallel --fresh-raw), whose candidates carry each sample's raw execution (parse.answer: the spec as written, syntax
normalised but no period_fix repair). Prompts are rebuilt by parse.run itself (DATAMATE_DUMP_PROMPTS, stub LLM, the run's own G3
roles, cached canonical data), so they are byte-identical to the prompts of samples 1-5. A sample is kept when it used that base
prompt (samples 1-5), stopped normally, kept its whole text (raw shorter than RAW_CHARS), and its spec *as written* scores 1
against the train answer, and no parse-time repair changed it (no spec_raw): the model learns specs that are right as it
wrote them, not ones the repair rules fixed. Per question the shortest such text.
Rows: {id, business_id, messages, completion}; the completion is the model's own output (thinking and spec).
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))


def dump_prompts(run, split, ids, rp):
    import datamate.norm.canon as canon_mod
    from datamate import predict
    from datamate.norm import llm_roles
    from datamate.parse import run as parse_run

    roles = json.loads((run / "g3_roles.json").read_text(encoding="utf-8"))
    llm_roles.map_all = lambda llm, split_dir, businesses, out_dir: {b: roles[b] for b in businesses if b in roles}
    predict.make_llm = lambda cfg: None
    canon_mod.canonical = lambda path, r: rp.cached_canonical(path, r, str(ROOT / "runs/guard-audit/canon-cache-r6"))
    cfg = json.loads((run / "config.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "ids.json").write_text(json.dumps(ids))
        (td / "config.json").write_text(json.dumps({**cfg, "arms": [{k: v for k, v in a.items() if k not in ("rescue", "rescue_feedback", "reparse", "addendum")}
                                                                    for a in cfg["arms"]]}))
        os.environ["DATAMATE_DUMP_PROMPTS"] = str(td / "prompts.jsonl")
        parse_run.main(["--split", str(split), "--out", str(td / "out"), "--config", str(td / "config.json"), "--ids", str(td / "ids.json"),
                        "--dsl", str(ROOT / "assets/dsl.md"), "--pool", *sorted(str(p) for p in (ROOT / "assets").glob("pool_*.jsonl"))])
        del os.environ["DATAMATE_DUMP_PROMPTS"]
        return {r["id"]: r["messages"] for r in map(json.loads, (td / "prompts.jsonl").open(encoding="utf-8"))}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run")
    ap.add_argument("replay")
    ap.add_argument("out")
    ap.add_argument("--split", default="data/train")
    ap.add_argument("--max-per-question", type=int, default=1)
    a = ap.parse_args()
    run, split = Path(a.run), Path(a.split)
    if "train" not in split.name:
        raise SystemExit("SFT data comes from the train split only (Public is the held-out check)")
    import ast
    import importlib.util

    from datamate.parse.run import RAW_CHARS
    from datamate.score import score_one
    spec_rp = importlib.util.spec_from_file_location("rp", ROOT / "scripts/c7_round6_replay.py")
    rp = importlib.util.module_from_spec(spec_rp)
    spec_rp.loader.exec_module(rp)

    qs = {q["id"]: q for q in map(json.loads, (split / "questions.jsonl").open(encoding="utf-8"))}
    gold = {g["id"]: g for g in map(json.loads, (split / "answers.jsonl").open(encoding="utf-8"))}

    def value(x):  # replay meta stores answers as str(dict) or dicts
        return ast.literal_eval(x) if isinstance(x, str) and x[:1] in "{[" else x

    right = set()  # (id, sample) whose spec as written executes to the train answer
    for row in map(json.loads, open(a.replay, encoding="utf-8")):
        for c in row["meta"].get("candidates") or []:
            ans = value((c.get("parse") or {}).get("answer"))
            if isinstance(ans, dict) and ans.get("type") not in (None, "unanswerable") and score_one(ans, gold[row["id"]]) == 1:
                right.add((row["id"], int(c["sample"])))
    keep = {}
    for r in map(json.loads, (run / "samples.jsonl").open(encoding="utf-8")):
        # "spec" is stored after the parse-time repairs; "spec_raw" (present when they changed it) is what the model wrote
        if r["sample"] <= 5 and r["finish"] == "stop" and len(r.get("raw") or "") < RAW_CHARS and "spec_raw" not in r \
                and (r["id"], r["sample"]) in right:
            keep.setdefault(r["id"], []).append(r)
    prompts = dump_prompts(run, split, sorted(keep), rp)
    n = 0
    with open(a.out, "w", encoding="utf-8") as f:
        for qid in sorted(keep):
            for r in sorted(keep[qid], key=lambda r: len(r["raw"]))[:a.max_per_question]:
                f.write(json.dumps({"id": qid, "business_id": qs[qid]["business_id"], "messages": prompts[qid], "completion": r["raw"]},
                                   ensure_ascii=False) + "\n")
                n += 1
    print(f"{n} rows from {len(keep)} questions ({len(right)} right samples) -> {a.out}")


if __name__ == "__main__":
    main()
