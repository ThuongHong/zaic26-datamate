"""Run the durable code-agent loop (datamate.loop) on train questions with hidden measures. No answers are read here: score the
decisions with scripts/loop_score.py where the gold is.

usage: loop_eval.py --split SPLIT --roles G3_ROLES.json --config LOOP_CONFIG --hide HIDE.json --out DIR [--seconds 5400]
                    [--max-runs 4] [--limit N]
HIDE = {question_id: [measure, ...]} (docs/experiments/2026-11-03-hide-proxy/hide.json, or the 120-task hide-eval.json); its
measures are removed from the helper library, so the loop must compute them from the tables, like a rule the DSL lacks.
Writes DIR/decisions.json (rewritten every round), DIR/journal/<id>.jsonl and DIR/run_meta.json.
"""
import argparse
import json
import time
from pathlib import Path

from datamate import loop as LP
from datamate.llm import StubLLM
from datamate.norm.canon import canonical
from datamate.parse.run import read_jsonl
from datamate.predict import make_llm


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", required=True)
    ap.add_argument("--roles", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--hide", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seconds", type=float, default=5400)
    ap.add_argument("--max-runs", type=int, default=4)
    ap.add_argument("--window", type=int, help="at most this many questions live at a time (default: all)")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--redecide", action="store_true", help="no model: rebuild the decisions from the journals with the current code")
    a = ap.parse_args()
    split, out = Path(a.split), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    hide = json.loads(Path(a.hide).read_text(encoding="utf-8"))
    by_id = {q["id"]: q for q in read_jsonl(split / "questions.jsonl")}
    qs = [by_id[i] for i in sorted(hide)][:a.limit]
    roles = json.loads(Path(a.roles).read_text(encoding="utf-8"))
    canon = {b: canonical(split / "data" / b, roles.get(b)) for b in sorted({q["business_id"] for q in qs})}
    for c in canon.values():
        c["_rulebook_text"] = (split / "rulebook.md").read_text(encoding="utf-8")
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    deadline = time.time() + a.seconds
    if not a.redecide:
        (out / "run_meta.json").write_text(json.dumps({"version": LP.VERSION, "config": cfg, "max_steps": LP.MAX_STEPS,
                                                       "runs": [LP.MIN_RUNS, a.max_runs], "window": a.window, "n": len(qs), "seconds": a.seconds,
                                                       "start": time.strftime("%Y-%m-%dT%H:%M:%S%z")}, indent=1), encoding="utf-8")

    def save(res):
        tmp = out / "decisions.json.tmp"
        tmp.write_text(json.dumps(res, ensure_ascii=False, default=str), encoding="utf-8")
        tmp.replace(out / "decisions.json")
        n = sum(r["answer"] is not None for r in res.values())
        print(f"round: decided {n}/{len(res)} at {time.strftime('%H:%M:%S')}", flush=True)

    llm = StubLLM(lambda m, q, t: "") if a.redecide else make_llm(cfg)
    save(LP.solve(llm, qs, canon, split, out / "journal", 0 if a.redecide else deadline, {q["id"]: hide[q["id"]] for q in qs}, save,
                  max_runs=a.max_runs, window=a.window))
    print("=== LOOP_EVAL_DONE", flush=True)


if __name__ == "__main__":
    main()
