"""Durable multi-step code agent for the questions C7 abstains on (after earendil.com/posts/pi-durable).

Each (question, run) is a conversation that advances one step per round; all live runs of a round share one batched LLM call.
A step = one model reply (short reasoning + one ```python block) and its sandbox execution (fallback2's helpers and canonical
tables, read-only). Every model reply and every execution is appended to the question's journal before the next step starts,
so a killed process resumes where it stopped:
- a model reply without its execution is executed again (the sandbox only reads, so a rerun is safe);
- a model call cut off by the kill is sent again.
The journal also is the per-question log.

A run ends with `answer` (accepted only after an earlier step printed data), `max_steps`, `overflow` or `no_block` streaks.
A question is decided when its answered runs agree:
- the largest agreement cluster has >= 2 runs, is strictly larger than any other, and covers >= half of the finished runs;
- an `unanswerable` answer must also carry fallback2's source inventory.
Undecided questions get more runs (up to MAX_RUNS) while the deadline allows: the time left after the parse is spent here.
"""
import concurrent.futures as cf
import json
import math
import pickle
import re
import tempfile
import time
import zlib
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from datamate import fallback as F
from datamate import fallback2 as F2
from datamate.agent import split_think, workers
from datamate.codehelp import helper_doc
from datamate.llm import Req
from datamate.parse.question_contract import extract_contract
from datamate.parse.run import agree, configure
from datamate.prompt import SYSTEM_HEAD
from datamate.sandbox import extract_code, run_code

VERSION = "loop-v2.4"  # v2.4: optional admission window (at most `window` questions live, queue order; off in configs/loop_c7.json); v2.3: v2.1 notes + per-question scheduling (v2.2 notes for other kinds of business dropped: 8 and 9 wrong vs 6 on train); v2.1: counting, debt, comparison-period and ratio bookkeeping notes; v2: general small-business bookkeeping notes in the prompt; v1.1: rulebook §9 answer format before the vote
MAX_STEPS = 6
MIN_RUNS, MAX_RUNS = 2, 6
OUT_CHARS = 3000  # stdout / stderr shown back per step

STEP_RULE = f"""
=== HOW THIS SESSION WORKS ===
- You work in steps (at most {MAX_STEPS}). Each reply: short reasoning, then exactly ONE ```python fenced block. It runs in a fresh
  process (60 s): nothing persists between steps, so recompute what you need. You get its stdout / error back.
- Inspect before you answer. Print the columns you use, the distinct values of every column you filter on and the row count after
  each filter. An `answer` is accepted only after an earlier step printed the data it rests on; until then keep printing.
- Assign `answer = {{"type": ..., "answer": ...}}` only when the printed evidence supports it; the session then ends.
"""
GATED = ("Answer not accepted yet: an answer is accepted only after an earlier step printed the data it uses. Print the columns, "
         "the distinct values you filter on and the row counts, then assign `answer` in a later step.")
NO_BLOCK = "Your reply had no ```python block. Reply with short reasoning and exactly one ```python fenced block."


BOOKS = """
=== SMALL-BUSINESS BOOKS (general background; the split's rulebook above always wins) ===
A shop may keep, besides sales: import slips and lines, a stock card / ledger, lots with expiry dates, a cash book and
payments, a debt book (credit sales, due dates, repayments), an expense book, a staff list, work shifts, a customer or
member list, promotions, delivery notes, service or repair tickets, and instalment plans. When the question is about such
a book:
- find it first: print the table names, the pass-through files and the columns; a book may sit in a sheet or file of its own;
- money given back, vouchers, points and shipping fees are not goods revenue unless the rulebook says so;
- a period's flow counts rows dated in the period; a state ("còn", "đang nợ", "tồn") is taken at the end of the period;
- instalments: the amount due so far = periods whose due date has come x the period amount (capped at what is owed after the
  down payment); overdue = due strictly before the date and not covered by payments; one payment covers the oldest period first;
- warranty or repair rows that bring no money are visits, not sales;
- count the things asked, not rows: one order, delivery trip / batch, slip or visit often spans several rows, so count distinct
  keys (order code, batch number + order, slip code) and print both the row count and the distinct count before answering;
- debt: money paid at the moment of a sale is not a repayment; "thu nợ / khách trả nợ" = payments made later against credit
  sales; "còn nợ" = what credit sales left unpaid minus the later payments, at the end of the period; "phát sinh nợ" = the
  unpaid part of the credit sales dated in the period;
- "so với cùng kỳ tháng trước / năm trước" = the same day range one month / year earlier (day 1 .. the same day number), not the
  whole earlier month; a change in percent = (now - before) / before x 100;
- a rate or an average uses the rulebook's denominator (e.g. cancelled orders / all orders of the period, whatever their status;
  revenue / counted orders); compute numerator and denominator separately and print both;
- profit: revenue minus the cost of the goods sold (quantity x the cost the rulebook names); expenses only for net profit;
- never guess a definition the rulebook gives differently; if the files do not record the thing asked, say so with evidence.
"""


