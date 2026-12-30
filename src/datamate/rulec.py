"""rulec: compile the rows this split's rulebook adds beyond TRAIN into measures the parser can call by name.

A private split brings industries whose rulebook rows define quantities the DSL lacks. For each such row (guard.split_rules:
new sections, new or changed rows) the parse model writes `measure(start, end)` over the business's canonical tables and
the verified helpers (codehelp), in two prompt variants x two samples. Every candidate runs in the sandbox on every
business of the split over four periods; a candidate stands when it runs on every business that has the tables it names,
returns the declared kind of number, is not all zero, and (a flow) adds up over a split period. Candidates are grouped by
their outputs: a measure is registered only when one group has >= 2 candidates and no other group has 2. On the train
rulebook there is no such row, so nothing is compiled and the parse prompt and executor are unchanged.

At answer time a registered measure `rule_<id>` runs in the sandbox for the asked period (cached); it abstains (ExecError)
on a business it was not verified on, on 0, on a percent outside [0, 100] and on a non-whole count."""
import datetime as dt
import hashlib
import json
import math
import pickle
import re
import tempfile
import time
from pathlib import Path

from datamate import guard as GD
from datamate.sandbox import run_code

VERSION = "rulec-v1"
MAX_CARDS = 25
REPLY_TOKENS = 8192
SECONDS = 900  # cap on verifying; the generation is one batch
WORKERS = 6
UNITS = {"money", "count", "percent", "other"}
REGISTRY: dict = {}  # name -> entry, loaded per process (load / compile_split)
_CACHE: dict = {}  # (name, business, start, end) -> value or error text

WRITER = """You implement ONE rule of a shop's rulebook as a Python function over the shop's data.

The rulebook below governs every answer. The rule to implement is marked RULE. Read the whole rulebook: its general
sections (orders and revenue, time, ranking, debts, stock) still apply inside the rule (e.g. which orders count).

Write exactly:
1. A JSON object on one line: {{"kind": "measure" | "other", "output": "number" | "percent", "unit": "money" | "count" |
   "percent" | "other", "flow": true | false, "tables": [names of the tables in `tables` the function reads]}}
   kind "other" when the rule is a convention (wording, format, scope) and not a quantity computed from the data;
   flow true when the value of a period is the sum over its days (amounts, counts of events), false for a state at the
   end of the period (stock left, debt left).
2. One ```python block defining `def measure(start, end):` that returns the rule's value (a plain number) for the period
   [start, end] ("YYYY-MM-DD" strings, both inclusive, the DSL period {{"kind": "range", "from": start, "to": end}};
   start None = from the first record; end is never after `as_of`).
   For a state, return it at the end of `end`. Use only `tables` (dict of pandas DataFrames, described below), `as_of`,
   pandas as pd, numpy as np{helpers}. No file access, no printing, no other definitions needed outside the function.
   Return None when this shop does not record what the rule needs (another shop may). In "tables" name only keys of
   `tables` (the CANONICAL SCHEMA below).
   Money is a whole number of đồng (round half up), a percent has 2 decimals, a count is an int.

=== RULEBOOK ===
{rulebook}

=== RULE ===
[{section}] {row}: {text}
{helper_doc}
=== DATA OF ONE SHOP OF THIS KIND ===
{block}
"""

HARNESS = """
import datetime as _dt, json as _json, math as _math
import numpy as np
import pandas as pd
{code}
_out = []
for _s, _e in {periods!r}:
    try:
        _v = measure(_s, _e)
        _v = _v.get("answer") if isinstance(_v, dict) else _v
        _v = _v.item() if hasattr(_v, "item") else _v
        _out.append(float(_v) if isinstance(_v, (int, float)) and not isinstance(_v, bool) else {{"bad": repr(_v)[:80]}})
    except Exception as _x:  # noqa: BLE001
        _out.append({{"error": f"{{type(_x).__name__}}: {{_x}}"[:200]}})
answer = {{"type": "string", "answer": _json.dumps(_out)}}
"""


