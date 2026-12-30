"""Parser probe run loop. Never reads answers.jsonl. Rows: <out>/samples.jsonl, resumable per (id, arm, sample)."""
import argparse
import collections
import hashlib
import json
import os
import time
import zlib
from pathlib import Path

from datamate import rulec as RC
from datamate.exec.spec import EXEC_ONLY_MEASURES, MEASURES
from datamate.guard import enabled, parse_rulebook, split_rules
from datamate.llm import Req
from datamate.parse.extract import extract_spec, run_spec
from datamate.parse.mask import retrieve, without_measures
from datamate.parse.period_fix import repair
from datamate.parse import rewrite as RW
from datamate.parse.prompt import VERSION, build, feedback
from datamate.parse.semantic_contract import contract as semantic_contract
from datamate.parse.value_hints import candidates as value_hints
from datamate.parse.values import candidates
from datamate.parse.vocab import hide_dsl, vocabulary
from datamate.parse.vn_text import restore
from datamate.score import score_one

# pre-registered Qwen3 recommended settings; max_tokens comes from the model config (4096)
SAMPLING = {True: {"temperature": 0.6, "top_p": 0.95, "top_k": 20}, False: {"temperature": 0.7, "top_p": 0.8, "top_k": 20}}
RAW_CHARS = 4000
EXPR_ASSET = "assets/c_dsl_expr.md"  # lever E section, appended to the DSL text when the parse config has "expr": true; relative to cwd like arm addenda


def load_dsl(path, cfg):
    text = Path(path).read_text(encoding="utf-8")
    return text + "\n\n" + Path(EXPR_ASSET).read_text(encoding="utf-8") if cfg.get("expr") else text


def read_jsonl(p):
    out = []
    for x in Path(p).read_text(encoding="utf-8").splitlines():
        if x.strip():
            try:
                out.append(json.loads(x))
            except json.JSONDecodeError:  # a line another parse shard is still writing (decide reads every shard)
                continue
    return out


def load_pool(spec_files, questions):
    """Pool entries {id, business_id (None = synthetic, never excluded), as_of_date, spec, question}; question text from the pool file, else the split's questions."""
    q = {r["id"]: r["question"] for r in questions}
    pool = [{**{k: r[k] for k in ("id", "as_of_date", "spec")}, "business_id": r.get("business_id"), "question": r["question"] if "question" in r else q[r["id"]]}
            for f in spec_files for r in read_jsonl(f)]
    if len({p["id"] for p in pool}) != len(pool):
        raise ValueError("duplicate ids in pool")
    return pool


def seed_for(qid, sample):
    return zlib.crc32(f"{qid}|{sample}".encode()) % 2**31


def agree(a, b):
    return score_one(a, b) == 1 and score_one(b, a) == 1


DRAW = 100  # sample-number stride between independent draws (arm "draws")


def need_third(rows):
    """X15: stop at 2 when both executed and agree; a 3rd sample can only matter if >= 1 executed."""
    ok = [r["answer"] for r in rows if r["status"] == "ok"]
    return len(ok) == 1 or (len(ok) == 2 and not agree(*ok))


def configure(llm, thinking):
    if hasattr(llm, "kw"):  # VLLMChat: one engine, per-arm thinking flag and sampling
        llm.kw["enable_thinking"] = thinking
        llm.cfg.update((llm.cfg.get("arm_sampling") or {}).get(str(thinking).lower()) or SAMPLING[thinking],
                       enable_thinking=thinking)  # arm_sampling: the model card's sampling (e.g. Gemma 4)