def system_prompt(rulebook_text, hidden=()):
    """fallback2's prefix (rulebook, answer contract, helper library minus `hidden` measures) with the step rules instead of its
    one-block retry rule."""
    contract = "".join(ln for ln in F2.CONTRACT.splitlines(True) if "Reply with short reasoning" not in ln)
    return SYSTEM_HEAD + rulebook_text + "\n=== OUTPUT CONTRACT ===\n" + contract + F2.HELPERS_RULE + helper_doc(hidden) + BOOKS + STEP_RULE


def seed_of(qid, run, step):
    return zlib.crc32(f"loop|{qid}|{run}|{step}".encode()) % 2**31


def _clip(s):
    return s if len(s) <= OUT_CHARS else s[:OUT_CHARS // 2] + "\n...[cut]...\n" + s[-OUT_CHARS // 2:]


def observation(x, gated):
    """The user turn after an execution (a pure function of the journaled result, so a resumed run rebuilds the same messages)."""
    msg = f"Execution status: {x['status']}" + (f"\n{x['detail']}" if x.get("detail") else "")
    if x["status"] == "no_answer":
        msg += "\n(no `answer` assigned yet)"
    msg += f"\n[stdout]\n{_clip(x.get('stdout') or '') or '(empty)'}\n[stderr]\n{_clip(x.get('stderr') or '') or '(empty)'}"
    return msg + (f"\n{GATED}" if gated else "")


class Journal:
    """Append-only JSONL per question: meta, then {run, step, kind: model|exec|final, ...}."""

    def __init__(self, path, meta):
        self.path = Path(path)
        self.rows = [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x.strip()] if self.path.exists() else []
        if self.rows and self.rows[0].get("meta") != meta:
            raise ValueError(f"{self.path} was written by another loop setup: {self.rows[0].get('meta')}")
        if not self.rows:
            self.add({"meta": meta})

    def add(self, row):
        self.rows.append(row)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            f.flush()


class Run:
    """One conversation, rebuilt from its journal rows."""

    def __init__(self, q, k, base):
        self.q, self.k, self.messages = q, k, list(base)
        self.step, self.observed, self.final, self.pending, self.sources, self.code = 0, False, None, None, set(), None

    def replay(self, rows):
        for r in rows:
            if r["kind"] == "model":
                self.messages.append({"role": "assistant", "content": r["visible"] or "(empty reply)"})
                self.pending = r
            elif r["kind"] == "exec":
                self.apply(r)
            elif r["kind"] == "final":
                self.final = r

    def apply(self, x):
        """Fold an execution (or a no-block reply) into the conversation; -> final status or None."""
        self.pending, self.step, self.code = None, x["step"] + 1, x.get("code")
        self.sources |= set(x.get("accessed_sources") or [])
        gated = x["status"] == "ok" and not self.observed
        if x["status"] == "ok" and not gated:
            return "answered"
        self.observed |= x["status"] not in ("error", "timeout", "no_block") and bool((x.get("stdout") or "").strip())
        self.messages.append({"role": "user", "content": NO_BLOCK if x["status"] == "no_block" else observation(x, gated)})
        return "max_steps" if self.step >= MAX_STEPS else None


NUM_UNIT = re.compile(r"^\s*(-?\d+(?:[.,]\d+)?)\s+\D[^\d]{0,15}$")  # "75 bình": a number written with its unit word


def _round_half_up(x, nd=0):
    """Half up on the decimal text (1.005 -> 1.01), not on the binary float."""
    return float(Decimal(repr(x)).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP))


