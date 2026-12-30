"""G2 v2 code agent (docs/experiments/2026-10-30-full-pipeline.md §7.6): G2 v1 + a verified helper library (datamate.codehelp)
in the sandbox + error repair (traceback fed back, <= 2 retries). Never reads answers.jsonl. Rows: <out>/samples.jsonl,
resumable per (id, sample); each row logs every attempt (status, error class, elapsed)."""
import concurrent.futures as cf
import json
import os
import pickle
import re
import sys
import tempfile
import time
from pathlib import Path

from datamate import fallback as F
from datamate.agent import split_think, workers
from datamate.codehelp import helper_doc
from datamate.llm import Req
from datamate.parse.run import SAMPLING, configure, read_jsonl
from datamate.prompt import SYSTEM_HEAD
from datamate.sandbox import extract_code, run_code

VERSION = "g2-v5-evidence-review"
RETRIES = 2
UNANSWERABLE_REVIEWS = 2
# U2: 110 failed attempts imported the pre-defined helpers from invented modules
FAKE_IMPORT = re.compile(r"^[ \t]*(from[ \t]+(helpers?|helper_lib\w*|metric|datamate|codehelp|tables)\b[^\n]*|import[ \t]+(helpers?|helper_lib\w*|metric|datamate|codehelp)\b[^\n]*)$", re.MULTILINE)
TRACE_LINES = 20
a2, a3, seed_for = F.a2, F.a3, F.seed_for  # voting and seeds are those of v1

CONTRACT = ("".join(ln for ln in F.CONTRACT.splitlines(True) if "no second attempt" not in ln)
            + f"- Reply with short reasoning, then exactly ONE ```python fenced block. It is run (60 s); if it fails or sets no valid `answer` you get the error and may fix it, at most {RETRIES} times.\n")
HELPERS_RULE = """
=== HELPER LIBRARY (pre-defined in the code; `tables`, `as_of` (date) and `calendar` (DataFrame) too) ===
Apply the current split rulebook and inspect the actual schemas and data before calculating.
Before deciding, identify what evidence the question requires and inspect the schemas, README and pass-through sources for it.
Do not treat missing or unclassified canonical tables as proof that information is absent from the released files.
Never infer an unrecorded attribute, a subjective quality, or an entity from outside knowledge.
For unanswerable, inspect each released business data file directly in your code, and include a nonempty `reason` and `evidence` with `checked_sources`, a list of every inspected business data filename relative to DATA_DIR. Use unanswerable only when the released data demonstrably cannot support the question; if unsure, raise ValueError("insufficient evidence") rather than inventing a value.
Return a list for multiple requested values, in the order requested, even if there is only one value.
Return a string only for one exact name or code present in the business data; never use prose as the answer.
For example, if the question requests the numbers for new and used items in order, use {"type": "list", "answer": [new_count, used_count]}.
These helpers implement the rulebook through the same verified code as the production executor. Prefer them; write new pandas logic only for what they do not cover.
They are already defined in the namespace: call them directly and never import them (there is no `helpers`, `metric` or `datamate` module; `tables` is the dict above, not a package).
"""


def system_prompt(rulebook_text, hidden=()):
    """Shared prefix, identical for every question: rulebook + v1 contract (retry-aware) + helper list generated from the code (minus `hidden` measures)."""
    return SYSTEM_HEAD + rulebook_text + "\n=== OUTPUT CONTRACT ===\n" + CONTRACT + HELPERS_RULE + helper_doc(hidden) + "\n"


def error_class(status, stderr):
    """Exception class name from the last stderr line of a failed run, else a name for the non-exception failures."""
    if status in {"timeout", "no_answer", "bad_answer", "no_block", "overflow"}:
        return status
    m = re.match(r"([A-Za-z_][\w.]*)(:|$)", next((ln for ln in reversed(stderr.strip().splitlines()) if ln.strip()), ""))
    return m.group(1) if m else "unknown"


