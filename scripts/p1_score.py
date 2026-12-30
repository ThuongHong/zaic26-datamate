"""Score runs/p1-*/out/submission.jsonl locally against train answers, restricted to the run's task ids."""
import argparse
import collections
import json
import random
from pathlib import Path

from datamate.score import score_one

TRAIN = Path("data/train")


def read(p):
    return [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]


def cluster_bootstrap(rows, key, n_boot=2000, seed=0):
    """95% CI of mean(key(row)) resampling businesses (clusters) with replacement."""
    by = collections.defaultdict(list)
    for r in rows:
        by[r["business_id"]].append(key(r))
    sums = [(sum(v), len(v)) for v in by.values()]
    rng, vals = random.Random(seed), []
    for _ in range(n_boot):
        pick = rng.choices(sums, k=len(sums))
        vals.append(sum(s for s, _ in pick) / sum(n for _, n in pick))
    vals.sort()
    return [vals[int(0.025 * n_boot)], vals[int(0.975 * n_boot) - 1]]


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir")
    run = Path(ap.parse_args().run_dir)
    ids = json.loads(Path("runs/p1/task_ids.json").read_text())
    refs = {r["id"]: r for r in read(TRAIN / "answers.jsonl")}
    qs = {q["id"]: q for q in read(TRAIN / "questions.jsonl")}
    subs = {r["id"]: r for r in read(run / "out" / "submission.jsonl")}
    logs = {i: json.loads(p.read_text()) for i in ids if (p := run / "out" / "logs" / f"{i}.json").exists()}
    leaks = [i for i, lg in logs.items() for t in lg["turns"]
             if any(s in (t.get("code") or "") for s in ("answers.jsonl", "/kaggle/input"))]
    if leaks:
        raise SystemExit(f"generated code touches answers or the raw input mount: {sorted(set(leaks))[:10]}")
    rows = []
    for i in ids:
        sc = score_one(subs.get(i), refs[i])
        rows.append({"id": i, "business_id": qs[i]["business_id"], "type": refs[i]["type"], "score": sc,
                     "ok": int(sc == 1), "answered": i in subs and subs[i]["type"] != "abstain"})
    by = lambda k: {v: {"n": sum(r[k] == v for r in rows), "accuracy": mean(r["ok"] for r in rows if r[k] == v),
                        "pa": mean(r["score"] for r in rows if r[k] == v)} for v in sorted({r[k] for r in rows})}
    turns = [len(lg["turns"]) for lg in logs.values()]
    gen = [sum(t.get("n_gen_tokens", 0) for t in lg["turns"]) for lg in logs.values()]
    s = {"n": len(rows), "n_missing_submission": sum(i not in subs for i in ids),
         "accuracy": mean(r["ok"] for r in rows), "accuracy_ci95": cluster_bootstrap(rows, lambda r: r["ok"]),
         "pa": mean(r["score"] for r in rows), "pa_ci95": cluster_bootstrap(rows, lambda r: r["score"]),
         "answer_rate": mean(r["answered"] for r in rows), "by_type": by("type"), "by_business": by("business_id"),
         "status_counts": dict(collections.Counter(lg["status"] for lg in logs.values())),
         "avg_turns": mean(turns), "avg_gen_tokens": mean(gen)}
    (run / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=2))
    print(json.dumps(s, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
