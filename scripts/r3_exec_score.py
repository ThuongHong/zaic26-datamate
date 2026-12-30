"""R3: run generated pandas code locally, score it with datamate.score, bucket the failures."""
import argparse
import json
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from datamate.sandbox import RUNNER, TYPES, extract_code, strip_io_vars
from datamate.score import score_one

TRAIN = Path("data/train")


def run_code(code, biz_dir, as_of, timeout=60, tmp_root=None):
    """Return (pred_dict_or_None, bucket_or_None, stderr_tail)."""
    with tempfile.TemporaryDirectory(dir=tmp_root) as td:
        (Path(td) / "gen.py").write_text(code, encoding="utf-8")
        (Path(td) / "runner.py").write_text(RUNNER, encoding="utf-8")
        cal = str((TRAIN / "calendar.csv").resolve())
        cmd = [sys.executable, "-I", "runner.py", str(Path(biz_dir).resolve()), cal, as_of, "gen.py"]
        try:
            r = subprocess.run(cmd, cwd=td, capture_output=True, text=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            return None, "timeout", ""
    if r.returncode != 0:
        return None, "exec_error", r.stderr[-500:]
    try:
        pred = json.loads(r.stdout.strip().splitlines()[-1])["answer"]
    except (ValueError, IndexError, KeyError):
        return None, "exec_error", ("bad runner output: " + r.stdout)[-500:]
    if not isinstance(pred, dict) or pred.get("type") not in TYPES:
        return None, "no_answer", ""
    return pred, None, r.stderr[-500:]


def grade(gen, q, ref, timeout=60, tmp_root=None, strict=False):
    code, fenced = extract_code(gen["text"])
    code = code if strict else strip_io_vars(code)
    trunc = gen.get("finish_reason") == "length"
    if not fenced:
        pred, bucket, err = None, "no_code", ""
    else:
        pred, bucket, err = run_code(code, TRAIN / "data" / q["business_id"], q["as_of_date"], timeout, tmp_root)
    score = score_one(pred, ref) if pred else None
    if bucket is None:
        bucket = "ok" if score == 1 else ("wrong_type" if pred["type"] != ref["type"] else "wrong_value")
    return {"id": q["id"], "business_id": q["business_id"], "bucket": bucket, "truncated": trunc,
            "pred": pred, "ref_type": ref["type"], "score": score, "stderr": err[-500:]}


def bootstrap_ci(ok, n_boot=2000):
    rng = random.Random(0)
    accs = sorted(sum(rng.choices(ok, k=len(ok))) / len(ok) for _ in range(n_boot))
    return [accs[int(0.025 * n_boot)], accs[int(0.975 * n_boot) - 1]]


def summarize(rows, metrics=None):
    ok = [r["bucket"] == "ok" for r in rows]
    by = lambda key: {k: sum(r["bucket"] == "ok" for r in rows if r[key] == k) / sum(r[key] == k for r in rows)
                      for k in sorted({r[key] for r in rows})}
    s = {"n": len(rows), "accuracy": sum(ok) / len(rows), "accuracy_ci95": bootstrap_ci(ok),
         "buckets": {b: sum(r["bucket"] == b for r in rows) for b in sorted({r["bucket"] for r in rows})},
         "accuracy_by_type": by("ref_type"), "accuracy_by_business": by("business_id"),
         "truncation_rate": sum(r["truncated"] for r in rows) / len(rows)}
    for k in ("config", "gen_tok_s", "load_s", "gen_s"):
        if metrics and k in metrics:
            s[k] = metrics[k]
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir")
    ap.add_argument("--oracle", action="store_true")
    ap.add_argument("--strict", action="store_true",
                    help="run code as generated (pre-registered); default strips DATA_DIR/... reassignments")
    a = ap.parse_args()
    run = Path(a.run_dir)
    read = lambda p: [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]
    refs = {r["id"]: r for r in read(TRAIN / "answers.jsonl")}
    qs = {q["id"]: q for q in read(TRAIN / "questions.jsonl")}
    if a.oracle:
        run.mkdir(parents=True, exist_ok=True)
        ids = json.loads(Path("runs/r3/task_ids.json").read_text())
        with open(run / "generations.jsonl", "w", encoding="utf-8") as f:
            for i in ids:
                ans = {"type": refs[i]["type"], "answer": refs[i]["answer"]}
                text = f"```python\nanswer = {ans!r}\n```"
                f.write(json.dumps({"id": i, "text": text, "finish_reason": "stop"}, ensure_ascii=False) + "\n")
    gens = read(run / "generations.jsonl")
    tmp = run / "tmp"
    tmp.mkdir(exist_ok=True)
    workers = min(int(os.environ.get("R3_WORKERS", "4")), 8)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        rows = list(ex.map(lambda g: grade(g, qs[g["id"]], refs[g["id"]], tmp_root=tmp, strict=a.strict),
                           gens))
    sfx = "_strict" if a.strict else ""
    with open(run / f"exec{sfx}.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    mp = run / "metrics.json"
    s = summarize(rows, json.loads(mp.read_text()) if mp.exists() else None)
    (run / f"summary{sfx}.json").write_text(json.dumps(s, ensure_ascii=False, indent=2))
    print(json.dumps(s, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
