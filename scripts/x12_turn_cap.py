"""X3/X12 (exploratory, docs/research/synthesis_2026-10-29.md): PA and token cost if the agent were capped at
c turns, from existing P1 logs. A question whose answer came after turn c counts as abstain (conservative:
a capped agent might still answer). Usage: x12_turn_cap.py RUN [RUN ...] [--out FILE]"""
import argparse
import json
from pathlib import Path

from p1_score import TRAIN, read
from x1_analyze import load_run

from datamate.score import score_one


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args()
    ids = json.loads(Path("runs/p1/task_ids.json").read_text())
    refs = {r["id"]: r for r in read(TRAIN / "answers.jsonl")}
    res = {"label": "exploratory", "n_ids": len(ids), "runs": {}}
    for run in a.runs:
        r = load_run(run, ids)  # also checks logs exist and no leak
        logs = {i: json.loads(Path(run, "out", "logs", f"{i}.json").read_text()) for i in ids}
        rows = []
        for i, p in zip(ids, r["preds"]):
            ts = logs[i]["turns"]
            s = score_one(p, refs[i]) if p is not None and p["type"] != "abstain" else 0
            # an overflow turn (prompt over the context limit) generates nothing and logs no n_gen_tokens
            assert all("n_gen_tokens" in t or t["finish_reason"] == "overflow" for t in ts), i
            rows.append({"t": len(ts), "s": s, "gen": [int(t.get("n_gen_tokens", 0)) for t in ts],
                         "prompt": [int(t["n_prompt_tokens"]) for t in ts]})
        tot_gen = sum(sum(x["gen"]) for x in rows)
        tot_prompt = sum(sum(x["prompt"]) for x in rows)
        caps = {}
        for c in range(1, max(x["t"] for x in rows) + 1):
            kept = [x for x in rows if x["t"] <= c]
            caps[c] = {"pa": sum(x["s"] for x in kept) / len(rows),
                       "answered": sum(x["s"] != 0 for x in kept), "correct": sum(x["s"] == 1 for x in kept),
                       "gen_share": sum(sum(x["gen"][:c]) for x in rows) / tot_gen,
                       "prompt_share": sum(sum(x["prompt"][:c]) for x in rows) / tot_prompt}
        res["runs"][run] = {"turn_hist": {t: sum(x["t"] == t for x in rows) for t in sorted({x["t"] for x in rows})},
                            "caps": caps}
        print(run)
        for c, v in caps.items():
            print(f"  cap {c}: PA {v['pa']:+.4f}  answered {v['answered']}  correct {v['correct']}  "
                  f"gen {v['gen_share']:.2f}  prompt {v['prompt_share']:.2f}")
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