def feedback(code, x):
    """User turn that asks for a fix: the previous code and the last TRACE_LINES lines of the error."""
    err = {"timeout": "the code timed out (60 s)", "no_answer": "the code ran but did not assign `answer`"}.get(x["status"]) or x["detail"] or x["stderr"]
    err = "\n".join(err.strip().splitlines()[-TRACE_LINES:])
    return f"Your previous code:\n```python\n{code}\n```\nfailed ({x['status']}):\n{err}\nFix it. Reply with short reasoning, then exactly ONE ```python fenced block."


def attempt(g, q, split, pickle_path, hidden=()):
    """One generation -> dict(status, answer, code, stderr, detail, think, exec). status: ok|error|timeout|no_answer|bad_answer|no_block|overflow."""
    if g.finish == "overflow":
        return {"status": "overflow", "answer": None, "code": None, "stderr": "", "detail": "prompt does not fit", "think": 0, "exec": 0.0}
    visible, think = split_think(g.text, truncated=g.finish == "length")
    code, fenced = extract_code(visible)
    code = FAKE_IMPORT.sub("", code)
    if not fenced:
        return {"status": "no_block", "answer": None, "code": None, "stderr": "", "detail": "no python block", "think": think, "exec": 0.0}
    r = run_code(code, split / "data" / q["business_id"], split / "calendar.csv", q["as_of_date"], tables_path=pickle_path, helpers=True, hidden=hidden)
    return {"status": r["status"], "answer": r["answer"], "code": code, "stderr": r["stderr"], "detail": r["detail"], "think": think, "exec": r["elapsed"], "accessed_sources": r.get("accessed_sources", [])}


def _unanswerable_evidence(answer, business_dir, accessed_sources):
    """Check an explicit reason and source inventory; semantic judgment remains model-based."""
    if not isinstance(answer, dict) or answer.get("type") != "unanswerable":
        return False
    reason = answer.get("reason")
    evidence = answer.get("evidence")
    sources = evidence.get("checked_sources") if isinstance(evidence, dict) else None
    if not isinstance(reason, str) or not reason.strip() or not isinstance(sources, list):
        return False
    if not all(isinstance(x, str) and x for x in sources) or len(set(sources)) != len(sources):
        return False
    root = Path(business_dir)
    expected = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and p.name.lower() != "readme.md"}
    return bool(expected) and set(sources) == expected and expected <= set(accessed_sources or [])


def review_unanswerable(llm, q, sample, messages, state, split, pickle_path, seed_offset, hidden=()):
    """Challenge a missing-data conclusion with two separately executed model turns."""
    initial = state["last"]
    if initial["status"] != "ok" or initial["answer"].get("type") != "unanswerable":
        return None
    biz = Path(split) / "data" / q["business_id"]
    sources = sorted(p.relative_to(biz).as_posix() for p in biz.rglob("*") if p.is_file() and p.name.lower() != "readme.md")
    evidence = _unanswerable_evidence(initial["answer"], biz, initial.get("accessed_sources"))
    reviews = []
    conversation = list(messages) + [{"role": "assistant", "content": f"```python\n{initial['code']}\n```"}]
    for n in range(UNANSWERABLE_REVIEWS):
        prompt = ("Independently challenge the conclusion that the released data cannot answer the question. "
                  "Inspect each business data file directly in your code and check the rulebook again; look for any overlooked column, file, alias or calculation. "
                  "Available business files: " + json.dumps(sources, ensure_ascii=False) + ". "
                  "Return executable Python assigning an answer. For unanswerable provide a nonempty reason and "
                  "evidence={'checked_sources': [all inspected data filenames relative to DATA_DIR]}. "
                  "If the data can answer, compute it; if uncertain, raise ValueError('insufficient evidence').")
        conversation.append({"role": "user", "content": prompt})
        start = time.time()
        generated = llm.generate([Req(q["id"], RETRIES + n + 1, conversation,
                                      seed_for(q["question"] + "|" + q["as_of_date"], 100 + sample * UNANSWERABLE_REVIEWS + n, seed_offset))])[0]
        x = attempt(generated, q, split, pickle_path, hidden)
        elapsed = time.time() - start
        state["t"] += elapsed
        state["prompt"] += generated.n_prompt
        state["gen"] += generated.n_gen
        state["think"] += x["think"]
        ok = x["status"] == "ok" and _unanswerable_evidence(x["answer"], biz, x.get("accessed_sources"))
        reviews.append({"status": x["status"], "answer": x["answer"], "code": x["code"],
                        "error": x["detail"] or x["stderr"], "elapsed": elapsed, "evidence_valid": ok,
                        "accessed_sources": x.get("accessed_sources", [])})
        state["traj"].extend([conversation[-1], {"role": "assistant", "content": generated.text}])
        conversation.append({"role": "assistant", "content": generated.text})
        evidence = evidence and ok
        if not ok:
            break
    return {"passed": evidence and len(reviews) == UNANSWERABLE_REVIEWS,
            "initial_evidence_valid": _unanswerable_evidence(initial["answer"], biz, initial.get("accessed_sources")),
            "initial_accessed_sources": initial.get("accessed_sources", []), "rounds": reviews}


