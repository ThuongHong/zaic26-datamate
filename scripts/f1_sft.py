"""F1 SFT data (docs/experiments/2026-11-02-distil.md §2): one row per gold-correct G2 trajectory = the context the model saw before
its final generation + that generation. Failed turns are rewritten as fallback2.solve fed them back (code only, "(no code block)").
  PYTHONPATH=scripts python scripts/f1_sft.py RUN_DIR... [--hide hide.json ...] [--max 1100]
Loss is on `completion` only, so failed turns and tool output are masked by construction."""
import argparse
import collections
import json
import random
import re
from pathlib import Path

from p1_score import read

from datamate.agent import split_think
from datamate.fallback2 import FAKE_IMPORT
from datamate.sandbox import extract_code
from datamate.score import score_one

FOLDS = Path("docs/experiments/2026-11-01-harness-h/folds.json")
PREV = re.compile(r"\AYour previous code:\n```python\n(.*)\n```\nfailed \(", re.DOTALL)
BYPASS = re.compile(r"\bdatamate\b|\bcodehelp\b|\bMEASURE_FN\b|\bR\._")  # the sandbox has datamate on sys.path: a hidden helper could be reached directly
PROMPT_CPT, COMPLETION_CPT = 3.13, 3.58  # chars per token, measured from the teacher's token counts


def rebuild(messages):
    """-> (prompt_messages, completion). Every assistant turn but the last becomes what the model was shown at inference."""
    if messages[-1]["role"] != "assistant":
        raise ValueError("trajectory does not end with an assistant turn")
    out = []
    for i, m in enumerate(messages[:-1]):
        if m["role"] == "assistant":
            fb = PREV.match(messages[i + 1]["content"]) if i + 1 < len(messages) and messages[i + 1]["role"] == "user" else None
            if not fb:
                raise ValueError("assistant turn not followed by a feedback turn")
            m = {"role": "assistant", "content": f"```python\n{fb.group(1)}\n```" if fb.group(1) else "(no code block)"}
        out.append(m)
    return out, messages[-1]["content"]


def norm_code(completion, fake=True):
    """Final code as fallback2.attempt extracts it, without comments, blank lines and trailing spaces."""
    code = extract_code(split_think(completion)[0])[0]
    code = FAKE_IMPORT.sub("", code) if fake else code
    return "\n".join(s for s in (re.sub(r"\s*#.*$", "", ln).rstrip() for ln in code.splitlines()) if s)


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None


def build(runs, gold, folds, hides, max_rows=1100, per_key=3, seed=0):
    drop, cands = collections.Counter(), collections.defaultdict(list)
    for run in map(Path, runs):
        biz = {(r["id"], r["sample"]): r["business_id"] for r in read(run / "out" / "samples.jsonl")}
        for t in read(run / "out" / "samples.traj.jsonl"):
            if t["status"] != "ok":
                drop["status_" + t["status"]] += 1
            elif score_one(t["answer"], gold[t["id"]]) != 1:
                drop["wrong"] += 1
            elif BYPASS.search(norm_code(t["messages"][-1]["content"], fake=False)):
                drop["helper_bypass"] += 1
            else:
                if folds.get(biz[t["id"], t["sample"]], 4) > 3:
                    raise ValueError(f"{t['id']}: business {biz[t['id'], t['sample']]} is not in folds 0-3")
                hidden = sorted(t.get("hidden", hides.get(t["id"], ())))
                prompt, comp = rebuild(t["messages"])
                cands[f"{t['id']}|{','.join(hidden)}"].append(
                    {"key": f"{t['id']}|{','.join(hidden)}", "id": t["id"], "hidden": hidden, "source_run": run.name, "prompt_messages": prompt, "completion": comp})
    rng, keep = random.Random(seed), {}
    for k in sorted(cands):
        seen, rows = set(), []
        for r in cands[k]:
            c = norm_code(r["completion"])
            if c in seen:
                drop["dup_code"] += 1
            elif len(rows) >= per_key:
                drop["per_key_cap"] += 1
            else:
                seen.add(c)
                rows.append(r)
        rng.shuffle(rows)
        keep[k] = rows
    order = sorted(keep)
    rng.shuffle(order)
    sel = []
    for rnd in range(per_key):  # round-robin over keys
        for k in order:
            if rnd < len(keep[k]):
                if len(sel) < max_rows:
                    sel.append(keep[k][rnd])
                else:
                    drop["global_cap"] += 1
    return sel, drop


def stats(rows, drop):
    pc = [sum(len(m["content"]) for m in r["prompt_messages"]) for r in rows]
    cc = [len(r["completion"]) for r in rows]
    tok = [p / PROMPT_CPT + c / COMPLETION_CPT for p, c in zip(pc, cc, strict=True)]
    q = lambda xs: {f"p{int(p * 100)}": round(pct(xs, p)) for p in (0.1, 0.5, 0.9)}
    return {"rows": len(rows), "dropped": dict(drop), "keys": len({r["key"] for r in rows}),
            "rows_per_key": dict(sorted(collections.Counter(collections.Counter(r["key"] for r in rows).values()).items())),
            "prompt_chars": q(pc), "completion_chars": q(cc), "est_tokens": q(tok),
            "frac_le_8192": sum(t <= 8192 for t in tok) / len(tok), "frac_le_12288": sum(t <= 12288 for t in tok) / len(tok),
            "chars_per_token": {"prompt": PROMPT_CPT, "completion": COMPLETION_CPT}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--hide", nargs="*", default=[], help="{id: [measure]} maps for runs whose trajectories carry no `hidden`")
    ap.add_argument("--gold", default="data/train/answers.jsonl")
    ap.add_argument("--out", default="runs/f1")
    ap.add_argument("--max", type=int, default=1100)
    a = ap.parse_args(argv)
    gold = {g["id"]: g for g in read(a.gold)}
    hides = {k: v for f in a.hide for k, v in json.loads(Path(f).read_text()).items()}
    rows, drop = build(a.runs, gold, json.loads(FOLDS.read_text()), hides, a.max)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "sft.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    st = {**stats(rows, drop), "runs": a.runs, "max": a.max}
    (out / "sft_stats.json").write_text(json.dumps(st, indent=1) + "\n")
    print(json.dumps(st, indent=1))


if __name__ == "__main__":
    main()
