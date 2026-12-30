"""Multi-turn code agent: all active questions advance one turn per batched LLM call."""
import os
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

from datamate.llm import Req
from datamate.sandbox import extract_code, run_code

ABSTAIN = {"type": "abstain"}
NO_BLOCK = ("Your reply had no ```python block. Reply with short reasoning and exactly one ```python "
            "fenced block.")
NO_ANSWER = ("The code ran but did not set `answer`. If you need to inspect more, print it; "
             'when sure, set answer = {"type": ..., "answer": ...}.')
GATED = ("Answer not accepted yet: the session accepts an answer only after you have inspected the data in an "
         "earlier block. Print the columns you use, the distinct values of every column you filter on, and the "
         "row count after each filter; then set `answer` in a later block.")


def split_think(text, start="<think>", end="</think>", truncated=False):
    """Return (visible, thinking_chars). A reply cut off before the end marker is all thinking."""
    for s, e in [(start, end), ("<|channel>thought", "<channel|>"), ("<think>", "</think>")]:
        if e in text:
            pre, _, post = text.rpartition(e)
            return post.strip(), len(pre)
    if "```python" in text:
        pre, _, post = text.partition("```python")
        return "```python" + post, len(pre)
    if text.lstrip().startswith(start) or "<|channel>thought" in text or truncated:
        return "", len(text)
    return text.strip(), 0


def workers():
    return min(int(os.environ.get("DATAMATE_WORKERS", "4")), 8)


def feedback(r):
    msg = f"Execution status: {r['status']}"
    if r["detail"]:
        msg += f"\n{r['detail']}"
    if r["status"] == "no_answer":
        msg += f"\n{NO_ANSWER}"
    if r["status"] == "timeout":
        msg += "\nThe code ran too long (60 s limit); make it cheaper."
    return f"{msg}\n[stdout]\n{r['stdout'] or '(empty)'}\n[stderr]\n{r['stderr'] or '(empty)'}"


def solve(tasks, llm, cfg, on_done):
    """tasks: dicts with id, system, user, data_dir, calendar_path, as_of_date. Calls on_done(result) per question."""
    t0 = time.time()
    st = {t["id"]: {"messages": [{"role": "system", "content": t["system"]},
                                 {"role": "user", "content": t["user"]}], "turns": [], "observed": False} for t in tasks}
    active = list(tasks)
    start, end = cfg.get("think_markers", ["<think>", "</think>"])  # some templates put the start marker in the prompt

    def finish(t, answer, status):
        on_done({"id": t["id"], "answer": answer, "status": status, "turns": st[t["id"]]["turns"],
                 "elapsed": time.time() - t0})

    with ThreadPoolExecutor(max_workers=workers()) as pool:
        for turn in range(cfg["max_turns"]):
            if not active:
                break
            gens = llm.generate([Req(t["id"], turn, list(st[t["id"]]["messages"]), zlib.crc32(t["id"].encode()) + turn + 100 * cfg.get("seed_offset", 0))
                                 for t in active])
            runs, nxt = {}, []
            for t, g in zip(active, gens, strict=True):
                if g.finish == "overflow":
                    st[t["id"]]["turns"].append({"turn": turn, "finish_reason": "overflow", "n_prompt_tokens": g.n_prompt})
                    finish(t, ABSTAIN, "overflow")
                    continue
                visible, think = split_think(g.text, start, end, g.finish == "length" and cfg.get("enable_thinking"))
                code, fenced = extract_code(visible)
                rec = {"turn": turn, "text": visible, "thinking_chars": think, "code": code if fenced else None,
                       "n_prompt_tokens": g.n_prompt, "n_gen_tokens": g.n_gen, "finish_reason": g.finish}
                st[t["id"]]["turns"].append(rec)
                st[t["id"]]["messages"].append({"role": "assistant", "content": visible or "(empty reply)"})
                if fenced:
                    runs[t["id"]] = pool.submit(run_code, code, t["data_dir"], t["calendar_path"], t["as_of_date"])
                else:
                    rec.update(exec_status="no_block", stdout="", stderr="")
                    st[t["id"]]["messages"].append({"role": "user", "content": NO_BLOCK})
                nxt.append(t)
            active = []
            for t in nxt:
                s = st[t["id"]]
                if t["id"] in runs:
                    r = runs[t["id"]].result()
                    s["turns"][-1].update(exec_status=r["status"], stdout=r["stdout"], stderr=r["stderr"],
                                          exec_elapsed=r["elapsed"], detail=r["detail"])
                    gated = r["status"] == "ok" and cfg.get("require_observation") and not s["observed"]
                    if r["status"] == "ok" and not gated:
                        finish(t, r["answer"], "answered")
                        continue
                    s["observed"] |= r["status"] not in ("error", "timeout") and bool(r["stdout"].strip())
                    if gated:
                        s["turns"][-1]["exec_status"] = "gated"
                    s["messages"].append({"role": "user", "content": feedback(r) + f"\n{GATED}" if gated else feedback(r)})
                if turn == cfg["max_turns"] - 1:
                    finish(t, ABSTAIN, "max_turns")
                else:
                    active.append(t)