def solve(llm, items, system, blocks, pickles, split, seed_offset, hide=None, prior_by_id=None):
    """items: [(q, sample)] -> {(id, sample): row}. All items advance one attempt per round, so the engine batches them."""
    hide = hide or {}  # {id: [hidden measures]}; `system` is then {tuple(sorted(hidden)): prompt} (() = no hide)
    sysf = (lambda q: system[tuple(sorted(hide.get(q["id"], ())))]) if isinstance(system, dict) else (lambda q: system)
    msgs = {(q["id"], s): F.messages(sysf(q), blocks[q["business_id"]], q["question"], q["as_of_date"]) for q, s in items}
    for (qid, sample), messages in msgs.items():
        prior = (prior_by_id or {}).get(qid)
        if prior:
            messages[-1] = {**messages[-1], "content": messages[-1]["content"] +
                "\n\nPrevious attempts (not ground truth): " + json.dumps(prior, ensure_ascii=False) +
                "\nRe-read the question and current rulebook. Re-examine all relevant raw sources, "
                "schemas, units, periods and joins. Find what evidence the question requires. "
                "If the data really cannot answer it, prove that with the required unanswerable evidence; "
                "if the solver is merely uncertain, do not claim that the data is missing."}
    state = {(q["id"], s): {"q": q, "attempts": [], "think": 0, "gen": 0, "prompt": 0, "t": 0.0, "last": None, "traj": list(msgs[q["id"], s])}
             for q, s in items}
    live = list(items)
    for n in range(RETRIES + 1):
        if not live:
            break
        t0 = time.time()
        gens = llm.generate([Req(q["id"], n, msgs[q["id"], s], seed_for(q["question"] + "|" + q["as_of_date"], s, seed_offset)) for q, s in live])
        dt = (time.time() - t0) / len(live)
        with cf.ThreadPoolExecutor(max_workers=workers()) as pool:
            res = list(pool.map(lambda qg: attempt(qg[1], qg[0], split, pickles[qg[0]["business_id"]], hide.get(qg[0]["id"], ())), [(q, g) for (q, _), g in zip(live, gens, strict=True)]))
        nxt = []
        for (q, s), g, x in zip(live, gens, res, strict=True):
            st = state[q["id"], s]
            st["attempts"].append({"attempt": n, "status": x["status"], "error_class": None if x["status"] == "ok" else error_class(x["status"], x["stderr"] or x["detail"]),
                                   "elapsed": dt + x["exec"]})
            st.update(think=st["think"] + x["think"], gen=st["gen"] + g.n_gen, prompt=st["prompt"] + g.n_prompt, t=st["t"] + dt + x["exec"], last=x)
            st["traj"].append({"role": "assistant", "content": g.text})  # full text incl. thinking: SFT data
            if x["status"] not in {"ok", "overflow"} and n < RETRIES:
                fb = {"role": "user", "content": feedback(x["code"] or "", x)}
                msgs[q["id"], s] = msgs[q["id"], s] + [{"role": "assistant", "content": f"```python\n{x['code']}\n```" if x["code"] else "(no code block)"}, fb]
                st["traj"].append(fb)
                nxt.append((q, s))
        live = nxt
    for (qid, sample), st in state.items():
        q = st["q"]
        st["unanswerable_review"] = review_unanswerable(
            llm, q, sample, msgs[qid, sample], st, split, pickles[q["business_id"]], seed_offset, hide.get(qid, ())
        )
    return state


