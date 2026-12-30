"""Official-rule scorer: correct +1, wrong -1, abstain 0; PA = mean over reference questions."""
import argparse
import json
import math
import re
import unicodedata
from collections import defaultdict


def normalize_text(s) -> str:
    if s is None or (isinstance(s, float) and math.isnan(s)):  # missing cell (NaN/None) is "", never the text "nan"
        return ""
    s = s if isinstance(s, str) else str(s)  # a number in a text column
    s = unicodedata.normalize("NFC", s).lower()
    s = "".join(c if c.isalnum() or c.isspace() or unicodedata.category(c)[0] == "M" else " " for c in s)
    return re.sub(r"\s+", " ", s).strip()


def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _num_ok(p, r) -> bool:
    return _is_num(p) and _is_num(r) and math.isclose(p, r, rel_tol=1e-9, abs_tol=1e-6)  # r is a model answer in agree()


def _pct_ok(p, r) -> bool:
    return _is_num(p) and _is_num(r) and abs(round(p, 2) - round(r, 2)) < 1e-9


def _str_ok(p, r, aliases) -> bool:
    # r is non-str only when comparing two model answers (agree); a malformed one matches nothing
    return isinstance(p, str) and isinstance(r, str) and normalize_text(p) in {normalize_text(x) for x in [r, *aliases]}


def _cell_ok(p, r, aliases) -> bool:
    return _num_ok(p, r) if _is_num(r) else _str_ok(p, r, aliases)


def _list_ok(p, r, alias) -> bool:
    if not isinstance(p, list) or not isinstance(r, list) or len(p) != len(r):
        return False
    return all(_cell_ok(pe, re_, alias[i] if alias else []) for i, (pe, re_) in enumerate(zip(p, r)))


def _table_ok(p, r, alias) -> bool:
    if not (isinstance(p, dict) and isinstance(p.get("columns"), list) and isinstance(p.get("rows"), list)):
        return False
    pc, rc, prows, rrows = p["columns"], r["columns"], p["rows"], r["rows"]
    if len(pc) != len(rc) or len(prows) != len(rrows):
        return False
    if not all(isinstance(c, str) for c in pc) or not all(isinstance(x, list) and len(x) == len(rc) for x in prows):
        return False
    pn, rn = [normalize_text(c) for c in pc], [normalize_text(c) for c in rc]
    # reorder pred cells into reference column order when names match, else by position
    order = [pn.index(c) for c in rn] if sorted(pn) == sorted(rn) and len(set(rn)) == len(rn) else range(len(rc))
    prows = [[row[i] for i in order] for row in prows]

    def row_ok(prow, j):
        return all(_cell_ok(c, rrows[j][k], (alias[j] if alias and k == 0 else [])) for k, c in enumerate(prow))

    ok = [[j for j in range(len(rrows)) if row_ok(prow, j)] for prow in prows]
    owner: dict[int, int] = {}  # ref row -> pred row (Kuhn bipartite matching)

    def assign(i, seen):
        for j in ok[i]:
            if j not in seen:
                seen.add(j)
                if j not in owner or assign(owner[j], seen):
                    owner[j] = i
                    return True
        return False

    return all(assign(i, set()) for i in range(len(prows)))


def score_one(pred: dict | None, ref: dict) -> int:
    if not isinstance(pred, dict) or pred.get("type") in (None, "abstain"):
        return 0
    if "reason" in pred and not isinstance(pred["reason"], str):
        return 0
    t, p = ref["type"], pred.get("answer")
    if pred["type"] != t:
        return -1
    a = ref.get("alias") or []
    if t == "unanswerable":
        ok = True
    elif t == "number":
        ok = _num_ok(p, ref["answer"])
    elif t == "percent":
        ok = _pct_ok(p, ref["answer"])
    elif t == "string":
        ok = _str_ok(p, ref["answer"], a)
    elif t == "date":
        ok = isinstance(p, str) and p == ref["answer"]
    elif t == "boolean":
        ok = isinstance(p, bool) and p == ref["answer"]
    elif t == "list":
        ok = _list_ok(p, ref["answer"], a)
    elif t == "table":
        ok = _table_ok(p, ref["answer"], a)
    else:
        ok = False
    return 1 if ok else -1


def _read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield line


def _summ(scores) -> dict:
    n = len(scores)
    c, w = scores.count(1), scores.count(-1)
    return {"n": n, "correct": c, "wrong": w, "abstain": n - c - w, "pa": (c - w) / n if n else 0.0}


def score_files(sub_path, answers_path, questions_path=None) -> dict:
    refs = {}
    for line in _read_jsonl(answers_path):
        r = json.loads(line)
        refs[r["id"]] = r
    preds, unknown, dup = {}, 0, 0
    for line in _read_jsonl(sub_path):
        try:
            p = json.loads(line)
            pid = p["id"]
            hash(pid)
        except (ValueError, TypeError, KeyError):
            continue  # unreadable line: no usable id, so the question stays missing -> abstain
        if pid not in refs:
            unknown += 1
        elif pid in preds:
            dup += 1
        else:
            preds[pid] = p
    per_q = {i: score_one(preds.get(i), r) for i, r in refs.items()}
    out = _summ(list(per_q.values()))
    out["accuracy"] = out["correct"] / out["n"]
    groups = defaultdict(list)
    for i, r in refs.items():
        groups[r["type"]].append(per_q[i])
    out["by_type"] = {t: _summ(v) for t, v in sorted(groups.items())}
    if questions_path:
        biz = defaultdict(list)
        for line in _read_jsonl(questions_path):
            q = json.loads(line)
            if q["id"] in per_q:
                biz[q["business_id"]].append(per_q[q["id"]])
        out["by_business"] = {b: _summ(v) for b, v in sorted(biz.items())}
    out |= {"unknown_ids": unknown, "duplicate_ids": dup, "per_question": per_q}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sub")
    ap.add_argument("answers")
    ap.add_argument("--questions")
    ap.add_argument("--out", help="write per-question scores as jsonl")
    a = ap.parse_args()
    s = score_files(a.sub, a.answers, a.questions)
    per_q = s.pop("per_question")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.writelines(json.dumps({"id": i, "score": v}) + "\n" for i, v in per_q.items())
    print(json.dumps(s, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
