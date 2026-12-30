"""Model reply -> spec -> executed answer. Status: invalid_json | spec_invalid | exec_error | unsupported | ok | bug."""
import json
import re

from datamate.agent import split_think
from datamate.exec.run import ExecError, execute
from datamate.exec.spec import EXEC_ONLY_FIELDS, FIELDS, SpecError, measures
from datamate.norm import open_schema as OS
from datamate.norm.canon import _plain
from datamate.parse.evidence_classifier import resolve_catalog_alias, verify_missing_data

_FENCE = re.compile(r"```json\s*(.*?)```", re.DOTALL)


def _last_object(text):
    dec, i, last = json.JSONDecoder(), 0, None
    while (i := text.find("{", i)) >= 0:
        try:
            obj, end = dec.raw_decode(text, i)
        except json.JSONDecodeError:
            i += 1
            continue
        last, i = obj, end
    return last


def _where_long(w):
    """A one-key filter naming a DSL field, {field: value}, written in the long form; anything else unchanged."""
    if isinstance(w, dict) and len(w) == 1 and "field" not in w:
        (f, v), = w.items()
        if f in FIELDS or f in EXEC_ONLY_FIELDS:
            return {"field": f, "op": "in" if isinstance(v, list) else "eq", "value": v}
    return w


def normalize_spec(spec):
    """Normalize common syntactic variations from LLM generation without changing semantics."""
    if not isinstance(spec, dict):
        return spec
    if isinstance(spec.get("where"), dict):
        spec["where"] = [spec["where"]] if spec["where"] else []
    if isinstance(spec.get("compare"), dict) and isinstance(spec["compare"].get("where"), dict):
        spec["compare"]["where"] = [spec["compare"]["where"]] if spec["compare"]["where"] else []
    for holder in (spec, spec.get("compare")):  # shorthand {"shift": "afternoon"} -> {"field": "shift", "op": "eq", "value": "afternoon"}
        if isinstance(holder, dict) and isinstance(holder.get("where"), list):
            holder["where"] = [_where_long(w) for w in holder["where"]]
    pick = spec.get("pick")
    if isinstance(pick, dict) and isinstance(pick.get("k"), int) and pick["k"] > 1:
        if spec.get("type") in ("string", "number", "date"):
            spec["type"] = "list"
    elif isinstance(pick, dict) and pick.get("k") == 1 and spec.get("type") == "list":
        spec["type"] = "string"
    by = spec.get("by")
    if isinstance(by, str) and by not in {"day", "week", "month"} and spec.get("type") == "date":
        if (pick or {}).get("output", "key") == "key":
            spec["type"] = "list" if isinstance(pick, dict) and isinstance(pick.get("k"), int) and pick["k"] > 1 else "string"
    if spec.get("type") == "percent" and by and spec.get("having") and not spec.get("compare"):
        if not pick or not pick.get("output"):
            spec["pick"] = {**(pick or {}), "output": "share"}
    if spec.get("by") is None and "pick" in spec:
        del spec["pick"]
    if isinstance(spec.get("items"), list) and len(spec["items"]) == 1:
        inner = spec["items"][0]
        if isinstance(inner, dict) and (inner.get("type") in ("list", "table") or spec.get("type") == inner.get("type")):
            spec = inner
            pick = spec.get("pick")
    if isinstance(spec.get("where"), list):
        spec["where"] = [w for w in spec["where"] if not (isinstance(w, dict) and w.get("field") in {"month", "year", "day"})]
    if "period" not in spec and isinstance(spec.get("args"), dict) and "date" in spec["args"]:
        spec["period"] = {"kind": "day", "date": spec["args"]["date"]}
    p = spec.get("period")
    if isinstance(p, str) and p in ("all", "today", "yesterday", "this_week", "last_week", "this_month", "last_month", "ytd"):
        spec["period"] = p = {"kind": p}  # "period": "all" -> {"kind": "all"}
    if isinstance(p, dict) and "from" in p and "to" in p and p.get("kind") != "range":
        p["kind"] = "range"
    if isinstance(p, dict) and p.get("kind") in ("month", "week") and p.get(p["kind"]) in ("this_month", "last_month", "this_week", "last_week"):
        spec["period"] = p = {"kind": p[p["kind"]]}  # {"kind": "month", "month": "this_month"} -> the relative kind it names
    if isinstance(spec.get("compare"), dict):
        cmp = spec["compare"]
        if isinstance(cmp.get("vs"), str) and cmp["vs"] in {"last_period_same_length", "last_period", "previous_period"}:
            cmp["vs"] = "previous"
        if cmp.get("kind") == "trend":
            if "periods" in cmp and isinstance(cmp["periods"], list):
                norm_periods = []
                for p in cmp["periods"]:
                    if isinstance(p, str) and re.match(r"^\d{4}-\d{2}$", p):
                        norm_periods.append({"kind": "month", "month": p})
                    else:
                        norm_periods.append(p)
                cmp["periods"] = norm_periods
            if "by" in cmp and not spec.get("by"):
                spec["by"] = cmp["by"]
            elif not spec.get("by") and "periods" not in cmp:
                spec["by"] = "month"
    if isinstance(spec.get("items"), list):
        for item in spec["items"]:
            normalize_spec(item)
    return spec


def draft_spec(text):
    """The last complete ```json spec the model wrote inside reasoning that was cut off by the token budget, else None."""
    for block in reversed(_FENCE.findall(text)):
        try:
            spec = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(spec, dict) and "type" in spec:
            return spec
    return None


