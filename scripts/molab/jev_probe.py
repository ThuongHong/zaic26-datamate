"""Jev-Style-0.8B-Decision-v3 attribute probe on Molab: typed decisions about each question, no answers involved.

usage: python jev_probe.py QUESTIONS.jsonl OUT.jsonl [--model-dir /marimo/models/Jev-Style-0.8B-Decision-v3] [--device cuda]
QUESTIONS rows {id, question} (questions only: no gold or answers go to Molab). OUT rows {id, answers}: per typed question the
choice and probabilities (choice) or P(true) (noul). The question set QS is the attribute vocabulary scripts/jev_labels.py
scores against labels derived locally from verified specs.
"""
import json
import sys
import time

from jev_style import JevStyle, choice, noul

QS = {
    "shape": choice("What kind of answer does the shop owner's question ask for?", {
        "number": "one number: an amount of money, a count or an average",
        "percent": "a percentage, a rate or a share",
        "list": "several values or several names, in an order",
        "table": "a table with one value for each row",
        "name": "the name of one item, customer, staff member, supplier or group",
        "date": "a date, a day or a month",
        "yes_no": "yes or no, or which of two is larger",
    }),
    "measure": choice("What does the question measure?", {
        "sales_money": "money from sales: revenue, sales amount, average order value",
        "quantity": "quantity of goods sold or bought",
        "order_count": "number of orders, invoices or tickets",
        "profit": "profit or margin",
        "import": "goods bought in from suppliers: import slips and their money",
        "stock": "stock left in the store, lots and expiry dates",
        "debt": "money customers still owe, instalments and repayments",
        "other": "something else: commission, warranty, customers, staff, time of day",
    }),
    "names_customer": noul("The question names one particular customer."),
    "names_item": noul("The question names a particular product, product group, model or brand."),
    "names_staff": noul("The question names a particular staff member or worker."),
    "ranks": noul("The question asks for the top, most, least or best ones."),
}


def main():
    src, out = sys.argv[1], sys.argv[2]
    model_dir = sys.argv[sys.argv.index("--model-dir") + 1] if "--model-dir" in sys.argv else "/marimo/models/Jev-Style-0.8B-Decision-v3"
    device = sys.argv[sys.argv.index("--device") + 1] if "--device" in sys.argv else "cuda"
    js = JevStyle.from_pretrained("chaoliangUNSW/Jev-Style-0.8B-Decision-v3", model_dir=model_dir, device=device)
    rows = [json.loads(x) for x in open(src, encoding="utf-8")]
    t0 = time.time()
    with open(out, "w", encoding="utf-8") as f:
        for i, r in enumerate(rows):
            a = js.decide(r["question"], QS).get("answers", {})
            f.write(json.dumps({"id": r["id"], "answers": a}, ensure_ascii=False) + "\n")
            if i % 200 == 0:
                print(i, len(rows), round(time.time() - t0), "s", flush=True)
    print("DONE", len(rows), round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