def cards(parsed: dict) -> list[dict]:
    """The rows this split adds or changes vs TRAIN (whole new sections row by row), at most MAX_CARDS."""
    new_secs = [n for n in parsed if n not in GD.TRAIN and parsed[n]["text"]]
    out = [{"section": s, "row": r, "text": v["text"]} for s in new_secs for r, v in parsed[s]["rows"].items()]
    out += [r for r in GD.novel_rows(parsed) if r["section"] not in new_secs]
    for c in out:
        c["id"] = hashlib.sha1(f"{c['section']}|{c['row']}|{c['text']}".encode()).hexdigest()[:8]
    return out[:MAX_CARDS]


def messages(card, rulebook, block, helpers, hidden=()):
    from datamate.codehelp import helper_doc
    doc = ("\n=== HELPERS (already defined; they apply the general rulebook sections) ===\n" + helper_doc(hidden) + "\n") if helpers else ""
    return [{"role": "user", "content": WRITER.format(
        helpers=", and the helpers listed below" if helpers else "", rulebook=rulebook, section=card["section"],
        row=card["row"], text=card["text"], helper_doc=doc, block=block)}]


def _field(text, key):
    """The last value written for `key` in the reply: JSON ("key": v), YAML / bullet (key: v, **key**: v)."""
    ms = re.findall(r'[\"*`]?\b' + key + r'\b[\"*`]?\s*[:=]\s*\**\s*(\[[^\]]*\]|"[^"]*"|`[^`]*`|[A-Za-z_]+)', text)
    return ms[-1].strip('"`') if ms else None


def parse_reply(text):
    """-> (header dict, code) or None. Lenient: the fields may be JSON, YAML or bullets; output money / count = number;
    a code block cut off at the end of the reply counts."""
    text = re.sub(r"(?s)^.*</think>", "", text or "")
    blocks = [x for x in re.findall(r"```(?:python|py)?[ \t]*\n(.*?)(?:```|$)", text, re.DOTALL) if "def measure(" in x]
    if not blocks:
        return None
    meta = text[:text.rfind(blocks[-1])]  # the fields come before the code
    kind = _field(meta, "kind") or "measure"
    out = (_field(meta, "output") or "number").lower()
    unit = (_field(meta, "unit") or "").lower()
    out = "percent" if out == "percent" or unit == "percent" else "number" if out in {"number", "money", "count", "int", "float"} else out
    unit = unit if unit in UNITS else "percent" if out == "percent" else "other"
    flow = (_field(meta, "flow") or "").lower() == "true"
    tables = re.findall(r"[\w]+", _field(meta, "tables") or "")
    if kind != "measure" or out not in {"number", "percent"}:
        return None
    return {"kind": kind, "output": out, "unit": unit, "flow": flow, "tables": tables}, blocks[-1]


def _json_ok(s):
    try:
        json.loads(s)
        return True
    except ValueError:
        return False


def periods(as_of: dt.date):
    """all data, up to the end of last month, this month so far, last month: a flow must add up (all = 2 + 3)."""
    first = as_of.replace(day=1)
    last_end = first - dt.timedelta(days=1)
    return [(None, as_of.isoformat()), (None, last_end.isoformat()), (first.isoformat(), as_of.isoformat()),
            (last_end.replace(day=1).isoformat(), last_end.isoformat())]


def _clean(code):
    """The helpers are already in the namespace: drop imports of them a writer adds."""
    return "\n".join(x for x in code.splitlines() if not re.match(r"\s*(from\s+(helpers|codehelp|datamate\S*)\s+import|import\s+(helpers|codehelp))\b", x))


def _run(code, biz, ps, ctx, hidden=()):
    r = run_code(HARNESS.format(code=_clean(code), periods=ps), ctx["split"] / "data" / biz, ctx["split"] / "calendar.csv", ctx["as_of"][biz],
                 timeout=120, tables_path=ctx["pickles"][biz], helpers=True, hidden=hidden)
    if r["status"] != "ok":
        return [{"error": (r["status"] + " " + r["stderr"][-200:]).strip()}] * len(ps)
    return json.loads(r["answer"]["answer"])


def _none(v):
    return isinstance(v, dict) and v.get("bad") == "None"


