"""Train proxy for datamate.rulec (idea 5): hide a measure, hand its own rulebook row to the compiler as if it were new, and
compare the compiled measure with the hidden one on every train business x 4 periods (cell agreement), the ship metric.

usage: python scripts/rulec_proxy.py --split data/train --roles v5_roles.json --config configs/prod_c7_molab.json --out DIR
       --task "delivery_batches=Vật liệu xây dựng|Giao nhiều đợt" [--task ...] [--samples 2]"""
import argparse
import collections
import datetime as dt
import json
from pathlib import Path

from datamate import rulec
from datamate.exec.run import ExecError, Unanswerable, execute
from datamate.guard import parse_rulebook
from datamate.norm.canon import canonical


def truth(canon, as_of, measure, s, e):
    spec = {"type": "number", "measure": measure, "period": {"kind": "range", "from": s or "2000-01-01", "to": e}}
    try:
        v = execute(spec, canon, as_of)["answer"]
        return float(v) if isinstance(v, (int, float)) else None
    except (ExecError, Unanswerable, ValueError, KeyError) as x:
        return f"{type(x).__name__}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True)
    ap.add_argument("--roles", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--task", action="append", required=True)
    ap.add_argument("--samples", type=int, default=2)
    a = ap.parse_args()
    from datamate.parse.run import configure
    from datamate.predict import make_llm
    split, out = Path(a.split), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    roles = json.loads(Path(a.roles).read_text(encoding="utf-8"))
    qs = [json.loads(x) for x in open(split / "questions.jsonl", encoding="utf-8")]
    as_of = {}
    for q in qs:
        as_of[q["business_id"]] = max(as_of.get(q["business_id"], ""), q["as_of_date"])
    canon = {b: canonical(split / "data" / b, roles.get(b)) for b in sorted(as_of)}
    parsed = parse_rulebook((split / "rulebook.md").read_text(encoding="utf-8"))
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    llm = make_llm(cfg)
    configure(llm, True)
    report = {}
    for t in a.task:
        measure, ref = t.split("=", 1)
        sec, row = ref.split("|", 1)
        card = {"section": sec, "row": row, "text": parsed[sec]["rows"][row]["text"], "id": rulec.hashlib.sha1(ref.encode()).hexdigest()[:8]}
        reg = rulec.compile_split(llm, split, canon, as_of, parsed, out / measure, hidden=(measure,), samples=a.samples, only=[card])
        name = f"rule_{card['id']}"
        cells = collections.Counter()
        rows = []
        for b in sorted(canon):
            ps = rulec.periods(dt.date.fromisoformat(as_of[b]))
            tv = [truth(canon[b], as_of[b], measure, s, e) for s, e in ps]
            cv = (reg.get(name) or {}).get("outputs", {}).get(b)
            for i, x in enumerate(tv):
                c = None if cv is None else cv[i]
                if not isinstance(x, float):
                    cells["truth_none" + ("_compiled_value" if isinstance(c, float) and c != 0 else "")] += 1
                elif c is None:
                    cells["not_compiled_here"] += 1
                elif isinstance(c, float) and abs(c - x) <= max(0.5, 1e-4 * abs(x)):
                    cells["agree"] += 1
                else:
                    cells["disagree"] += 1
            rows.append({"business": b, "truth": tv, "compiled": cv})
        both = cells["agree"] + cells["disagree"]
        report[measure] = {"registered": name in reg, "votes": (reg.get(name) or {}).get("votes"), "cells": dict(cells),
                           "agreement": round(cells["agree"] / both, 3) if both else None, "rows": rows}
        print(measure, json.dumps({k: v for k, v in report[measure].items() if k != "rows"}, ensure_ascii=False), flush=True)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