def run_arm(llm, arm, questions, canon, pool, dsl, out_file, meta, chunk=120, vocab=None, hide=None, addendum="", on_batch=None, rules=""):  # vocab: str or callable(hidden) -> str; hide: {qid: [measure]}
    thinking, extra, rescue = arm["thinking"], arm.get("extra"), arm.get("rescue")  # extra [a, b]: only samples a..b, unconditionally (Branch H A1)
    if rescue and (extra or arm["samples"] != 3):
        raise ValueError("rescue needs samples: 3 and no extra")
    rp = arm.get("reparse")  # [a, b]: samples a..b for questions with no ok sample in 1..7, addendum text in the system message (D1)
    if rp and (extra or not 7 < rp[0] <= rp[1]):
        raise ValueError("reparse must be [a, b] with 7 < a <= b and no extra")
    S = None if extra else arm["samples"]
    if not extra and S not in (1, 3):
        raise ValueError(f"samples must be 1 or 3, got {S}")
    draws = arm.get("draws", 1)  # independent repeats of the adaptive procedure below; draw d has samples DRAW * d + 1..10
    if draws > 1 and extra:
        raise ValueError("draws needs no extra")
    configure(llm, thinking)
    rows = collections.defaultdict(dict)
    if out_file.exists():
        for r in read_jsonl(out_file):
            if r["arm"] == arm["name"]:
                rows[r["id"]][r["sample"]] = r
    hide = hide or {}
    rewrites = {}
    if arm.get("rewrite"):  # probe 1b: the parser LLM restates each question in standard Vietnamese before parsing it
        rw_file = out_file.parent / "rewrite.jsonl"
        rewrites = RW.load(rw_file)
        todo = [q for q in questions if q["id"] not in rewrites]
        if todo:
            configure(llm, False)
            cfg = getattr(llm, "cfg", {})
            saved = {k: cfg[k] for k in ("temperature", "max_tokens") if k in cfg}
            cfg.update(temperature=0.0, max_tokens=256)
            try:
                gens = llm.generate([Req(q["id"], 0, RW.messages(q["question"]), seed_for(q["id"], 0)) for q in todo])
            finally:
                cfg.update(saved)
                configure(llm, thinking)
            with open(rw_file, "a", encoding="utf-8") as f:
                for q, g in zip(todo, gens, strict=True):
                    rewrites[q["id"]] = RW.clean(g.text)
                    f.write(json.dumps({"id": q["id"], "question": q["question"], "rewrite": rewrites[q["id"]]}, ensure_ascii=False) + "\n")

    words = {}

    def data_words(b):
        """Lower-case words written in the business's text cells (names of items, groups, customers, staff ...): restore()
        leaves them as written."""
        if b not in words:
            import re
            ws = set()
            for t in canon[b]["tables"].values():
                for c in getattr(t, "columns", ()):
                    if t[c].dtype == object:
                        for v in t[c].dropna().astype(str).unique()[:20000]:
                            ws.update(re.findall(r"[^\W_]+", v.lower()))
            words[b] = frozenset(ws)
        return words[b]

    def examples_for(q):
        candidates = without_measures(pool, hide.get(q["id"], ()))
        if os.environ.get("DATAMATE_G2_LOOP") == "1" and sum(p.get("business_id") != q["business_id"] for p in candidates) < 2:
            return []
        return retrieve(q["question"], q["id"], q["business_id"], candidates, arm["fewshot"])

    prompts = {q["id"]: build(hide_dsl(dsl, hide.get(q["id"], ())), thinking, canon[q["business_id"]]["profile"],
                              examples_for(q),
                              restore(q["question"], data_words(q["business_id"])), q["as_of_date"], candidates(q["question"], canon[q["business_id"]]),
                              vocab=vocab(tuple(hide.get(q["id"], ()))) if callable(vocab) else vocab,
                              rewrite=rewrites.get(q["id"]), typed=q["question"], rules=rules)
               for q in questions}
    if dump := os.environ.get("DATAMATE_DUMP_PROMPTS"):  # SFT data (scripts/sft_build.py): the exact base prompts, no generation
        with open(dump, "a", encoding="utf-8") as f:
            for qid, m in prompts.items():
                f.write(json.dumps({"id": qid, "messages": m}, ensure_ascii=False) + "\n")
        return
    by_id = {q["id"]: q for q in questions}

    fb = arm.get("rescue_feedback")  # [a, b]: these rescue samples see samples 1-3 (feedback pilot, docs/experiments/2026-11-04-overhaul.md)
    if fb and not (rescue and rescue[0] <= fb[0] <= fb[1] <= rescue[1]):
        raise ValueError("rescue_feedback must lie inside rescue")
    is_fb = lambda s: bool(fb) and fb[0] <= s % DRAW <= fb[1]

    vh = bool(arm.get("value_hints"))
    is_rp = lambda s: bool(rp) and rp[0] <= s % DRAW <= rp[1]

    def prompt_of(qid, s):
        m = prompts[qid]
        if is_rp(s) and addendum:  # system message only: samples 1-7 keep the byte-identical prompt
            m = [{**m[0], "content": m[0]["content"] + "\n\n" + addendum}, *m[1:]]
        if not (is_fb(s) or is_rp(s)):
            return m
        extra, o = "", s - s % DRAW  # feedback and hints come from the same draw
        if vh:  # earlier samples' not-found errors -> closest real values (B3 lever 1)
            h = value_hints([r for k, r in sorted(rows[qid].items()) if o < k < s], canon[by_id[qid]["business_id"]])
            extra = "\n\n" + h if h else ""
        return [*m[:-1], {**m[-1], "content": m[-1]["content"] + feedback([rows[qid][o + k] for k in (1, 2, 3) if o + k in rows[qid]]) + extra}]

    def gen(todo):
        for i in range(0, len(todo), chunk):
            part, t0 = todo[i:i + chunk], time.time()
            reqs = [Req(q, s, prompt_of(q, s), seed_for(
                by_id[q]["question"] + "|" + by_id[q]["as_of_date"] if os.environ.get("DATAMATE_G2_LOOP") == "1" else q, s
            )) for q, s in part]
            gens = llm.generate(reqs)
            retries = {}
            if thinking and arm.get("retry_no_thinking") and hasattr(llm, "kw"):
                retry_indices = []
                for idx, g in enumerate(gens):
                    _, parsed = extract_spec(g.text, g.finish == "length", getattr(llm, "cfg", {}).get("think_markers"))
                    if g.finish == "length" or parsed == "invalid_json":
                        retry_indices.append(idx)
                if retry_indices:
                    sampling = {k: llm.cfg[k] for k in ("temperature", "top_p", "top_k") if k in llm.cfg}
                    configure(llm, False)
                    llm.cfg.update(sampling)
                    try:
                        retry_gens = llm.generate([reqs[i] for i in retry_indices])
                    finally:
                        configure(llm, thinking)
                    for idx, retry in zip(retry_indices, retry_gens, strict=True):
                        original = gens[idx]
                        _, retry_status = extract_spec(retry.text, False, getattr(llm, "cfg", {}).get("think_markers"))
                        retries[idx] = {"trigger": "length" if original.finish == "length" else "invalid_json",
                                        "original_finish": original.finish, "original_gen_tokens": original.n_gen,
                                        "original_text": original.text,
                                        "retry_finish": retry.finish, "retry_gen_tokens": retry.n_gen,
                                        "retry_status": retry_status, "retry_text": retry.text,
                                        "selected": retry_status == "ok" and retry.finish != "length"}
                        if retries[idx]["selected"]:
                            gens[idx] = retry
            t1 = time.time()
            dt = (t1 - t0) / len(part)  # includes retry wall time
            with open(out_file, "a", encoding="utf-8") as f:
                for idx, ((qid, s), g) in enumerate(zip(part, gens, strict=True)):
                    q = by_id[qid]
                    spec, status = (None, "overflow") if g.finish == "overflow" else extract_spec(
                        g.text, g.finish == "length" and thinking, getattr(llm, "cfg", {}).get("think_markers"))
                    ans, err = None, ""
                    spec_raw = spec
                    if spec is not None:
                        spec = repair(spec, q["question"], q["as_of_date"], rulebook=canon[q["business_id"]].get("_rulebook_text"))
                        status, ans, err = run_spec(spec, canon[q["business_id"]], q["as_of_date"], hide.get(qid, ()), question=q["question"])
                    row = {"id": qid, "business_id": q["business_id"], "arm": arm["name"], "sample": s,
                           "prompt_version": VERSION + ("+expr" if meta.get("config", {}).get("expr") else ""), "model": meta["model"], "revision": meta["revision"],
                           "thinking": thinking, "n_prompt_tokens": g.n_prompt, "n_gen_tokens": g.n_gen,
                           "finish": g.finish, "elapsed": dt, "batch": [t0, t1], "raw": g.text, "spec": spec,
                           **({"spec_raw": spec_raw} if spec != spec_raw else {}), "status": status, "answer": ans, "error": err, **({"hidden": hide[qid]} if hide.get(qid) else {}), **({"feedback": True} if is_fb(s) else {}), **({"reparse": True} if is_rp(s) else {}), **({"rewrite": rewrites.get(qid)} if rewrites else {}), **({"value_hints": True} if vh else {}), **({"adaptive_retry": retries[idx]} if idx in retries else {}), **({"draft": True} if g.finish == "length" and spec_raw is not None else {})}
                    rows[qid][s] = row
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            if on_batch is not None:
                on_batch()

    ids = [q["id"] for q in questions]
    if extra:
        return gen([(i, s) for s in range(extra[0], extra[1] + 1) for i in ids if s not in rows[i]])
    for o in range(0, DRAW * draws, DRAW):
        _draw(o, ids, rows, gen, S, rescue, rp)