def na(v, shop_tables, all_tables):
    """A cell with no value on this shop: None returned, an executor refusal (ExecError / Unanswerable, e.g. "no payments
    table", a period outside the data), or a KeyError on a table some shop has and this one lacks. A KeyError on anything
    else (a column the code guessed) is a bug and fails the candidate."""
    if _none(v):
        return True
    e = str(v.get("error", "")) if isinstance(v, dict) else ""
    if e.startswith(("ExecError", "Unanswerable")):
        return True
    m = re.match(r"KeyError: '([^']+)'", e)
    return bool(m) and m.group(1) in all_tables and m.group(1) not in shop_tables


def normalize(o, shop_tables, all_tables):
    return [{"bad": "None"} if na(v, shop_tables, all_tables) else v for v in o]


def _round(v, unit):
    return round(v) if unit in {"money", "count"} else round(v, 2)


def check(head, outs):
    """outs: {business: [4 values]} of the businesses that have the named tables -> None or the reason it fails."""
    if not outs:
        return "no business has its tables"
    vals = []
    for b, o in outs.items():  # None in a cell: no value there (e.g. a rate of a period without orders); it abstains when asked
        if any(not _none(v) and (not isinstance(v, float) or not math.isfinite(v)) for v in o):
            return f"{b}: {next(v for v in o if not _none(v) and (not isinstance(v, float) or not math.isfinite(v)))}"
        o = [v if isinstance(v, float) else None for v in o]
        if any(v is None for v in o[:3]) and head["flow"] and head["output"] == "number":
            return f"{b}: a flow with no value in a period"
        if head["unit"] == "count" and any(v is not None and (v != int(v) or v < 0) for v in o):
            return f"{b}: count not a whole number >= 0"
        if head["output"] == "percent" and any(v is not None and not 0 <= v <= 100 for v in o):
            return f"{b}: percent outside [0, 100]"
        if head["flow"] and head["output"] == "number" and abs(o[0] - (o[1] + o[2])) > max(1.0, 1e-6 * abs(o[0])):
            return f"{b}: a flow does not add up ({o[0]} != {o[1]} + {o[2]})"
        vals += [v for v in o if v is not None]
    if all(v == 0 for v in vals):
        return "all zero"
    return None


def accept(cands):
    """cands: [{head, code, outs, fail}] -> the chosen candidate or None (>= 2 agree and no other group of 2)."""
    groups: dict = {}
    for c in cands:
        if c["fail"] is None:
            key = (c["head"]["unit"], c["head"]["output"],
                   tuple(sorted((b, tuple(_round(v, c["head"]["unit"]) if isinstance(v, float) else None for v in o))
                                for b, o in c["outs"].items())))
            groups.setdefault(key, []).append(c)
    sizes = sorted((len(g) for g in groups.values()), reverse=True)
    if not sizes or sizes[0] < 2 or (len(sizes) > 1 and sizes[1] >= 2):
        return None
    return max(groups.values(), key=len)[0] | {"votes": sizes}


def enough(best, n_eligible):
    """At least 2 shops and 8 valued cells (4 cells when only one shop of the split has the tables): a measure that runs on
    one shop of several fits that shop's data."""
    cells = sum(isinstance(v, float) for o in best["outs"].values() for v in o)
    return (len(best["outs"]) >= 2 and cells >= 8) if n_eligible >= 2 else cells >= 4


