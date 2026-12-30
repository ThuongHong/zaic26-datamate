"""Submission pipeline (ticket 07). Stages, each its own process in predict.sh (a vLLM engine must be gone before the next starts):
  parse     DSL parse arm (3 samples + A1 rescue 4-7) incl. G3 roles   -> <out>/work/parse/out/{samples.jsonl,g3_roles.json}
  fallback  optional G2 code agent on the ids decide abstained on     -> <out>/work/g2/samples.jsonl
  decide    R1 + A1 + guards (scripts/c_submit.py) [+ fallback a2]    -> <out>/submission.jsonl, <out>/logs/<id>.json
Never reads answers.jsonl. Resumable: every stage appends to its samples file and skips rows it has."""
import argparse
import ast
import collections
import json
import os
import sys
import time
from pathlib import Path

from datamate import fallback as F
from datamate import guard as G
from datamate.parse import run as parse_run
from datamate.predict import submission_line
from datamate.sandbox import validate_answer

ARM = "P-q35"
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))  # c_submit lives in scripts/ (also copied into the image)


def _detect_arm(run, config_path=None):
    if arm := os.environ.get("DATAMATE_ARM"):
        return arm
    if run and (Path(run) / "out" / "samples.jsonl").exists():
        for r in read_jsonl(Path(run) / "out" / "samples.jsonl"):
            if "arm" in r:
                return r["arm"]
    if config_path and Path(config_path).exists():
        try:
            cfg = json.loads(Path(config_path).read_text(encoding="utf-8"))
            if arms := cfg.get("arms"):
                return arms[0].get("name", ARM)
        except Exception:
            pass
    return ARM


def read_jsonl(p):
    return parse_run.read_jsonl(p) if Path(p).exists() else []


def write_atomic(path, rows):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)


def questions_of(split):
    return read_jsonl(Path(split) / "questions.jsonl")


def _ensure_outside(split, out):
    split, out = Path(split).resolve(), Path(out).resolve()
    if split == out or split in out.parents:
        raise ValueError("output must be outside the input split")


def _validate_loop_assets(assets):
    manifest = Path(__file__).resolve().parents[2] / "configs" / "train_split.json"
    allowed = set(json.loads(manifest.read_text(encoding="utf-8"))["partitions"]["development"])
    pools = sorted(Path(assets).glob("pool_*.jsonl"))
    if not pools:
        raise ValueError("no development few-shot pools")
    for pool in pools:
        for row in read_jsonl(pool):
            business = row.get("business_id")
            if ((business is not None and business not in allowed)
                    or (business is None and row.get("source") != "synthetic")
                    or row.get("spec", {}).get("type") == "unanswerable"):
                raise ValueError(f"ineligible few-shot example in {pool}")


def stage_parse(a):
    _ensure_outside(a.split, a.out)
    out, qs = Path(a.out), questions_of(a.split)
    if os.environ.get("DATAMATE_G2_LOOP") == "1":
        from datamate.inference_runtime import pin_run
        _validate_loop_assets(a.assets)
        parse_cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
        agent_cfg = json.loads(Path(a.g2_config).read_text(encoding="utf-8"))
        if any(arm.get("fewshot") != "template" for arm in parse_cfg.get("arms", [])):
            raise ValueError("loop requires template retrieval without question-ID-dependent sampling")
        if parse_cfg.get("backend") == "vllm" or agent_cfg.get("backend") == "vllm":
            model = Path(parse_cfg["model"]).expanduser().resolve()
            if (parse_cfg.get("backend") != "vllm" or agent_cfg.get("backend") != "vllm"
                    or not model.is_dir() or not (model / "config.json").is_file()
                    or Path(agent_cfg["model"]).expanduser().resolve() != model):
                raise ValueError("loop requires the same staged local model for parser and agent")
            if not parse_cfg.get("revision") or parse_cfg["revision"] != agent_cfg.get("revision"):
                raise ValueError("loop requires the same pinned model revision for parser and agent")
        pin_run(a.split, out, {"parser": parse_cfg, "agent": agent_cfg}, Path(a.assets), [q["id"] for q in qs])
    (out / "work" / "parse" / "out").mkdir(parents=True, exist_ok=True)
    if os.environ.get("DATAMATE_G2_LOOP") == "1":
        from datamate.inference_runtime import recover_sample_tail
        recover_sample_tail(out / "work" / "parse" / "out" / "samples.jsonl")
    (out / "logs").mkdir(exist_ok=True)
    if not (out / "submission.jsonl").exists():  # valid all-abstain file until decide overwrites it
        write_atomic(out / "submission.jsonl", [{"id": q["id"], "type": "abstain"} for q in qs])
    ids = out / "work" / "ids.json"
    ids.write_text(json.dumps([q["id"] for q in qs]), encoding="utf-8")
    assets = Path(a.assets)
    parse_args = ["--split", a.split, "--out", str(out / "work" / "parse" / "out"), "--config", a.config, "--ids", str(ids),
                  "--dsl", str(assets / "dsl.md"), "--pool", *sorted(str(p) for p in assets.glob("pool_*.jsonl"))]
    if os.environ.get("DATAMATE_G2_LOOP") == "1":
        parse_run.main(parse_args, on_batch=lambda: stage_decide(a))
    else:
        parse_run.main(parse_args)


