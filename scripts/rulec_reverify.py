"""Re-run rulec's parse + verify + accept on the replies a proxy run saved (CPU only), and compare with the hidden measures.
usage: python scripts/rulec_reverify.py --split data/train --roles v5_roles.json --proxy DIR"""
import argparse
import collections
import datetime as dt
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import rulec_proxy as RP

from datamate import rulec
from datamate.norm.canon import canonical


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True)
    ap.add_argument("--roles", required=True)
    ap.add_argument("--proxy", required=True)
    a = ap.parse_args()
    split = Path(a.split)
    roles = json.loads(Path(a.roles).read_text(encoding="utf-8"))
    as_of = {}
    for x in open(split / "questions.jsonl", encoding="utf-8"):
        q = json.loads(x)
        as_of[q["business_id"]] = max(as_of.get(q["business_id"], ""), q["as_of_date"])
    canon = {b: canonical(split / "data" / b, roles.get(b)) for b in sorted(as_of)}
    import pickle
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="rulec_rv_"))
    pickles = {}
    for b in canon:
        pickles[b] = tmp / f"{b}.pkl"
        pickles[b].write_bytes(pickle.dumps({"tables": canon[b]["tables"], "readme": canon[b]["readme"]}))
    ctx = {"split": split, "pickles": pickles, "as_of": as_of}
    report = {}
    for mdir in sorted(Path(a.proxy).iterdir()):
        cj = [f for f in (mdir / "rulec").glob("*.json") if f.name != "measures.json"] if (mdir / "rulec").exists() else []
        if not cj:
            continue
        measure, d = mdir.name, json.loads(cj[0].read_text(encoding="utf-8"))
        cands = []
        for r in d["replies"]:
            p = rulec.parse_reply(r["raw"])
            if not p:
                continue
            head, code = p
            named = [t for t in head["tables"] if any(t in canon[b]["tables"] for b in canon)]
            use = [b for b in canon if all(t in canon[b]["tables"] for t in named)]
            with ThreadPoolExecutor(rulec.WORKERS) as ex:
                res = list(ex.map(lambda b, code=code: rulec._run(code, b, rulec.periods(dt.date.fromisoformat(as_of[b])), ctx, (measure,)), use))
            alln = {t for b in canon for t in canon[b]["tables"]}
            res = [rulec.normalize(o, set(canon[b]["tables"]), alln) for b, o in zip(use, res, strict=True)]
            outs = {b: o for b, o in zip(use, res, strict=True) if not all(rulec._none(v) for v in o)}
            cands.append({"head": head, "code": code, "outs": outs, "fail": rulec.check(head, outs), "variant": r["variant"]})
        best = rulec.accept(cands)
        if best and not rulec.enough(best, len(use)):
            best = None
        cells = collections.Counter()
        per_cand = []
        for c in cands:  # every passing candidate against the hidden measure, accepted or not (judge / accept-rule study)
            cc = collections.Counter()
            for b, o in c["outs"].items():
                ps = rulec.periods(dt.date.fromisoformat(as_of[b]))
                for (s, e), v in zip(ps, o, strict=True):
                    t = RP.truth(canon[b], as_of[b], measure, s, e)
                    if not isinstance(t, float) or not isinstance(v, float):
                        cc["no_pair"] += 1
                    else:
                        cc["agree" if abs(v - t) <= max(0.5, 1e-4 * abs(t)) else "disagree"] += 1
            per_cand.append({"variant": c["variant"], "fail": c["fail"], "head": c["head"], "cells": dict(cc)})
            if best is not None and c["code"] == best["code"] and c["variant"] == best["variant"]:
                cells = cc
        both = cells["agree"] + cells["disagree"]
        report[measure] = {"replies": len(d["replies"]), "parsed": len(cands), "pass": sum(c["fail"] is None for c in cands),
                           "registered": best is not None, "votes": best and best["votes"],
                           "agreement": round(cells["agree"] / both, 3) if both else None, "candidates": per_cand}
        print(measure, json.dumps({k: v for k, v in report[measure].items() if k != "candidates"}), flush=True)
        for pc in per_cand:
            print("   ", pc["variant"], str(pc["fail"])[:90], pc["cells"], flush=True)
    (Path(a.proxy) / "reverify.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