def compile_split(llm, split, canon_by_biz, as_of_by_biz, parsed, work, hidden=(), samples=3, seed=0, log=print, only=None,
                  seconds=SECONDS):
    """Compile the split's novel rows; writes work/rulec/measures.json and returns the registry (also installed).
    only: explicit cards instead (the train proxy, where a hidden measure's own row plays the novel row)."""
    from datamate import fallback as F
    from datamate.llm import Req
    deadline = time.time() + seconds
    split, work = Path(split), Path(work) / "rulec"
    work.mkdir(parents=True, exist_ok=True)
    cs = cards(parsed) if only is None else only
    reg = {}
    if not cs:
        _save(work, reg, cs)
        return install(reg)
    rulebook = (split / "rulebook.md").read_text(encoding="utf-8")
    bizs = sorted(canon_by_biz)
    tmp = tempfile.mkdtemp(prefix="rulec_")  # the system temp dir, not the result folder (2 GB of table pickles)
    pickles = {}
    for b in bizs:
        pickles[b] = Path(tmp) / f"{b}.pkl"
        pickles[b].write_bytes(pickle.dumps({"tables": canon_by_biz[b]["tables"], "readme": canon_by_biz[b]["readme"]}))
    ctx = {"split": split, "pickles": pickles, "as_of": as_of_by_biz}
    blocks = {b: F.business_block(split / "data" / b, canon_by_biz[b]) for b in bizs}
    from datamate.parse.vn_text import fold

    def words(t):
        return set(re.findall(r"[a-z]{3,}", fold(t)))

    def shown(c):  # the shops whose README and columns share the most words with the rule: they likely record it
        w = words(c["section"] + " " + c["row"] + " " + c["text"])
        return sorted(bizs, key=lambda b: (-len(w & words(blocks[b])), b))
    reqs, meta = [], []
    for c in cs:
        for v, helpers in enumerate((True, False)):  # two prompt variants: with the verified helpers, and plain pandas
            for k in range(samples):
                top = shown(c)[:max(2, samples)]
                b = top[k % len(top)]  # each sample sees another of the shops most likely to record the rule
                reqs.append(Req(f"rulec:{c['id']}", v * 10 + k, messages(c, rulebook, blocks[b], helpers, hidden),
                                _seed(seed, c["id"], v, k)))
                meta.append((c, v, k, b))
    cfg = getattr(llm, "cfg", {})
    saved = {k: cfg[k] for k in ("max_tokens",) if k in cfg}
    cfg["max_tokens"] = max(cfg.get("max_tokens", 0), REPLY_TOKENS)  # thinking budget + JSON + a full function
    try:
        gens = llm.generate(reqs)
    finally:
        cfg.update(saved)
    by_card: dict = {}
    for (c, v, k, b), g in zip(meta, gens, strict=True):
        p = parse_reply(g.text)
        by_card.setdefault(c["id"], []).append({"variant": v, "sample": k, "shown": b, "parsed": p, "finish": g.finish,
                                                "raw": (g.text or "")[-4000:]})
    from concurrent.futures import ThreadPoolExecutor
    all_tables = {t for b in bizs for t in canon_by_biz[b]["tables"]}
    for c in cs:
        if time.time() > deadline:
            log(f"rulec: time cap reached, {c['id']} and later cards not verified")
            break
        cands = []
        for x in by_card[c["id"]]:
            if not x["parsed"]:
                continue
            head, code = x["parsed"]
            named = [t for t in head["tables"] if any(t in canon_by_biz[b]["tables"] for b in bizs)]  # names no shop has are ignored
            use = [b for b in bizs if all(t in canon_by_biz[b]["tables"] for t in named)]
            with ThreadPoolExecutor(WORKERS) as ex:  # one sandbox subprocess per business
                res = ex.map(lambda b, code=code: _run(code, b, periods(dt.date.fromisoformat(str(as_of_by_biz[b]))), ctx, hidden), use)
                res = [normalize(o, set(canon_by_biz[b]["tables"]), all_tables) for b, o in zip(use, res, strict=True)]
                outs = {b: o for b, o in zip(use, res, strict=True) if not all(_none(v) for v in o)}  # all None: the shop lacks it
            cands.append({"head": head, "code": code, "outs": outs, "fail": check(head, outs), "variant": x["variant"]})
        best = accept(cands)
        if best and not enough(best, len(use)):
            log(f"rulec {c['id']}: agreed on too little evidence ({len(best['outs'])} shops), not registered")
            best = None
        log(f"rulec {c['id']} [{c['section']}] {c['row']}: {len(by_card[c['id']])} replies, {len(cands)} parsed, "
            f"{sum(x['fail'] is None for x in cands)} pass, groups {best['votes'] if best else None}")
        if best:
            reg[f"rule_{c['id']}"] = {"card": c, "code": best["code"], "head": best["head"], "votes": best["votes"],
                                      "businesses": sorted(best["outs"]), "outputs": best["outs"]}
        (work / f"{c['id']}.json").write_text(json.dumps({"card": c, "candidates": [
            {k: x[k] for k in ("head", "code", "outs", "fail", "variant")} for x in cands], "replies": [
            {k: x[k] for k in ("variant", "sample", "shown", "finish", "raw")} | {"parsed": bool(x["parsed"])} for x in by_card[c["id"]]]},
            ensure_ascii=False, default=str), encoding="utf-8")
    _save(work, reg, cs)
    return install(reg, ctx)


