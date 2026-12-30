"""G2 fallback code agent (docs/experiments/2026-10-29-generalisation-probe.md §3). One shot per sample: the model writes one
pandas block over the canonical tables (`tables`) plus the raw files; it is run once in the sandbox (60 s, no repair).
Never reads answers.jsonl. Rows: <out>/samples.jsonl, resumable per (id, sample)."""
import argparse
import concurrent.futures as cf
import json
import pickle
import sys
import tempfile
import time
import zlib
from pathlib import Path

from datamate.agent import split_think, workers
from datamate.llm import Req
from datamate.parse.run import SAMPLING, agree, configure, read_jsonl
from datamate.prompt import ANSWER_RULE, CONTRACT_RULES, SYSTEM_HEAD, readme
from datamate.sandbox import extract_code, run_code

VERSION = "g2-v1"
PASSTHROUGH_PROBLEMS = ("unclassified table", "unmapped README description", "file not listed in README")

# the contract of agent A, minus its raw-preview line, plus what G2 adds
CONTRACT = ("".join(ln for ln in CONTRACT_RULES.splitlines(True) if "preview" not in ln) + ANSWER_RULE + """- `tables` is also pre-defined: a dict name -> pandas DataFrame of the business's canonical tables (schema below). Prefer it; `status` is one of completed, cancelled, returned, shipping. Read raw files under DATA_DIR only for what the pass-through list names.
- Reply with short reasoning, then exactly ONE ```python fenced block. It is run once (60 s); there is no second attempt, so make it correct and self-contained.
""")


def seed_for(qid, sample, seed_offset):
    return zlib.crc32(f"{qid}|{sample}|{seed_offset}".encode()) % 2**31


def system_prompt(rulebook_text):
    """Shared prefix, identical for every question: the split's rulebook + the code contract."""
    return SYSTEM_HEAD + rulebook_text + "\n=== OUTPUT CONTRACT ===\n" + CONTRACT


def schema_text(tables):
    return "\n".join(f"- {name} ({len(df)} rows): " + ", ".join(f"{c} {df[c].dtype}" for c in df.columns if not c.startswith("source_"))
                     for name, df in tables.items())


def passthrough_text(problems):
    """Raw files / sheets canonical() did not classify and columns it left unmapped (from its `problems`)."""
    out = []
    for p in problems:
        kind = p["problem"]
        if kind not in PASSTHROUGH_PROBLEMS:
            continue
        where = f"file {p['file']!r}" + (f" sheet {p['sheet']!r}" if p.get("sheet") else "")
        if kind == "unclassified table":
            out.append(f"- {where}: not in `tables`; columns: {', '.join(map(str, p['columns']))}")
        elif kind == "unmapped README description":
            out.append(f"- {where} column {p['column']!r}: README says {p['description']!r}; kept raw in `tables`, role unclear")
        else:
            out.append(f"- {where}: not listed in the README, not in `tables`")
    return "\n".join(out) or "(none)"


def business_block(biz_dir, canon):
    return (f"=== BUSINESS README ===\n{readme(biz_dir)}\n\n=== PROFILE (canonical tables) ===\n"
            f"{json.dumps(canon['profile'], ensure_ascii=False, separators=(',', ':'))}\n\n"
            f"=== CANONICAL SCHEMA (`tables`) ===\n{schema_text(canon['tables'])}\n\n"
            f"=== PASS-THROUGH (raw files under DATA_DIR) ===\n{passthrough_text(canon['problems'])}")


def messages(system, block, question, as_of):
    return [{"role": "system", "content": system},
            {"role": "user", "content": f"{block}\n\nHôm nay (as_of_date): {as_of}\nCâu hỏi: {question}"}]


def _clusters(rows):
    ok = [r for r in sorted(rows, key=lambda r: r["sample"]) if r["status"] == "ok"]
    cl = []
    for r in ok:
        for c in cl:
            if agree(r["answer"], c[0]["answer"]):
                c.append(r)
                break
        else:
            cl.append([r])
    return cl


def _vote(rows, k):
    cl = _clusters(rows)
    best = max(cl, key=lambda c: (len(c), -c[0]["sample"]), default=None)
    return best[0]["answer"] if best and len(best) >= k else None


def a2(rows):
    """>= 2 of a question's executed answers agree (`agree` = score_one both ways): the agreed answer, else None."""
    return _vote(rows, 2)


def a3(rows):
    """All 3 samples executed and agree: the agreed answer, else None."""
    return _vote(rows, 3) if len(rows) == 3 else None


def a1(rows):
    """Branch H A1: largest agreement cluster over the executed rows, size >= 2 and strictly larger than any other, else None."""
    cl = sorted(_clusters(rows), key=len, reverse=True)
    return cl[0][0]["answer"] if cl and len(cl[0]) >= 2 and (len(cl) == 1 or len(cl[1]) < len(cl[0])) else None