def format_answer(a, target=None):
    """Rulebook §9 format of a free-code answer: a number never carries a unit word (when the question asks for a number);
    money is whole VND (a non-integer number >= 1000 is rounded half up); a percent has 2 decimals."""
    if not isinstance(a, dict):
        return a
    t, v = a.get("type"), a.get("answer")
    if t == "string" and target == "number" and isinstance(v, str) and (m := NUM_UNIT.match(v)):
        t, v = "number", float(m[1].replace(",", "."))
    if t == "number" and isinstance(v, float) and not v.is_integer() and abs(v) >= 1000:
        v = _round_half_up(v)
    if t == "percent" and isinstance(v, (int, float)) and not isinstance(v, bool):
        v = _round_half_up(float(v), 2)
    if t == "number" and isinstance(v, float) and v.is_integer():
        v = int(v)
    return {**a, "type": t, "answer": v}


def decide(runs, biz_dir, target=None):
    """Answered runs -> (answer, votes, code of the first run of the winning cluster); answer None when undecided.
    target: the question contract's answer type, for format_answer."""
    done = [r for r in runs if r.final]
    ok = []
    for r in done:
        a = format_answer(r.final.get("answer"), target) if r.final["status"] == "answered" else None
        if a is None:
            continue
        if a.get("type") == "unanswerable" and not F2._unanswerable_evidence(a, biz_dir, sorted(r.sources)):
            continue
        ok.append((a, r.code))
    clusters = []
    for a, code in ok:
        c = next((c for c in clusters if agree(a, c[0][0])), None)
        c.append((a, code)) if c else clusters.append([(a, code)])
    clusters.sort(key=len, reverse=True)
    votes = [len(c) for c in clusters]
    if clusters and votes[0] >= 2 and (len(votes) == 1 or votes[1] < votes[0]) and votes[0] >= math.ceil(len(done) / 2):
        return clusters[0][0][0], votes, clusters[0][0][1]
    return None, votes, None