def extract_spec(text, truncated=False, markers=None):
    """(spec | None, status). Thinking is dropped; the last ```json block wins, else the last balanced {...}.
    A reply cut off inside its reasoning falls back to the last full spec drafted there (validated by the vote like any sample)."""
    visible, _ = split_think(text, *(markers or ()), truncated=truncated)
    blocks = _FENCE.findall(visible)
    try:
        spec = json.loads(blocks[-1]) if blocks else _last_object(visible)
    except json.JSONDecodeError:
        spec = None
    if not isinstance(spec, dict) and truncated and not visible:
        spec = draft_spec(text)
    if isinstance(spec, dict):
        return (normalize_spec(spec), "ok")
    return (None, "invalid_json")


def open_mentions(question, canon) -> list[str]:
    """Open columns (outside the role vocabulary) that look like what the question asks about: an absence claim must not stand."""
    if not question or not isinstance(canon, dict) or not canon.get("open"):
        return []
    return OS.mentions(question, canon["raw"], canon["open"], canon["readme"])


def _unproven(ans, canon, question):
    """An unanswerable answer while an open column may record the thing asked -> the error text, else None."""
    if isinstance(ans, dict) and ans.get("type") == "unanswerable" and (hits := open_mentions(question, canon)):
        return f"unanswerable not proven: open columns may record it: {hits[:3]}"
    return None


def _both_groups(spec, question, groups):
    """The phrase "cả X lẫn Y" (two catalogue groups) names the catalogue groups the question counts: a spec (or each part of its `expr`)
    with no item / group filter takes them as `where item_group in [...]`; the parser otherwise counts every line, accessories included."""
    def words(x):
        return " ".join(_plain(x).split())

    by_words = {words(g): g for g in groups if words(g)}
    alt = "|".join(re.escape(k) for k in sorted(by_words, key=len, reverse=True))
    m = alt and re.search(rf"\bca\s+({alt})\s+(?:lan|voi|va)\s+({alt})\b", words(question))
    if not m or m[1] == m[2]:
        return
    named = [by_words[m[1]], by_words[m[2]]]

    def add(s):
        if not isinstance(s, dict):
            return
        if isinstance(s.get("expr"), dict):
            for k in ("a", "b"):
                add(s["expr"].get(k))
            return
        where = s.get("where") or []
        if s.get("measure") and s.get("type") != "list" and s.get("by") != "item_group" \
                and not any(isinstance(w, dict) and w.get("field") in {"item", "item_group"} for w in where):
            s["where"] = [*where, {"field": "item_group", "op": "in", "value": named}]

    add(spec)


def named_groups(spec, canon, question):
    """_both_groups with the groups of the shop's catalogue (no-op without one)."""
    items = canon.get("tables", {}).get("items") if isinstance(canon, dict) else None
    if question and isinstance(spec, dict) and items is not None and "item_group" in getattr(items, "columns", ()):
        _both_groups(spec, question, [str(x) for x in items["item_group"].dropna().unique()])


def run_spec(spec, canon, as_of, hide=(), question=""):
    """(status, answer, error); answer is JSON-roundtripped so in-run and offline comparisons agree. hide: measures that count as unknown."""
    if isinstance(spec, dict):
        spec = normalize_spec(spec)
        if spec.get("_period_conflict") is True:
            return "spec_invalid", None, "unanswerable explanation conflicts with an explicit month"
        named_groups(spec, canon, question)
        # Catalog-aware dialect repair
        if isinstance(canon, dict) and "tables" in canon and "items" in canon["tables"]:
            cat_df = canon["tables"]["items"]
            if hasattr(cat_df, "columns") and "item_name" in cat_df.columns:
                cat_names = [str(x) for x in cat_df["item_name"].dropna().unique()]
                for w in spec.get("where") or []:
                    if isinstance(w, dict) and w.get("field") == "item" and isinstance(w.get("value"), str):
                        alias = resolve_catalog_alias(w["value"], cat_names)
                        if alias:
                            w["value"] = alias

    if spec.get("type") == "unsupported":
        if question and isinstance(canon, dict):
            ev = verify_missing_data(question, spec, canon)
            if ev.proves_missing:
                ans = {"type": "unanswerable", "reason": ev.reason, "evidence": {"checked_sources": ev.checked_tables}}
                if err := _unproven(ans, canon, question):
                    return "unsupported", None, err
                return "ok", json.loads(json.dumps(ans, default=str)), ""
            if ev.is_available:
                return "unsupported", None, f"unsupported_dsl: {ev.concept}"
        return "unsupported", None, str(spec.get("reason", ""))

    if bad := sorted(set(measures(spec)) & set(hide)):
        return "spec_invalid", None, f"unknown measure {bad[0]!r}"
    try:
        ans = execute(spec, canon, as_of)
    except SpecError as e:
        return "spec_invalid", None, str(e)
    except ExecError as e:
        return "exec_error", None, str(e)
    except Exception as e:  # noqa: BLE001 - recorded as status "bug", counted and inspected, never silent
        return "bug", None, f"{type(e).__name__}: {e}"
    if isinstance(ans, dict) and isinstance(ans.get("answer"), list) and ans.get("type") != "list":
        ans["type"] = "list"
    if err := _unproven(ans, canon, question):
        return "unsupported", None, err
    return "ok", json.loads(json.dumps(ans, default=str)), ""
