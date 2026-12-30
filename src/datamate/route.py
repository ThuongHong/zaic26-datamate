"""Which C7 answers to trust. C7 (roles, DSL, executor) was built on the train industries; on a business of another kind it
maps columns to the nearest known role or none, and then mostly claims the data does not record the thing asked. Its other
answers stay precise (train new-industry proxy, 4 role families hidden + open tables: unanswerable 3 right / 34 wrong,
other answers 32 / 4; schema variants: precision 0.73-0.96 in the degraded businesses). The code-agent loop reads the files
themselves, so there it gets the first say.

A business is *unfamiliar* when the share of its questions C7 calls unanswerable or leaves without an answer is above
NONANS_MAX: train businesses reach at most 0.109, the businesses a header rewrite degrades (schema variant seed 0) start at
0.144. Its C7 unanswerables go to the loop first and are dropped (abstain) unless the loop decides; its other questions go
next and keep C7's answer unless the loop decides. On a familiar business only C7's abstentions and the answers resting on
the open-table measure `raw` go to the loop; the latter keep C7's answer when the loop does not decide."""
import collections

NONANS_MAX = 0.125  # unanswerable + abstain share above this -> unfamiliar (train max 0.109, degraded variants >= 0.144)
MIN_DECIDED = 5  # fewer questions with parser samples -> no verdict yet (familiar)


def familiarity(lines, questions, decided, specs=None) -> dict:
    """lines: C7 submission lines; decided: ids that have parser samples; specs: {id: executed spec of C7's answer}.
    -> {business: {n, unanswerable, abstain, raw, unfamiliar}}."""
    by_id = {x["id"]: x for x in lines}
    acc = collections.defaultdict(collections.Counter)
    for q in questions:
        if q["id"] not in decided:
            continue
        c, t = acc[q["business_id"]], by_id[q["id"]]["type"]
        c["n"] += 1
        c["unanswerable"] += t == "unanswerable"
        c["abstain"] += t == "abstain"
        c["raw"] += uses_raw((specs or {}).get(q["id"]))
    out = {}
    for b, c in sorted(acc.items()):
        n = c["n"]
        u, a = c["unanswerable"] / n, c["abstain"] / n
        out[b] = {"n": n, "unanswerable": round(u, 3), "abstain": round(a, 3), "raw": c["raw"],
                  "unfamiliar": n >= MIN_DECIDED and u + a > NONANS_MAX}
    return out


def uses_raw(spec) -> bool:
    if isinstance(spec, dict):
        return spec.get("measure") == "raw" or any(uses_raw(v) for v in spec.values())
    return isinstance(spec, list) and any(uses_raw(v) for v in spec)


def to_loop(lines, questions, fam, specs=None) -> list[dict]:
    """The questions the loop works on, most needed first: C7 abstentions, then the C7 unanswerables of the unfamiliar
    businesses, then their other questions (least familiar business first), then C7 answers resting on `raw`. Each: {id, why}."""
    by_id = {x["id"]: x for x in lines}
    out, seen = [], set()

    def add(qid, why):
        if qid not in seen:
            seen.add(qid)
            out.append({"id": qid, "why": why})

    for q in questions:
        if by_id[q["id"]]["type"] == "abstain":
            add(q["id"], "abstain")
    worst = sorted((b for b, f in fam.items() if f["unfamiliar"]), key=lambda b: -(fam[b]["unanswerable"] + fam[b]["abstain"]))
    for b in worst:
        for q in questions:
            if q["business_id"] == b and by_id[q["id"]]["type"] == "unanswerable":
                add(q["id"], "unanswerable")
    for b in worst:
        for q in questions:
            if q["business_id"] == b:
                add(q["id"], "unfamiliar")
    for q in questions:
        if uses_raw((specs or {}).get(q["id"])):
            add(q["id"], "raw")
    return out


def source(decision, why, loop_ran=True) -> str:
    """Where a routed question's final line comes from: 'loop' when the loop decided; otherwise 'abstain' for a C7
    unanswerable in an unfamiliar business while a loop works on it, and 'c7' for the rest. Without a loop C7's
    unanswerable stands: its precision with open tables listed is high (Public reference key 30 / 1, synthetic withheld
    11 / 2), unlike the 3 / 34 of the hidden-role proxy before open tables, and an abstain scores nothing."""
    if decision and decision.get("answer"):
        return "loop"
    return "abstain" if why == "unanswerable" and loop_ran else "c7"
