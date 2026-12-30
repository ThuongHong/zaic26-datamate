"""C oracle M4 (pre-reg docs/experiments/2026-10-29-c-oracle.md §2): run the frozen executor once on the committed blind
specs, score against train gold, write result.json. Refuses if exec/norm/scorer/DSL differ from freeze F, if the specs
are not committed, or if a result already exists (one scoring). result.json holds predictions and scores, never gold."""
import argparse
import collections
import json
import os
import subprocess
import warnings
from pathlib import Path

from p1_score import cluster_bootstrap

from datamate.exec.run import ExecError, execute
from datamate.exec.spec import SpecError
from datamate.norm.canon import canonical
from datamate.score import score_one

DIR = Path("docs/experiments/2026-10-29-c-oracle")
ROOT = Path("data/train")
FROZEN = ["src/datamate/exec", "src/datamate/norm", "src/datamate/score.py", "docs/research/c_dsl.md"]


def run_one(s, canon):
    """(pred, status) with status ok | unsupported | spec_invalid | exec_error | bug; anything but ok is an abstain."""
    if s["spec"]["type"] == "unsupported":
        return None, "unsupported"
    try:
        return execute(s["spec"], canon, s["as_of_date"]), "ok"
    except SpecError as e:
        return {"error": str(e)}, "spec_invalid"
    except ExecError as e:
        return {"error": str(e)}, "exec_error"
    except Exception as e:  # noqa: BLE001 - a crash is an abstain in the pipeline; tagged for the failure analysis
        return {"error": f"{type(e).__name__}: {e}"}, "bug"


def summarize(rows):
    sc = [r["score"] for r in rows]
    n, ok = len(sc), sc.count(1)
    by = lambda k: {v: {"n": len(g), "correct": sum(r["score"] == 1 for r in g)} for v, g in sorted(_group(rows, k).items())}
    return {"n": n, "correct": ok, "wrong": sc.count(-1), "abstain": sc.count(0),
            "status": dict(collections.Counter(r["status"] for r in rows)),
            "accuracy": ok / n, "accuracy_ci95_business_bootstrap": cluster_bootstrap(rows, lambda r: r["score"] == 1),
            "pa": sum(sc) / n, "band": ">=80" if ok >= 80 else "60-79" if ok >= 60 else "<60",
            "by_business": by("business_id"), "by_gold_type": by("gold_type")}


def _group(rows, k):
    g = collections.defaultdict(list)
    for r in rows:
        g[r[k]].append(r)
    return g


def git(*a):
    return subprocess.run(["git", *a], check=False, capture_output=True, text=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--freeze", required=True, help="freeze F commit hash (results log)")
    ap.add_argument("--guard-only", action="store_true", help="run the git checks and stop (before a Kaggle job)")
    ap.add_argument("--no-git-guard", action="store_true",
                    help="inside a Kaggle job: its snapshot is `git archive` of a HEAD that passed --guard-only")
    a = ap.parse_args()
    out, specs_p = DIR / "result.json", DIR / "specs.jsonl"
    assert not out.exists(), f"{out} exists: the oracle is scored once"
    if not a.no_git_guard:
        assert git("diff", "--quiet", a.freeze, "--", *FROZEN).returncode == 0, "frozen code changed since freeze F"
        assert git("ls-files", "--error-unmatch", str(specs_p)).returncode == 0 and \
            git("diff", "--quiet", "HEAD", "--", str(specs_p)).returncode == 0, "specs.jsonl not committed as is"
    if a.guard_only:
        print(f"guard ok: HEAD {git('rev-parse', 'HEAD').stdout.strip()} matches freeze {a.freeze} on {FROZEN}")
        return
    ids = json.loads((DIR / "ids.json").read_text())
    specs = [json.loads(x) for x in specs_p.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert [s["id"] for s in specs] == ids, "specs must be the 100 oracle ids, in ids.json order"
    want = set(ids)
    gold = {g["id"]: g for g in map(json.loads, (ROOT / "answers.jsonl").open(encoding="utf-8")) if g["id"] in want}
    warnings.filterwarnings("ignore")
    canon, rows = {}, []
    for s in specs:
        b = s["business_id"]
        canon.setdefault(b, canonical(ROOT / "data" / b))
        pred, status = run_one(s, canon[b])
        score = score_one({"type": pred["type"], "answer": pred["answer"]}, gold[s["id"]]) if status == "ok" else 0
        rows.append({"id": s["id"], "business_id": b, "gold_type": gold[s["id"]]["type"], "status": status,
                     "measure": s["spec"].get("measure") or s["spec"]["type"], "score": score, "pred": pred})
    head = os.environ["JOB_COMMIT"] if a.no_git_guard else git("rev-parse", "HEAD").stdout.strip()
    res = {"freeze": a.freeze, "head": head, **summarize(rows), "rows": rows}
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k not in ("rows", "by_business")}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