def _draw(o, ids, rows, gen, S, rescue, rp):
    """One adaptive draw, samples o+1..o+10: 2 samples, a 3rd unless both executed and agree, rescue samples when 1-3 give
    no agreed answer, re-parse samples when 1-7 still give none."""
    gen([(i, o + s) for s in range(1, min(S, 2) + 1) for i in ids if o + s not in rows[i]])
    if S == 3:
        gen([(i, o + 3) for i in ids if o + 3 not in rows[i] and need_third([rows[i][o + 1], rows[i][o + 2]])])
    if rescue:  # A1: samples a..b for questions whose samples 1-3 give no R1 answer (parse_analyze.majority)
        ok = lambda i: [rows[i][o + s]["answer"] for s in (1, 2, 3) if o + s in rows[i] and rows[i][o + s]["status"] == "ok"]
        abst = [i for i in ids if not any(agree(a, b) for k, a in enumerate(ok(i)) for b in ok(i)[k + 1:])]
        gen([(i, o + s) for s in range(rescue[0], rescue[1] + 1) for i in abst if o + s not in rows[i]])
    if rp:  # D1: questions that still have no agreed answer from samples 1-7
        from datamate import fallback as F
        def needs_d1(i):
            rs = [rows[i][s] for s in sorted(rows[i]) if o < s <= o + 7]
            ok_s = [r["answer"] for r in rs if r["status"] == "ok"]
            if len(ok_s) < 2:
                return True
            base_ok = [r["answer"] for r in rs if r["sample"] <= o + 3 and r["status"] == "ok"]
            if any(agree(a, b) for k, a in enumerate(base_ok) for b in base_ok[k + 1:]):
                return False
            if F.a1(rs) is not None:
                return False
            return True
        unresolved = [i for i in ids if needs_d1(i)]
        gen([(i, o + s) for s in range(rp[0], rp[1] + 1) for i in unresolved if o + s not in rows[i]])