def run(llm, questions, canon, split, out_file, meta, seed_offset=0, samples=3, chunk=60):
    split = Path(split)
    configure(llm, True)
    done = {}
    if Path(out_file).exists():
        for r in read_jsonl(out_file):
            if r["seed_offset"] != seed_offset or r["prompt_version"] != VERSION:
                raise ValueError(f"{out_file} holds rows of another seed_offset/prompt version: {r['id']} {r['sample']}")
            done[(r["id"], r["sample"])] = r
    system = system_prompt((split / "rulebook.md").read_text(encoding="utf-8"))
    blocks = {b: business_block(split / "data" / b, canon[b]) for b in sorted({q["business_id"] for q in questions})}
    td = tempfile.mkdtemp(prefix="g2_tables_")
    pickles = {}
    for b in blocks:
        pickles[b] = Path(td) / f"{b}.pkl"
        pickles[b].write_bytes(pickle.dumps(canon[b]["tables"]))
    todo = [(q, s) for q in questions for s in range(1, samples + 1) if (q["id"], s) not in done]

    def execute(q, g):
        if g.finish == "overflow":
            return {"status": "overflow", "answer": None, "error": "prompt does not fit", "code": None, "think": 0, "exec": 0.0}
        visible, think = split_think(g.text, truncated=g.finish == "length")
        code, fenced = extract_code(visible)
        if not fenced:
            return {"status": "no_block", "answer": None, "error": "no python block", "code": None, "think": think, "exec": 0.0}
        r = run_code(code, split / "data" / q["business_id"], split / "calendar.csv", q["as_of_date"], tables_path=pickles[q["business_id"]])
        err = "" if r["status"] == "ok" else (r["detail"] or r["stderr"])[-600:]
        return {"status": r["status"], "answer": r["answer"], "error": err, "code": code, "think": think, "exec": r["elapsed"]}

    for i in range(0, len(todo), chunk):
        part, t0 = todo[i:i + chunk], time.time()
        gens = llm.generate([Req(q["id"], s, messages(system, blocks[q["business_id"]], q["question"], q["as_of_date"]),
                                 seed_for(q["id"], s, seed_offset)) for q, s in part])
        dt = (time.time() - t0) / len(part)
        with cf.ThreadPoolExecutor(max_workers=workers()) as pool:
            res = list(pool.map(lambda qg: execute(*qg), [(q, g) for (q, _), g in zip(part, gens, strict=True)]))
        with open(out_file, "a", encoding="utf-8") as f:
            for (q, s), g, x in zip(part, gens, res, strict=True):
                row = {"id": q["id"], "business_id": q["business_id"], "sample": s, "seed_offset": seed_offset, "status": x["status"],
                       "answer": x["answer"], "error": x["error"], "code": x["code"], "n_prompt_tokens": g.n_prompt, "n_gen_tokens": g.n_gen,
                       "finish": g.finish, "thinking_chars": x["think"], "turns": 1, "elapsed": dt + x["exec"],
                       "prompt_version": VERSION, "model": meta["model"], "revision": meta["revision"], "thinking": True,
                       "sampling": SAMPLING[True]}
                done[(q["id"], s)] = row
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return done


def main(argv=None, mod=None):
    mod = mod or sys.modules[__name__]  # the module whose run / VERSION to use (fallback2 reuses this CLI)
    from datamate.norm.canon import canonical
    from datamate.predict import _revision, _version, make_llm

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--ids", required=True)
    ap.add_argument("--seed-offset", type=int, default=0)
    ap.add_argument("--g3", help="g3_roles.json of the parse run, so both paths see the same canonical tables")
    ap.add_argument("--hide", help="JSON {question_id: [measure, ...]}: rule-hidden variants (fallback2 only)")
    a = ap.parse_args(argv)
    split, out = Path(a.split), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    by_id = {q["id"]: q for q in read_jsonl(split / "questions.jsonl")}
    ids = json.loads(Path(a.ids).read_text(encoding="utf-8"))
    if missing := [i for i in ids if i not in by_id]:
        raise ValueError(f"ids not in questions.jsonl: {missing[:5]}")
    questions = [by_id[i] for i in ids]
    g3 = json.loads(Path(a.g3).read_text(encoding="utf-8")) if a.g3 else {}
    canon = {b: canonical(split / "data" / b, g3.get(b)) for b in sorted({q["business_id"] for q in questions})}
    meta = {"config": cfg, "prompt_version": mod.VERSION, "model": cfg["model"], "sampling": SAMPLING[True], "seed_offset": a.seed_offset,
            "revision": _revision(cfg["model"]) if cfg["backend"] == "vllm" else None, "lora": cfg.get("lora"), "n_questions": len(questions),
            "versions": {p: _version(p) for p in ("vllm", "torch", "transformers", "pandas")},
            "start": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "end": None}
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    kw = {"hide": json.loads(Path(a.hide).read_text(encoding="utf-8"))} if a.hide else {}
    mod.run(make_llm(cfg), questions, canon, split, out / "samples.jsonl", meta, a.seed_offset, **kw)
    meta["end"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