def _has_computation_evidence(row):
    """Reject obvious literal guesses; data use is a prerequisite, not proof of correctness."""
    if row.get("accessed_sources"):
        return True
    try:
        tree = ast.parse(row.get("code") or "")
    except SyntaxError:
        return False
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}
    return bool(names & {"tables", "metric", "valid_orders"})


def _fallback_candidate(ans, canon, row=None, business_dir=None, question_text=""):
    """Accept only well-formed outputs grounded in the available data views."""
    if not isinstance(ans, dict):
        return None
    while isinstance(ans.get("answer"), dict) and "answer" in ans["answer"] and "type" in ans["answer"]:
        ans = ans["answer"]
    if question_text:
        shaped, _ = G.shape(ans, question_text)
        if shaped is not None:
            ans = shaped
    if validate_answer(ans):
        return None
    if ans.get("type") == "unanswerable":
        from datamate.fallback2 import _unanswerable_evidence
        review = (row or {}).get("unanswerable_review") or {}
        rounds = review.get("rounds") or []
        if business_dir is None or review.get("passed") is not True or len(rounds) != 2:
            return None
        if not _unanswerable_evidence(ans, business_dir, review.get("initial_accessed_sources")):
            return None
        if any(r.get("status") != "ok" or not _unanswerable_evidence(r.get("answer"), business_dir, r.get("accessed_sources")) for r in rounds):
            return None
        return ans
    if os.environ.get("DATAMATE_G2_LOOP") == "1" and row is not None and not _has_computation_evidence(row):
        return None
    if ans.get("type") != "string":
        return ans
    value = ans.get("answer")
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    # A complete encoded JSON array is unambiguous; do not extract digits from prose.
    try:
        values = json.loads(value)
    except ValueError:
        values = None
    if isinstance(values, list):
        candidate = {"type": "list", "answer": values}
        return None if validate_answer(candidate) else candidate
    for table in canon.get("tables", {}).values():
        for col in table.columns:
            name = str(col).lower()
            if name in {"name", "staff", "customer", "item", "supplier"} or name.endswith(("_name", "_id", "_code")):
                if table[col].dropna().astype(str).str.strip().eq(value).any():
                    return ans
    return None


def _g2_samples(out):
    root = Path(out) / "work" / "g2"
    paths = [root / "samples.jsonl", *sorted(root.glob("round_*/samples.jsonl"))]
    rows = []
    for path in paths:
        if not path.exists():
            continue
        data = path.read_bytes()
        lines = data.splitlines(keepends=True)
        for i, line in enumerate(lines):
            try:
                rows.append(json.loads(line))
            except (ValueError, UnicodeError):
                if i == len(lines) - 1 and not line.endswith(b"\n"):
                    break  # interrupted final write; retain every complete earlier sample
                raise
    return rows