def run(llm, questions, canon, split, out_file, meta, seed_offset=0, samples=3, chunk=60, hide=None, on_batch=None, prior_by_id=None):
    split = Path(split)
    configure(llm, True)
    done, hide = {}, hide or {}
    if Path(out_file).exists():
        for r in read_jsonl(out_file):
            if r["seed_offset"] != seed_offset or r["prompt_version"] != VERSION or r.get("hidden", []) != sorted(hide.get(r["id"], ())):
                raise ValueError(f"{out_file} holds rows of another seed_offset/prompt version/hide map: {r['id']} {r['sample']}")
            done[(r["id"], r["sample"])] = r
    rb = (split / "rulebook.md").read_text(encoding="utf-8")
    system = {k: system_prompt(rb, k) for k in {tuple(sorted(hide.get(q["id"], ()))) for q in questions}}
    blocks = {b: F.business_block(split / "data" / b, canon[b]) for b in sorted({q["business_id"] for q in questions})}
    temporary = tempfile.TemporaryDirectory(prefix="g2v2_canon_")
    td, pickles = temporary.name, {}
    for b in blocks:
        pickles[b] = Path(td) / f"{b}.pkl"
        pickles[b].write_bytes(pickle.dumps({"tables": canon[b]["tables"], "readme": canon[b]["readme"]}))
    todo = [(q, s) for q in questions for s in range(1, samples + 1) if (q["id"], s) not in done]
    deadline = float(os.environ.get("DATAMATE_DEADLINE", "inf"))  # epoch s; Kaggle keeps no output past its 12 h kill
    for i in range(0, len(todo), chunk):
        if time.time() > deadline:
            break
        state = solve(llm, todo[i:i + chunk], system, blocks, pickles, split, seed_offset, hide, prior_by_id)
        with open(Path(out_file).with_name(Path(out_file).stem + ".traj.jsonl"), "a", encoding="utf-8") as f:
            f.writelines(json.dumps({"id": qid, "sample": s, "seed_offset": seed_offset, "status": st["last"]["status"], "answer": st["last"]["answer"],
                                    "hidden": sorted(hide.get(qid, ())), "messages": st["traj"]}, ensure_ascii=False) + "\n" for (qid, s), st in state.items())
        with open(out_file, "a", encoding="utf-8") as f:
            for (qid, s), st in state.items():
                x, q = st["last"], st["q"]
                row = {"id": qid, "business_id": q["business_id"], "sample": s, "seed_offset": seed_offset, "status": x["status"], "answer": x["answer"],
                       "error": (x["detail"] or x["stderr"])[-600:] if x["status"] != "ok" else "", "code": x["code"], "attempts": st["attempts"],
                       "n_attempts": len(st["attempts"]), "n_prompt_tokens": st["prompt"], "n_gen_tokens": st["gen"], "thinking_chars": st["think"],
                       "elapsed": st["t"], "accessed_sources": x.get("accessed_sources", []), "unanswerable_review": st["unanswerable_review"], "prompt_version": VERSION, "model": meta["model"], "revision": meta["revision"], "thinking": True,
                       "sampling": SAMPLING[True], "temperature": SAMPLING[True]["temperature"], "hidden": sorted(hide.get(qid, ()))}
                done[qid, s] = row
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        if on_batch is not None:
            on_batch({q["id"] for q, _ in todo[i:i + chunk]})
    temporary.cleanup()
    return done


def main(argv=None):
    F.main(argv, sys.modules[__name__])


if __name__ == "__main__":
    main()
