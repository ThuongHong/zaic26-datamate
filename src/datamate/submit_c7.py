"""C7 submission path (the pipeline measured as runs/r8): G3 roles + Ornith parse with adaptive samples, then per question
repair -> contract -> validated vote (semantic_guard) -> /result/submission.jsonl and /result/logs/<id>.json.

usage: python -m datamate.submit_c7 parse|decide|loop --split /data --out /result [--config configs/prod_c7.json] [--assets assets]
`parse` writes a valid all-abstain submission first, then runs the parse (out/work/parse/out/samples.jsonl, resumable) and
re-decides after every saved batch, so answers reach submission.jsonl while the parse is still running. `decide` alone
rebuilds submission.jsonl and the logs from the samples on disk. A question with no sample yet, or with no candidate the vote
accepts, is written as abstain. `loop` runs the durable code agent (datamate.loop) with the time left (DATAMATE_DEADLINE) on the
questions datamate.route sends it: C7 abstentions, every question of a business C7 is unfamiliar with (its unanswerables are
withheld unless the loop decides), and C7 answers resting on the open-table measure.
"""
import argparse
import collections
import copy
import json
import math
import re
import time
from pathlib import Path

from datamate import route as RT
from datamate.submit import _ensure_outside, questions_of, read_jsonl, write_atomic

C7_FAMILIES = {"catalog", "composition", "price_event"}  # parse/evidence_repair families, all on (as in the r8 replays)
_CANON = {}  # business id -> canonical tables (built once per process)
_DONE = {}  # question id -> (sample numbers decided on, submission line): a question whose samples did not change is not re-decided


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# the answer shape each type takes (spec 7.1, rulebook answer formats); a date is a day, or a month for a month question
WELL_FORMED = {
    "number": _num, "percent": _num, "boolean": lambda v: isinstance(v, bool),
    "string": lambda v: isinstance(v, str) and v.strip() != "",
    "date": lambda v: isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", v) is not None,
    "list": lambda v: isinstance(v, list),
    "table": lambda v: isinstance(v, dict) and isinstance(v.get("columns"), list) and isinstance(v.get("rows"), list)
    and all(isinstance(r, list) and len(r) == len(v["columns"]) for r in v["rows"]),
}


def _line(qid, ans):
    if not isinstance(ans, dict) or ans.get("type") in (None, "abstain"):
        return {"id": qid, "type": "abstain"}
    if ans["type"] == "unanswerable":
        return {"id": qid, "type": "unanswerable", "reason": str(ans.get("reason") or ans.get("answer") or "Dữ liệu không đủ để trả lời.")}
    ok = WELL_FORMED.get(ans["type"])
    if ok is None or not ok(ans.get("answer")):  # an answer not of its declared type (a number answered as a list) is wrong
        return {"id": qid, "type": "abstain"}  # whatever it holds: abstain
    return {"id": qid, "type": ans["type"], "answer": ans["answer"]}


def _canon(split, biz, roles):
    if biz not in _CANON:
        from datamate.norm.canon import canonical
        try:
            c = canonical(split / "data" / biz, roles.get(biz))
        except Exception:  # noqa: BLE001 - G3 roles the canon cannot use: rule roles, as the parse did
            if not roles.get(biz):
                raise
            c = canonical(split / "data" / biz, None)
        c["_rulebook_text"] = (split / "rulebook.md").read_text(encoding="utf-8")
        c["_c7_round5_families"] = set(C7_FAMILIES)
        _CANON[biz] = c
    return _CANON[biz]


def _fresh(candidate, canon, q):
    """The candidate's answer from its spec with the current code (parse/extract.run_spec, as the replays compute it)."""
    from datamate.parse.extract import run_spec
    if not candidate.get("spec"):
        return candidate
    status, ans, err = run_spec(copy.deepcopy(candidate["spec"]), canon, q["as_of_date"], tuple(candidate.get("hidden") or ()),
                                question=q["question"])
    return {**candidate, "status": status, "answer": ans, "error": err}


def _reasoning(text, thinking):
    """The model's reasoning in one generated text, as generated: what precedes </think> (None when thinking was off)."""
    if not text or thinking in (False, "False"):
        return None
    return text.split("</think>", 1)[0].removeprefix("<think>") if "</think>" in text else text


def _thinking(rows):
    """Every model call's reasoning for the question, in call order (sample order; a call retried without thinking keeps the
    first call's reasoning). None when no call reasoned. Samples written before full texts were kept hold the tail only."""
    out = []
    for r in rows:
        retry = r.get("adaptive_retry") or {}
        texts = [(retry.get("original_text"), r.get("thinking"))] if retry else []
        texts.append((r.get("raw"), r.get("thinking") if not retry.get("selected") else False))
        out += [x for x in (_reasoning(t, th) for t, th in texts) if x]
    return out or None