def solve(llm, questions, canon, split, work, deadline, hide=None, on_round=None, min_runs=MIN_RUNS, max_runs=MAX_RUNS,
          window=None):
    """questions: the abstained ones, most needed first. Journals under `work`/<id>.jsonl. window: at most this many questions
    live at a time (None: all). -> {id: {"answer", "votes", "runs", "code", "seconds"}}."""
    split, work, hide = Path(split), Path(work), hide or {}
    work.mkdir(parents=True, exist_ok=True)
    configure(llm, True)
    rb = (split / "rulebook.md").read_text(encoding="utf-8")
    systems = {k: system_prompt(rb, k) for k in {tuple(sorted(hide.get(q["id"], ()))) for q in questions}}
    bizs = sorted({q["business_id"] for q in questions})
    blocks = {b: F.business_block(split / "data" / b, canon[b]) for b in bizs}
    tmp = tempfile.TemporaryDirectory(prefix="loop_canon_")
    pickles = {}
    for b in bizs:
        pickles[b] = Path(tmp.name) / f"{b}.pkl"
        pickles[b].write_bytes(pickle.dumps({"tables": canon[b]["tables"], "readme": canon[b]["readme"]}))
    journals, runs, base = {}, {}, {}
    for q in questions:
        hid = sorted(hide.get(q["id"], ()))
        journals[q["id"]] = Journal(work / f"{q['id']}.jsonl", {"version": VERSION, "hidden": hid, "max_steps": MAX_STEPS})
        base[q["id"]] = F.messages(systems[tuple(hid)], blocks[q["business_id"]], q["question"], q["as_of_date"])
        rows = journals[q["id"]].rows[1:]
        ks = sorted({r["run"] for r in rows})
        runs[q["id"]] = []
        for k in ks:
            r = Run(q, k, base[q["id"]])
            r.replay([x for x in rows if x["run"] == k])
            runs[q["id"]].append(r)

    def new_run(q):
        r = Run(q, len(runs[q["id"]]), base[q["id"]])
        runs[q["id"]].append(r)
        return r

    # At most `window` questions are live at a time, admitted in queue order (most needed first); a question leaves when it is
    # decided or has used max_runs. With every question live at once each round waits on hundreds of runs, so nothing is
    # decided for hours (Public-sized queues: 572 live runs, 24 decisions in 2.4 h). Resumed questions are admitted first.
    active = [q for q in questions if runs[q["id"]]]
    waiting = [q for q in questions if not runs[q["id"]]]

    def admit():
        busy = sum(1 for q in active if any(not r.final for r in runs[q["id"]]))
        while waiting and (window is None or busy < window):
            active.append(waiting.pop(0))
            busy += 1
        for q in active:
            while len(runs[q["id"]]) < min_runs:
                new_run(q)

    targets = {}
    for q in questions:
        try:
            targets[q["id"]] = extract_contract(q["question"], q["as_of_date"], canon[q["business_id"]], q["id"]).target_type
        except Exception:  # noqa: BLE001 - no contract: answers keep their own type
            targets[q["id"]] = None

    def results_of():
        out = {}
        for q in questions:
            ans, votes, code = decide(runs[q["id"]], split / "data" / q["business_id"], targets[q["id"]])
            out[q["id"]] = {"answer": ans, "votes": votes, "runs": len(runs[q["id"]]), "code": code,
                            "seconds": round(sum(r.get("seconds", 0) + r.get("elapsed", 0) for r in journals[q["id"]].rows[1:]), 1)}
        return out

    def finish(r, status, answer=None, step=None):
        r.final = {"run": r.k, "step": r.step if step is None else step, "kind": "final", "status": status, "answer": answer}
        journals[r.q["id"]].add(r.final)

    def execute(r, m):
        q = r.q
        visible, _ = split_think(m["text"], truncated=m["finish"] == "length")
        code, fenced = extract_code(visible)
        if not fenced:
            return {"run": r.k, "step": m["step"], "kind": "exec", "status": "no_block"}
        code = F2.FAKE_IMPORT.sub("", code)
        x = run_code(code, split / "data" / q["business_id"], split / "calendar.csv", q["as_of_date"], tables_path=pickles[q["business_id"]],
                     helpers=True, hidden=hide.get(q["id"], ()))
        return {"run": r.k, "step": m["step"], "kind": "exec", "code": code, "status": x["status"], "answer": x["answer"],
                "stdout": x["stdout"], "stderr": x["stderr"], "detail": x["detail"], "elapsed": round(x["elapsed"], 2),
                "accessed_sources": x.get("accessed_sources", [])}

    def settle(pool, todo):
        """Execute model replies that have no execution yet; journal and fold each result."""
        futs = [(r, pool.submit(execute, r, r.pending)) for r in todo]
        for r, f in futs:
            x = f.result()
            journals[r.q["id"]].add(x)
            st = r.apply(x)
            if st:
                finish(r, st, x.get("answer") if st == "answered" else None, x["step"])

    with cf.ThreadPoolExecutor(max_workers=workers()) as pool:
        settle(pool, [r for rs in runs.values() for r in rs if r.pending and not r.final])  # a kill between reply and execution
        while time.time() < deadline:
            # A question whose runs all finished undecided gets its next run now, not after every other run in the queue
            # finished: one long run no longer holds the queue (the GPU idled at the end of each wave).
            for q in active:
                rs = runs[q["id"]]
                if len(rs) < max_runs and all(r.final for r in rs) and decide(
                        rs, split / "data" / q["business_id"], targets[q["id"]])[0] is None:
                    new_run(q)
            admit()
            live = [r for rs in runs.values() for r in rs if not r.final]
            if not live:
                break
            t0 = time.time()
            gens = llm.generate([Req(r.q["id"], r.step, r.messages, seed_of(r.q["id"], r.k, r.step)) for r in live])
            dt = (time.time() - t0) / len(live)
            for r, g in zip(live, gens, strict=True):
                if g.finish == "overflow":
                    finish(r, "overflow")
                    continue
                visible, think = split_think(g.text, truncated=g.finish == "length")
                m = {"run": r.k, "step": r.step, "kind": "model", "text": g.text, "visible": visible, "thinking_chars": think,
                     "n_prompt": g.n_prompt, "n_gen": g.n_gen, "finish": g.finish, "seconds": round(dt, 2)}
                journals[r.q["id"]].add(m)
                r.messages.append({"role": "assistant", "content": visible or "(empty reply)"})
                r.pending = m
            settle(pool, [r for r in live if r.pending and not r.final])
            if on_round:
                on_round(results_of())
    tmp.cleanup()
    return results_of()