def main(argv=None, on_batch=None):
    from datamate.norm.canon import canonical
    from datamate.norm.llm_roles import VERSION as G3_VERSION
    from datamate.norm.llm_roles import map_all
    from datamate.predict import _revision, _version, make_llm

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--ids", required=True)
    ap.add_argument("--pool", nargs="+", required=True, help="jsonl files {id, business_id, as_of_date, spec}")
    ap.add_argument("--dsl", required=True)
    ap.add_argument("--roles", help="experiments: json {business: roles} used instead of running G3 (copied to out/g3_roles.json)")
    ap.add_argument("--hide", help="json {question_id: [measure]}: simulate questions whose measure does not exist (P-hide)")
    ap.add_argument("--rulec-cards", help="train proxy only: json [{section, row}] compiled (datamate.rulec) as if they were novel rows")
    a = ap.parse_args(argv)
    split, out = Path(a.split), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    qs = read_jsonl(split / "questions.jsonl")
    by_id = {q["id"]: q for q in qs}
    ids = json.loads(Path(a.ids).read_text(encoding="utf-8"))
    if missing := [i for i in ids if i not in by_id]:
        raise ValueError(f"ids not in questions.jsonl: {missing[:5]}")
    questions = [by_id[i] for i in ids]
    pool, dsl = load_pool(a.pool, qs), load_dsl(a.dsl, cfg)
    parsed = parse_rulebook((split / "rulebook.md").read_text(encoding="utf-8"))
    vocab = lambda h=(): vocabulary(parsed, hide=h)  # only primitives this split's rulebook enables
    rules = split_rules(parsed)  # the split's own definitions beyond train, read by the parser (empty on train)
    pool = without_measures(pool, {m for m in MEASURES if f"measure:{m}" not in enabled(parsed)} | EXEC_ONLY_MEASURES)  # no example of a measure this rulebook disables or the prompt does not teach (keeps the samples 1-7 prompts byte-identical)
    hide = json.loads(Path(a.hide).read_text(encoding="utf-8")) if a.hide else {}
    if bad := sorted({m for ms in hide.values() for m in ms} - MEASURES):
        raise ValueError(f"--hide: unknown measures {bad}")
    adds = {p: Path(p).read_text(encoding="utf-8") for arm in cfg["arms"] for p in arm.get("addendum", ())}  # relative to cwd, like --dsl
    llm = make_llm(cfg)
    bs = sorted({q["business_id"] for q in questions})
    # writes out/g3_roles.json + g3_problems.jsonl (+ onboard_trace.jsonl with g3_onboard: health-check re-asks)
    if a.roles:
        g3 = json.loads(Path(a.roles).read_text(encoding="utf-8"))
        Path(out).mkdir(parents=True, exist_ok=True)
        (Path(out) / "g3_roles.json").write_text(json.dumps(g3, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        g3 = map_all(llm, split, bs, out, onboard=cfg.get("g3_onboard", False)) if cfg.get("g3") else {}
    canon = {}
    for b in bs:  # one business's files never stop the others: G3 roles, then rule roles, else its questions abstain
        for roles in ([g3.get(b), None] if g3.get(b) else [None]):
            try:
                canon[b] = canonical(split / "data" / b, roles)
                break
            except Exception as e:  # noqa: BLE001
                print(f"canon {b} ({'G3' if roles else 'rule'} roles) failed: {type(e).__name__}: {e}", flush=True)
    questions = [q for q in questions if q["business_id"] in canon]
    rulebook_text = (split / "rulebook.md").read_text(encoding="utf-8")
    for c in canon.values():  # rulebook-defined repairs and guards read the split's own rulebook (period_fix.RULEBOOK_CUES)
        c["_rulebook_text"] = rulebook_text
    # measures compiled from the rows this split adds beyond TRAIN (none on train: nothing compiled, prompt unchanged)
    as_of = {}
    for q in questions:
        as_of[q["business_id"]] = max(as_of.get(q["business_id"], ""), q["as_of_date"])
    from datamate.exec.run import Ctx
    for b, c in canon.items():  # a shop whose orders cannot make the sales view: say so, the order measures refuse there
        try:
            err = Ctx(c, as_of.get(b) or "2100-01-01").__dict__.get("sales_error")
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {e}"
        if err:
            c["profile"]["sales_view"] = (f"none ({str(err)[:120]}): revenue / order / customer / item measures refuse in this "
                                          "shop; answer from open_tables with raw")
    only = None
    if a.rulec_cards:
        only = [{"section": c["section"], "row": c["row"], "text": parsed[c["section"]]["rows"][c["row"]]["text"],
                 "id": hashlib.sha1(f"{c['section']}|{c['row']}".encode()).hexdigest()[:8]}
                for c in json.loads(Path(a.rulec_cards).read_text(encoding="utf-8"))]
    if (only or RC.cards(parsed)) and os.environ.get("DATAMATE_RULEC", "0") == "1":  # off by default: not shipped (STATE 2026-11-16)
        try:
            if (out / "rulec" / "measures.json").exists():  # a resumed parse keeps the measures its samples were drawn with
                RC.load(out, split, canon, as_of, [out / "rulec" / "measures.json"])
            else:
                configure(llm, True)
                RC.compile_split(llm, split, canon, as_of, parsed, out, hidden=tuple(sorted({m for ms in hide.values() for m in ms})), only=only)
        except Exception as e:  # noqa: BLE001 - compiled measures are optional: the parse goes on without them
            print(f"rulec failed, no compiled measures: {type(e).__name__}: {e}", flush=True)
            RC.install({})
    base_vocab = vocab
    vocab = lambda h=(): base_vocab(h) + RC.vocab_lines()
    meta = {"config": cfg, "prompt_version": VERSION, "rulec": {"version": RC.VERSION, "measures": sorted(RC.REGISTRY)}, "g3_version": G3_VERSION if cfg.get("g3") else None, "g3_onboard": cfg.get("g3_onboard", False), "model": cfg["model"], "sampling": {str(k): v for k, v in SAMPLING.items()},
            "revision": (cfg.get("revision") or _revision(cfg["model"])) if cfg["backend"] == "vllm" else None, "n_questions": len(questions), "addendum_sha256": {p: hashlib.sha256(t.encode()).hexdigest() for p, t in adds.items()},
            "split_rules": {"chars": len(rules), "sha256": hashlib.sha256(rules.encode()).hexdigest()},
            "hide_sha256": hashlib.sha256(Path(a.hide).read_bytes()).hexdigest() if a.hide else None,
            "roles_sha256": hashlib.sha256(Path(a.roles).read_bytes()).hexdigest() if a.roles else None,
            "versions": {p: _version(p) for p in ("vllm", "torch", "transformers", "pandas")},
            "start": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "end": None}
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    for arm in cfg["arms"]:
        run_arm(llm, arm, questions, canon, pool, dsl, out / "samples.jsonl", meta, vocab=vocab, hide=hide,
                addendum="\n\n".join(adds[p] for p in arm.get("addendum", ())), on_batch=on_batch, rules=rules)
    meta["end"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