def _elapsed_ms(rows, decide_s):
    """Wall-clock ms from the question entering its first batch to its answer: the union of the batches its samples ran in
    (each batch counted whole, as the guideline asks under batching) plus its decide time."""
    spans = sorted(tuple(r["batch"]) for r in rows if r.get("batch"))
    total, end = 0.0, None
    for a, b in spans:
        if end is None or a > end:
            total, end = total + (b - a), b
        elif b > end:
            total, end = total + (b - end), b
    total += sum(float(r.get("elapsed") or 0) for r in rows if not r.get("batch"))  # older samples: their share of a batch
    return max(0, int(round((total + decide_s) * 1000)))


def decide(split, out):
    """Rebuild submission.jsonl and the logs; serialised across processes (two loop shards decide after their rounds)."""
    import fcntl

    (Path(out) / "work").mkdir(parents=True, exist_ok=True)
    with open(Path(out) / "work" / ".decide.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _decide(split, out)


def _parse_dirs(out):
    """The parse output folders: work/parse/out and, when the parse ran one process per GPU, its shard*/ folders."""
    work = Path(out) / "work" / "parse" / "out"
    return [work, *sorted(p for p in work.glob("shard*") if p.is_dir())]


def _roles(out):
    roles = {}
    for d in _parse_dirs(out):
        if (d / "g3_roles.json").exists():
            roles.update(json.loads((d / "g3_roles.json").read_text(encoding="utf-8")))
    return roles


_RULEC = {}  # files -> mtimes of the compiled-measure registries installed in this process


def _load_rulec(split, out, qs, roles):
    """Install the measures the parse compiled from this split's novel rulebook rows (datamate.rulec), once per change.
    None on train: no registry file, nothing loaded."""
    from datamate import rulec as RC
    import os
    files = [d / "rulec" / "measures.json" for d in _parse_dirs(out) if (d / "rulec" / "measures.json").exists()]
    if os.environ.get("DATAMATE_RULEC", "1") == "0":
        files = []
    key = tuple((str(f), f.stat().st_mtime) for f in files)
    if not files or _RULEC.get("key") == key:
        return
    as_of = {}
    for q in qs:
        as_of[q["business_id"]] = max(as_of.get(q["business_id"], ""), q["as_of_date"])
    bizs = {b for f in files for e in json.loads(f.read_text(encoding="utf-8"))["measures"].values() for b in e["businesses"]}
    RC.load(None, split, {b: _canon(split, b, roles) for b in sorted(bizs & set(as_of))}, as_of, files)
    _RULEC["key"] = key


def _decide(split, out):
    from datamate.parse.question_contract import extract_contract
    from datamate.parse.semantic_guard import validated_vote

    split, out = Path(split), Path(out)
    work = out / "work" / "parse" / "out"
    qs = questions_of(split)
    samples = collections.defaultdict(list)
    for d in _parse_dirs(out):
        if (d / "samples.jsonl").exists():
            for s in read_jsonl(d / "samples.jsonl"):
                samples[s["id"]].append(s)
    roles = _roles(out)
    _load_rulec(split, out, qs, roles)
    (out / "logs").mkdir(parents=True, exist_ok=True)
    lines, counts, specs = [], collections.Counter(), {}
    for q in qs:
        rows = sorted(samples.get(q["id"], []), key=lambda r: r["sample"])
        key = tuple(r["sample"] for r in rows)
        if q["id"] in _DONE and _DONE[q["id"]][0] == key:
            lines.append(_DONE[q["id"]][1])
            specs[q["id"]] = _DONE[q["id"]][2]
            counts[lines[-1]["type"] if lines[-1]["type"] in ("abstain", "unanswerable") else "answer"] += 1
            continue
        t0, ans, meta, err = time.time(), None, {}, None
        if rows:
            try:
                canon = _canon(split, q["business_id"], roles)
                cands = [_fresh(r, canon, q) for r in rows]
                contract = extract_contract(q["question"], q["as_of_date"], canon)
                ans, meta = validated_vote(cands, contract, canon, q["question"], q["as_of_date"])
            except Exception as e:  # noqa: BLE001 - one bad business/question abstains, the run goes on
                ans, err = None, f"{type(e).__name__}: {e}"
        line = _line(q["id"], ans)
        if line["type"] == "abstain" and isinstance(ans, dict) and ans.get("type") not in (None, "abstain"):
            meta = {**meta, "decision": "malformed_answer"}  # the log keeps the voted answer under "output"
        lines.append(line)
        sel = next((c for c in meta.get("candidates") or [] if c.get("selection") == "selected"), None)
        specs[q["id"]] = sel["repair"]["spec"] if sel else None
        if rows and err is None:
            _DONE[q["id"]] = (key, line, specs[q["id"]])
        counts[line["type"] if line["type"] in ("abstain", "unanswerable") else "answer"] += 1
        (out / "logs" / f"{q['id']}.json").write_text(json.dumps({
            "id": q["id"], "answer": {k: v for k, v in line.items() if k != "id"}, "elapsed_ms": _elapsed_ms(rows, time.time() - t0),
            "thinking": _thinking(rows),
            # the DSL spec the vote chose, run by a packaged function on this question's business data
            "code": "src/datamate/parse/extract.py::run_spec" if sel else None,
            "inputs": {"spec": sel["repair"]["spec"], "data_dir": str(split / "data" / q["business_id"]),
                       "as_of_date": q["as_of_date"]} if sel else None,
            "output": sel["answer"] if sel else None,
            "decision": meta.get("decision"), "winning_votes": meta.get("winning_votes"), "error": err,
            "candidates": [{"sample": c.get("sample"), "selection": c.get("selection"), "spec": c["repair"].get("spec"),
                            "answer": c.get("answer"), "hard_violations": c.get("hard_violations"), "ungrounded": c.get("ungrounded")}
                           for c in meta.get("candidates") or []],
            "samples": [{k: r.get(k) for k in ("sample", "status", "answer", "error", "elapsed", "spec")} for r in rows],
        }, ensure_ascii=False, default=str), encoding="utf-8")
    (out / "work").mkdir(parents=True, exist_ok=True)
    fam = RT.familiarity(lines, qs, {q for q, r in samples.items() if r}, specs)
    (out / "work" / "familiarity.json").write_text(json.dumps(fam, indent=1), encoding="utf-8")
    queue = RT.to_loop(lines, qs, fam, specs)
    write_atomic(out / "work" / "loop_queue.jsonl", queue)
    lines = _with_loop(out, lines, counts, {x["id"]: x["why"] for x in queue})
    write_atomic(out / "submission.jsonl", lines)
    print(f"decide: {len(lines)} lines {dict(counts)}", flush=True)


def _kind(x):
    return x["type"] if x["type"] in ("abstain", "unanswerable") else "answer"


def _with_loop(out, lines, counts, why):
    """Routed questions (datamate.route) take the loop's answer when it decided (work/loop/decisions.json); a C7
    unanswerable in an unfamiliar business is withheld (abstain) until then, once a loop has started. The log keeps C7's line and gains the loop record."""
    dec = {}
    for f in sorted((out / "work" / "loop").glob("decisions*.json")):  # one file per loop shard
        dec.update(json.loads(f.read_text(encoding="utf-8")))
    res, ran = [], (out / "work" / "loop").is_dir()  # a loop that never started withholds nothing
    for x in lines:
        w = why.get(x["id"])
        src = RT.source(dec.get(x["id"]), w, ran) if w else "c7"
        if src == "c7":
            res.append(x)
            continue
        d, c7 = dec.get(x["id"]), x
        x = _line(x["id"], d["answer"]) if src == "loop" else {"id": x["id"], "type": "abstain"}
        counts[_kind(c7)] -= 1
        counts[("loop_" if src == "loop" else "withheld_") + _kind(x)] += 1
        log = out / "logs" / f"{x['id']}.json"
        rec = json.loads(log.read_text(encoding="utf-8")) if log.exists() else {"id": x["id"]}
        rec.update(answer={k: v for k, v in x.items() if k != "id"}, c7_answer=c7, routed=w)
        if src == "loop":
            rec.update(code=d.get("code"), output=d["answer"], elapsed_ms=int((rec.get("elapsed_ms") or 0) + 1000 * d.get("seconds", 0)),
                       loop={k: d.get(k) for k in ("votes", "runs", "seconds")} | {"journal": f"work/loop/{x['id']}.jsonl"})
        log.write_text(json.dumps(rec, ensure_ascii=False, default=str), encoding="utf-8")
        res.append(x)
    return res


def loop(a):
    """Durable code-agent loop (datamate.loop) on the routed questions (work/loop_queue.jsonl), until DATAMATE_DEADLINE (epoch s) or
    --loop-seconds from now. Decisions are saved and merged into submission.jsonl after every round."""
    import os

    from datamate import loop as LP
    from datamate.predict import _revision, make_llm

    split, out = Path(a.split), Path(a.out)
    deadline = float(os.environ.get("DATAMATE_DEADLINE") or time.time() + a.loop_seconds)
    decide(split, out)
    queue = read_jsonl(out / "work" / "loop_queue.jsonl")[a.shard::a.shards]  # interleaved: each shard gets every priority
    by_id = {q["id"]: q for q in questions_of(split)}
    qs = [by_id[r["id"]] for r in queue]
    tag = f".{a.shard}" if a.shards > 1 else ""
    print(f"loop: {len(qs)} questions {dict(collections.Counter(r['why'] for r in queue))}, {deadline - time.time():.0f}s left", flush=True)
    if not qs or deadline - time.time() < 120:
        return
    roles = _roles(out)
    canon = {b: _canon(split, b, roles) for b in sorted({q["business_id"] for q in qs})}
    cfg = json.loads(Path(a.loop_config).read_text(encoding="utf-8"))
    hide = json.loads(Path(a.hide).read_text(encoding="utf-8")) if a.hide else None
    work = out / "work" / "loop"
    work.mkdir(parents=True, exist_ok=True)
    (work / f"run_meta{tag}.json").write_text(json.dumps({
        "version": LP.VERSION, "model": cfg["model"], "revision": cfg.get("revision") or (_revision(cfg["model"]) if cfg["backend"] == "vllm" else None),
        "config": cfg, "window": cfg.get("window"), "max_steps": LP.MAX_STEPS, "runs": [LP.MIN_RUNS, LP.MAX_RUNS], "seed": "crc32(loop|id|run|step)",
        "start": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "deadline": deadline, "hide": bool(hide), "shard": [a.shard, a.shards]},
        indent=1), encoding="utf-8")

    def on_round(res):
        tmp = work / f"decisions{tag}.json.tmp"
        tmp.write_text(json.dumps(res, ensure_ascii=False, default=str), encoding="utf-8")
        tmp.replace(work / f"decisions{tag}.json")
        decide(split, out)

    on_round(LP.solve(make_llm(cfg), qs, canon, split, work, deadline, hide, on_round, window=cfg.get("window")))


def parse(a):
    from datamate.parse import run as parse_run

    _ensure_outside(a.split, a.out)
    out, qs = Path(a.out), questions_of(a.split)
    work = out / "work" / "parse" / "out"
    work.mkdir(parents=True, exist_ok=True)
    (out / "logs").mkdir(exist_ok=True)
    if not (out / "submission.jsonl").exists():  # valid all-abstain file until the first decide overwrites it
        write_atomic(out / "submission.jsonl", [{"id": q["id"], "type": "abstain"} for q in qs])
    ids = out / "work" / "ids.json"
    if a.shards > 1:  # one process per GPU: whole businesses per shard (G3 maps a business once), balanced by question count
        n = collections.Counter(q["business_id"] for q in qs)
        load, mine = [0] * a.shards, set()
        for b in sorted(n, key=lambda b: (-n[b], b)):
            k = load.index(min(load))
            load[k] += n[b]
            if k == a.shard:
                mine.add(b)
        qs = [q for q in qs if q["business_id"] in mine]
        work, ids = work / f"shard{a.shard}", out / "work" / f"ids.shard{a.shard}.json"
        work.mkdir(parents=True, exist_ok=True)
    ids.write_text(json.dumps([q["id"] for q in qs]), encoding="utf-8")
    assets = Path(a.assets)
    parse_run.main(["--split", a.split, "--out", str(work), "--config", a.config, "--ids", str(ids),
                    "--dsl", str(assets / "dsl.md"), "--pool", *sorted(str(p) for p in assets.glob("pool_*.jsonl"))],
                   on_batch=lambda: decide(a.split, a.out))
    decide(a.split, a.out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", choices=["parse", "decide", "loop"])
    ap.add_argument("--split", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", default="configs/prod_c7.json")
    ap.add_argument("--assets", default="assets")
    ap.add_argument("--loop-config", default="configs/loop_c7.json")
    ap.add_argument("--loop-seconds", type=float, default=3600, help="loop budget when DATAMATE_DEADLINE is unset")
    ap.add_argument("--hide", help="loop evaluation only: JSON {question_id: [measure]} hidden from the helper library")
    ap.add_argument("--shard", type=int, default=0, help="parse / loop: this process's share (one per GPU)")
    ap.add_argument("--shards", type=int, default=1)
    a = ap.parse_args(argv)
    t0 = time.time()
    {"parse": parse, "loop": loop}.get(a.stage, lambda a: decide(a.split, a.out))(a)
    print(f"{a.stage}: {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
