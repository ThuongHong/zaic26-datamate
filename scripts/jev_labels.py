"""Evaluation only (local): question attributes from verified specs, scored against Jev probe predictions.

usage: jev_labels.py PRED.jsonl [--runs runs/r8/r8_train_b3072:data/train:data/train/answers.jsonl ...]
A question's label comes from its first sample whose executed spec (replay candidate parse.answer) scores 1 against the
reference: shape (answer type), measure family, whether it names a customer / item / staff, whether it ranks. Questions
without such a sample get no label. Prints per split and attribute: n, accuracy (noul at 0.5), and the confusion of shape.
Labels stay local: only questions went to Molab.
"""
import argparse
import ast
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from datamate.score import score_one  # noqa: E402

SHAPE = {"number": "number", "percent": "percent", "list": "list", "table": "table", "string": "name", "date": "date", "boolean": "yes_no"}
FAMILY = {
    "sales_money": {"revenue", "avg_order_value", "customer_pays", "voucher_total", "points_total", "ship_total", "tradein_total"},
    "quantity": {"qty", "net_qty", "import_qty"},
    "order_count": {"order_count", "status_count", "active_days"},
    "profit": {"gross_profit", "net_profit"},
    "import": {"import_total", "import_count", "avg_import_price"},
    "stock": {"stock", "stock_big", "stock_value", "expiring_value", "expiring_lots", "expiring_items", "nearest_expiry"},
    "debt": {"debt_left", "debt_age", "overdue_customers", "instalments_due", "instalments_left", "instalments_overdue",
             "instalments_due_count", "cash_in"},
}
ITEM_FIELDS = {"item", "item_group", "model", "model_line", "brand", "size", "ingredient"}


def attributes(spec):
    if not isinstance(spec, dict) or spec.get("type") in (None, "unanswerable", "unsupported"):
        return None
    first = (spec.get("items") or [spec])[0] if spec.get("items") else spec
    where = [w for s in (spec.get("items") or [spec]) for w in (s.get("where") or []) if isinstance(w, dict)]
    m = first.get("measure") or ((first.get("expr") or {}).get("a") or {}).get("measure")
    fam = next((f for f, ms in FAMILY.items() if m in ms), "other")
    pick = first.get("pick") or {}
    return {"shape": SHAPE.get(spec["type"], "number"), "measure": fam,
            "names_customer": any(w.get("field") == "customer" for w in where),
            "names_item": any(w.get("field") in ITEM_FIELDS for w in where),
            "names_staff": any(w.get("field") == "staff" for w in where),
            "ranks": bool(first.get("by")) and bool(pick.get("k") or pick.get("order")) and pick.get("output") != "count"}


def labels(run, ref_path):
    ref = {r["id"]: r for r in map(json.loads, open(ref_path, encoding="utf-8"))}
    specs = {(r["id"], r["sample"]): r.get("spec") for r in map(json.loads, (Path(run) / "samples.jsonl").open(encoding="utf-8"))}
    out = {}
    for row in map(json.loads, (Path(run) / "replay.jsonl").open(encoding="utf-8")):
        for c in row["meta"].get("candidates") or []:
            a = (c.get("parse") or {}).get("answer")
            a = ast.literal_eval(a) if isinstance(a, str) and a[:1] in "{[" else a
            if isinstance(a, dict) and a.get("type") not in (None, "unanswerable") and score_one(a, ref[row["id"]]) == 1:
                lab = attributes(specs.get((row["id"], int(c["sample"]))))
                if lab:
                    out[row["id"]] = lab
                    break
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pred", nargs="?")
    ap.add_argument("--dump", help="write {id, question, labels} of the FIRST --runs entry (the train split) and exit")
    ap.add_argument("--runs", nargs="+", default=["runs/r8/r8_train_b3072:train:data/train/answers.jsonl",
                                                  "runs/r8/r8_public_b3072:public:submission_gold.jsonl"])
    a = ap.parse_args()
    if a.dump:
        run, name, ref = a.runs[0].split(":")
        if name != "train":
            raise SystemExit("training labels come from the train split only")
        lab = labels(run, ref)
        qs = {q["id"]: q["question"] for q in map(json.loads, open("data/train/questions.jsonl", encoding="utf-8"))}
        with open(a.dump, "w", encoding="utf-8") as f:
            for qid, lb in sorted(lab.items()):
                f.write(json.dumps({"id": qid, "question": qs[qid], "labels": lb}, ensure_ascii=False) + "\n")
        print(len(lab), "train label rows ->", a.dump)
        return
    pred = {r["id"]: r["answers"] for r in map(json.loads, open(a.pred, encoding="utf-8"))}
    for spec in a.runs:
        run, name, ref = spec.split(":")
        lab = labels(run, ref)
        print(f"== {name}: {len(lab)} labelled questions")
        conf = collections.Counter()
        for attr in ("shape", "measure", "names_customer", "names_item", "names_staff", "ranks"):
            ok = n = 0
            for qid, lb in lab.items():
                p = pred.get(qid, {}).get(attr)
                if p is None:
                    continue
                guess = p.get("choice") if "choice" in p else (p.get("noul", 0) >= 0.5)
                n += 1
                ok += guess == lb[attr]
                if attr == "shape":
                    conf[(lb[attr], guess)] += 1
            print(f"  {attr:15} n={n:5} acc={ok / max(n, 1):.3f}")
        print("  shape confusion (label -> guess, top):", conf.most_common(12))


if __name__ == "__main__":
    main()