def decide_all(a):
    """-> (questions, lines, log, samples-by-id) from the parse (+ optional G2) samples."""
    import c_submit as C

    _ensure_outside(a.split, a.out)
    out, split = Path(a.out), Path(a.split)
    qs = questions_of(split)
    run = out / "work" / "parse"
    rulebook = G.parse_rulebook((split / "rulebook.md").read_text(encoding="utf-8"))
    arm = _detect_arm(run, getattr(a, "config", None))
    by = C.load_samples([run], arm)
    g3 = C.load_g3([run])
    C.reexec(by, qs, split, [run])
    norm = C.norm_flags(split, sorted({q["business_id"] for q in qs}), g3)
    cov = C.coverage_flags(split, sorted({q["business_id"] for q in qs}), g3)
    lines, log = C.build(qs, by, rulebook, norm=norm, cov=cov)
    if os.environ.get("DATAMATE_G2_FALLBACK") == "1":  # only fills abstains, only with 2-of-3 agreement of the code agent
        g2 = collections.defaultdict(list)
        for r in _g2_samples(out):
            g2[r["id"]].append(r)
        from datamate.norm.canon import canonical
        roles = C.load_g3([run])
        for i, q in enumerate(qs):
            # Guarded abstentions may only be replaced by reviewed unanswerable.
            if log[i]["status"] != "abstain" or not g2.get(q["id"]):
                continue
            canon = canonical(split / "data" / q["business_id"], roles.get(q["business_id"]))
            checked = []
            for row in g2.get(q["id"], []):
                candidate = _fallback_candidate(row.get("answer"), canon, row, split / "data" / q["business_id"], q.get("question", "")) if row.get("status") == "ok" else None
                checked.append({**row, "status": "ok" if candidate is not None else "rejected", "answer": candidate})
            vote = F.a1 if os.environ.get("DATAMATE_G2_LOOP") == "1" else F.a2
            if (ans := vote(checked)) is not None:
                if log[i]["reason"] not in {"no_exec", "r1_disagree"} and ans.get("type") != "unanswerable":
                    continue
                lines[i], log[i] = submission_line({"id": q["id"], "answer": ans}), {"id": q["id"], "status": "answered", "reason": None, "a1": False, "g2": True}
                if ans.get("type") == "unanswerable":
                    lines[i]["reason"] = ans["reason"]
    return qs, lines, log, by


def stage_decide(a, changed_ids=None):
    qs, lines, log, by = decide_all(a)
    out = Path(a.out)
    (out / "logs").mkdir(exist_ok=True)
    g2 = collections.defaultdict(list)
    for row in _g2_samples(out):
        g2[row["id"]].append(row)
    for q, line, lg in zip(qs, lines, log, strict=True):
        if changed_ids is not None and q["id"] not in changed_ids:
            continue
        rows = by.get(q["id"], [])
        ok = next((r for r in sorted(rows, key=lambda r: r["sample"]) if r["status"] == "ok" and submission_line({"id": q["id"], "answer": r["answer"]}) == line), None)
        (out / "logs" / f"{q['id']}.json").write_text(json.dumps(
            {"id": q["id"], "answer": line, "elapsed": sum(r["elapsed"] for r in rows) + sum(r.get("elapsed", 0) for r in g2.get(q["id"], [])), "code": ok["spec"] if ok else None,
             "output": ok["answer"] if ok else None, **lg, "samples": [{k: r[k] for k in ("sample", "status", "answer", "error", "elapsed", "spec")} for r in rows],
             "agent_samples": g2.get(q["id"], []), "agent_elapsed": sum(r.get("elapsed", 0) for r in g2.get(q["id"], []))},
            ensure_ascii=False), encoding="utf-8")
    write_atomic(out / "submission.jsonl", lines)
    write_atomic(out / "submission.log.jsonl", log)
    print(f"{len(lines)} lines", dict(collections.Counter(r["reason"].split(":")[0] if r["reason"] else "answered" for r in log)))


