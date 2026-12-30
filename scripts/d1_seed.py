"""D1 seed (docs/experiments/2026-11-04-overhaul.md "D1"): stored samples 1-7 re-executed with the current code; ids where none executes
ok -> ids.json + samples.jsonl (those ids' rows) + g3_roles.json, so a parse kernel resumed from them generates only the re-parse samples.
  PYTHONPATH=scripts:src python scripts/d1_seed.py SPLIT OUT_DIR --runs RUN... [--override RUN...]"""
import argparse
import json
from pathlib import Path

import c_submit as C

from datamate.parse.run import read_jsonl


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("split")
    ap.add_argument("out")
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--override", nargs="*", default=[])
    ap.add_argument("--arm", default="P-q35")
    a = ap.parse_args(argv)
    by = C.load_samples(a.runs, a.arm)
    by.update(C.load_samples(a.override, a.arm))
    dead = lambda rs: not any(r["status"] == "ok" for r in rs if r["sample"] <= 7)
    cand = {i: [r for r in rs if r["sample"] <= 7] for i, rs in by.items() if dead(rs)}  # stored status first: re-exec only these
    qs = [q for q in read_jsonl(Path(a.split) / "questions.jsonl") if q["id"] in cand]
    C.reexec(cand, qs, a.split, a.runs + a.override)
    ids = sorted(i for i, rs in cand.items() if dead(rs))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "ids.json").write_text(json.dumps(ids))
    (out / "samples.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for i in ids for r in cand[i]), encoding="utf-8")
    (out / "g3_roles.json").write_text(json.dumps(C.load_g3(a.runs + a.override), ensure_ascii=False), encoding="utf-8")
    print(f"{len(ids)} dead ids of {len(by)}; samples per id {sorted({len(cand[i]) for i in ids})}")


if __name__ == "__main__":
    main()