def _seed(seed, cid, v, k):
    return (seed * 1_000_003 + int(cid, 16) * 31 + v * 7 + k) % (2**31)


def _save(work, reg, cs):
    (work / "measures.json").write_text(json.dumps({"version": VERSION, "cards": cs, "measures": reg}, ensure_ascii=False,
                                                   indent=1, default=str), encoding="utf-8")


def install(reg, ctx=None):
    from datamate.exec.spec import RULE_MEASURES
    REGISTRY.clear()
    REGISTRY.update(reg)
    RULE_MEASURES.clear()
    RULE_MEASURES.update({n: e["head"] for n, e in reg.items()})
    _CACHE.clear()
    if ctx is not None:
        _CTX.update(ctx)
    return REGISTRY


_CTX: dict = {}


def load(work, split, canon_by_biz, as_of_by_biz, files=None):
    """Install the compiled measures (every process that executes specs: parse shards, decide). files: the measures.json of
    each parse shard; a name registered by several shards keeps each shard's code for that shard's businesses."""
    files = files if files is not None else [Path(work) / "rulec" / "measures.json"]
    reg: dict = {}
    for f in files:
        if not Path(f).exists():
            continue
        for n, e in json.loads(Path(f).read_text(encoding="utf-8"))["measures"].items():
            x = reg.setdefault(n, {**e, "businesses": [], "code_by_biz": {}})
            for b in e["businesses"]:
                x["businesses"].append(b)
                x["code_by_biz"][b] = e["code"]
    if not reg:
        return install({})
    tmp = tempfile.mkdtemp(prefix="rulec_run_")
    pickles = {}
    for b in sorted({b for e in reg.values() for b in e["businesses"]} & set(canon_by_biz)):
        pickles[b] = Path(tmp) / f"{b}.pkl"
        pickles[b].write_bytes(pickle.dumps({"tables": canon_by_biz[b]["tables"], "readme": canon_by_biz[b]["readme"]}))
    return install(reg, {"split": Path(split), "pickles": pickles, "as_of": dict(as_of_by_biz)})


def vocab_lines() -> str:
    """Parse-prompt lines for the registered measures (empty when none: the prompt is unchanged)."""
    if not REGISTRY:
        return ""
    rows = [f"- `{n}` ({e['head']['output']}, {e['head']['unit']}{', a state at the period end' if not e['head']['flow'] else ''}) = "
            f"[{e['card']['section']}] {e['card']['row']}: {e['card']['text']}" for n, e in sorted(REGISTRY.items())]
    return ("\n=== MEASURES COMPILED FROM THIS SPLIT'S RULEBOOK ===\nUse one of these as `measure` (with `period` only: no where, "
            "by, args or compare) when the question asks exactly the quantity its rule defines.\n" + "\n".join(rows))


class RuleError(Exception):
    pass


def value(name, business, start, end):
    """The registered measure's value on a business and period; RuleError when it must abstain."""
    e = REGISTRY.get(name)
    if e is None:
        raise RuleError(f"unknown compiled measure {name}")
    if business not in e["businesses"] or business not in _CTX.get("pickles", {}):
        raise RuleError(f"{name} was not verified on this business")
    key = (name, business, None if start is None else str(start), str(end))
    if key not in _CACHE:
        _CACHE[key] = _run((e.get("code_by_biz") or {}).get(business, e["code"]), business, [(key[2], key[3])], _CTX)[0]
    v = _CACHE[key]
    if not isinstance(v, float) or not math.isfinite(v):
        raise RuleError(f"{name}: {v}")
    h = e["head"]
    if v == 0:
        raise RuleError(f"{name} is 0 (unverified zero)")
    if h["output"] == "percent" and not 0 <= v <= 100:
        raise RuleError(f"{name}: percent {v} outside [0, 100]")
    if h["unit"] == "count" and v != int(v):
        raise RuleError(f"{name}: count {v} is not whole")
    return h["output"], (int(_round(v, h["unit"])) if h["unit"] in {"money", "count"} else _round(v, h["unit"]))
