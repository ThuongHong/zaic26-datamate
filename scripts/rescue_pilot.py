"""Rescue feedback pilot (docs/experiments/2026-11-04-overhaul.md): blind samples 4-5 vs feedback samples 6-7 on the DEV regression run, each with samples 1-3 through fallback.a1.
  OMP_NUM_THREADS=2 .venv/bin/python scripts/rescue_pilot.py"""
import sys

sys.path[:0] = ["scripts", "src"]
from math import comb

import c_submit as C

from datamate import fallback as F
from datamate.parse.run import read_jsonl
from datamate.score import score_one

binomtest = lambda k, n: type("R", (), {"pvalue": min(1.0, 2 * sum(comb(n, j) for j in range(min(k, n - k) + 1)) / 2 ** n)})
run = "runs/_v6dev-20261105-125251/out"
by = C.load_samples([run], "P-q35")
by = {i: rs for i, rs in by.items() if any(r["sample"] >= 4 for r in rs)}
split = "data/train"
qs = [q for q in read_jsonl(f"{split}/questions.jsonl") if q["id"] in by]
C.reexec(by, qs, split, [run])
gold = {r["id"]: r for r in read_jsonl(f"{split}/answers.jsonl")}
res = {}
for arm, keep in (("blind", {1, 2, 3, 4, 5}), ("fb", {1, 2, 3, 6, 7})):
    s = {}
    for i, rs in by.items():
        a = F.a1([r for r in rs if r["sample"] in keep])
        s[i] = 0 if a is None else score_one(C.submission_line({"id": i, "answer": a}), gold[i])
    res[arm] = s
    print(arm, "c/w/a", sum(v == 1 for v in s.values()), sum(v == -1 for v in s.values()), sum(v == 0 for v in s.values()))
b = sum(res["blind"][i] == 1 and res["fb"][i] != 1 for i in by); c = sum(res["blind"][i] != 1 and res["fb"][i] == 1 for i in by)
print("n", len(by), "blind-only correct", b, "fb-only correct", c, "p", binomtest(b, b + c).pvalue if b + c else "n/a")
print("dPA on rescued (fb - blind):", (sum(res["fb"].values()) - sum(res["blind"].values())) / len(by))