def stage_fallback(a):
    from datamate import fallback2

    _ensure_outside(a.split, a.out)
    out = Path(a.out)
    abst = {r["id"] for r in read_jsonl(out / "submission.log.jsonl") if r["status"] == "abstain"}
    g2 = out / "work" / "g2"
    g2.mkdir(parents=True, exist_ok=True)
    if not abst:
        return
    cfg = json.loads(Path(a.g2_config).read_text(encoding="utf-8"))
    if lora := os.environ.get("DATAMATE_G2_LORA"):
        cfg["lora"] = {"path": lora, "name": "f2", "max_lora_rank": 16}
    (g2 / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    ids = [q["id"] for q in questions_of(a.split) if q["id"] in abst]
    (g2 / "ids.json").write_text(json.dumps(ids), encoding="utf-8")
    g3 = out / "work" / "parse" / "out" / "g3_roles.json"
    fallback2.main(["--split", a.split, "--out", str(g2), "--config", str(g2 / "config.json"), "--ids", str(g2 / "ids.json"), "--seed-offset", "0",
                    *(["--g3", str(g3)] if g3.exists() else [])])


def stage_fallback_loop(a):
    """Retry unresolved questions with one loaded model until deadline or completion."""
    from datamate import fallback2
    from datamate.norm.canon import canonical
    from datamate.predict import make_llm
    import c_submit as C

    split, out = Path(a.split).resolve(), Path(a.out).resolve()
    if split == out or split in out.parents:
        raise ValueError("output must be outside the input split")
    deadline = float(os.environ.get("DATAMATE_DEADLINE", time.time() + 21600))
    cfg = json.loads(Path(a.g2_config).read_text(encoding="utf-8"))
    if cfg.get("backend") == "vllm":
        model = Path(cfg["model"]).expanduser().resolve()
        parser_cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
        if not model.is_dir() or not (model / "config.json").is_file():
            raise ValueError("loop requires an already staged local inference model")
        if Path(parser_cfg["model"]).expanduser().resolve() != model:
            raise ValueError("loop requires the same inference model as the parser")
    if time.time() >= deadline:
        return
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["DATAMATE_G2_FALLBACK"] = "1"
    qs = questions_of(split)
    roles = C.load_g3([out / "work" / "parse"])
    selected = {r["id"] for r in read_jsonl(out / "submission.log.jsonl") if r["status"] == "abstain"}
    if not selected:
        return
    canon = {b: canonical(split / "data" / b, roles.get(b)) for b in sorted({q["business_id"] for q in qs if q["id"] in selected})}
    if time.time() >= deadline:
        return
    llm = make_llm(cfg)
    root = out / "work" / "g2"
    root.mkdir(parents=True, exist_ok=True)
    prior = [int(p.name[6:]) for p in root.glob("round_[0-9]*") if p.name[6:].isdigit()]
    round_num = max(prior, default=-1) + 1
    meta = {"model": cfg["model"], "revision": cfg.get("revision"), "config": cfg, "prompt_version": fallback2.VERSION}
    while time.time() < deadline:
        pending = {r["id"] for r in read_jsonl(out / "submission.log.jsonl") if r["status"] == "abstain"}
        questions = [q for q in qs if q["id"] in pending]
        if not questions:
            break
        directory = root / f"round_{round_num:06d}"
        directory.mkdir(parents=True, exist_ok=False)
        metadata_path = directory / "run_meta.json"
        round_meta = {**meta, "round": round_num, "seed_offset": round_num, "start": time.time(), "deadline": deadline, "end": None, "error": None}
        metadata_path.write_text(json.dumps(round_meta, ensure_ascii=False, indent=2), encoding="utf-8")
        previous = collections.defaultdict(list)
        pending_questions = {q["id"]: q for q in questions}
        for baseline in read_jsonl(out / "submission.log.jsonl"):
            if baseline["id"] in pending:
                previous[baseline["id"]].append({"status": "baseline_abstain", "reason": baseline.get("reason")})
        for row in _g2_samples(out):
            if row.get("id") in pending:
                question = pending_questions[row["id"]]
                candidate = _fallback_candidate(row.get("answer"), canon[question["business_id"]], row,
                                                split / "data" / question["business_id"]) if row.get("status") == "ok" else None
                previous[row["id"]].append({"status": row.get("status"), "error": str(row.get("error") or "")[-400:],
                                            "review": "candidate lacks usable evidence or has invalid output" if candidate is None else "candidate not accepted by voting or C7 guards",
                                            "answer": row.get("answer"), "code": str(row.get("code") or "")[-1000:]})
        previous = {qid: rows[-3:] for qid, rows in previous.items()}
        try:
            fallback2.run(llm, questions, canon, split, directory / "samples.jsonl", meta,
                          seed_offset=round_num, chunk=3, prior_by_id=previous, on_batch=lambda changed: stage_decide(a, changed_ids=changed))
        except Exception as error:
            round_meta["error"] = f"{type(error).__name__}: {error}"
            raise
        finally:
            round_meta["end"] = time.time()
            round_meta["runtime_seconds"] = round_meta["end"] - round_meta["start"]
            metadata_path.write_text(json.dumps(round_meta, ensure_ascii=False, indent=2), encoding="utf-8")
        stage_decide(a)
        round_num += 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", choices=["parse", "fallback", "fallback-loop", "decide"])
    ap.add_argument("--split", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", help="parse config (arms, g3, model)")
    ap.add_argument("--assets", default=str(Path(__file__).resolve().parents[2] / "assets"))
    ap.add_argument("--g2-config", default=str(Path(__file__).resolve().parents[2] / "configs" / "g2.json"))
    a = ap.parse_args(argv)
    t0 = time.time()
    {"parse": stage_parse, "fallback": stage_fallback, "fallback-loop": stage_fallback_loop, "decide": stage_decide}[a.stage](a)
    print(f"{a.stage}: {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
